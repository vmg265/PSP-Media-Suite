package io.github.vmg265.pspms.storage

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.os.Environment
import android.os.storage.StorageManager
import androidx.core.content.ContextCompat
import kotlinx.coroutines.suspendCancellableCoroutine
import me.jahnen.libaums.core.UsbMassStorageDevice
import me.jahnen.libaums.core.fs.fat32.Fat32FileSystem
import java.io.File
import java.io.IOException
import java.net.Inet4Address
import kotlin.coroutines.resume

/** A card or drive Android has mounted. */
data class Volume(
    val id: String, val name: String, val isUsb: Boolean,
    /** Set when the app may use the folder directly. */
    val folder: File?,
    /** Opens Android's own picker at this drive. */
    val picker: Intent?,
)

/** Finds the ways a PSP might be connected right now. */
class Finder(private val context: Context) {
    private val usb = context.getSystemService(UsbManager::class.java)
    private val storage = context.getSystemService(StorageManager::class.java)

    fun canUseSdCards() = Build.VERSION.SDK_INT < 30 || runCatching { Environment.isExternalStorageManager() }.getOrDefault(false)

    @Suppress("DEPRECATION")
    fun volumes(): List<Volume> = storage.storageVolumes.filter { it.isRemovable && it.state == Environment.MEDIA_MOUNTED }.map {
        val name = it.getDescription(context) ?: "Memory card"
        // Android has no public way to tell them apart, but it always calls USB drives that.
        val isUsb = name.contains("usb", ignoreCase = true)
        val folder = if (Build.VERSION.SDK_INT >= 30) it.directory else it.uuid?.let { id -> File("/storage/$id") }
        Volume(
            it.uuid ?: name, name, isUsb, folder?.takeIf { f -> Build.VERSION.SDK_INT >= 30 && canUseSdCards() && f.canWrite() },
            // Android 8 and 9 have a simple yes-or-no question for a whole card; later ones only the file picker.
            if (Build.VERSION.SDK_INT >= 29) it.createOpenDocumentTreeIntent() else it.createAccessIntent(null) ?: Intent(Intent.ACTION_OPEN_DOCUMENT_TREE),
        )
    }

    /** Whether something that stores files is on the USB port, mounted by Android or not. */
    fun hasUsbStorage(): Boolean = usb?.deviceList?.values.orEmpty().any { device ->
        (0 until device.interfaceCount).any { device.getInterface(it).interfaceClass == UsbConstants.USB_CLASS_MASS_STORAGE }
    }

    /** Opens the PSP over USB without Android's help. Asks the user for permission when needed. */
    suspend fun openUsb(): UsbStorage {
        val device = UsbMassStorageDevice.getMassStorageDevices(context).firstOrNull()
            ?: throw IOException("No PSP found on the USB port. On the PSP, choose Settings → USB Connection.")
        if (!usb.hasPermission(device.usbDevice) && !askPermission(device)) throw IOException("Android did not allow access to the USB device.")
        try {
            device.init()
        } catch (e: Exception) {
            throw IOException("The PSP did not answer over USB. Leave USB mode on the PSP, turn it on again, and retry.", e)
        }
        val partition = device.partitions.firstOrNull()
        val readable = partition != null && runCatching { Fat32FileSystem.read(BothTables(partition)) }.getOrNull() != null
        if (partition == null || !readable) {
            device.close()
            throw IOException("This Memory Stick cannot be read directly. Cards of 2 GB and smaller use an older format that needs Android's own USB support.")
        }
        val name = device.usbDevice.productName?.takeIf { it.isNotBlank() }?.trim() ?: "PSP"
        return UsbStorage({ Fat32FileSystem.read(BothTables(partition)) ?: throw IOException("The PSP was disconnected.") }, name, device)
    }

    private suspend fun askPermission(device: UsbMassStorageDevice): Boolean = suspendCancellableCoroutine { waiting ->
        val action = "${context.packageName}.USB_PERMISSION"
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, intent: Intent) {
                context.unregisterReceiver(this)
                if (waiting.isActive) waiting.resume(usb.hasPermission(device.usbDevice))
            }
        }
        ContextCompat.registerReceiver(context, receiver, IntentFilter(action), ContextCompat.RECEIVER_NOT_EXPORTED)
        waiting.invokeOnCancellation { runCatching { context.unregisterReceiver(receiver) } }
        // Android fills in the answer, so the intent has to be changeable, and explicit to be allowed to be.
        val flags = if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
        usb.requestPermission(device.usbDevice, PendingIntent.getBroadcast(context, 0, Intent(action).setPackage(context.packageName), flags))
    }

    /** The phone's address on Wi-Fi, or null when it is not connected. */
    fun wifiAddress(): String? {
        val connectivity = context.getSystemService(ConnectivityManager::class.java)
        @Suppress("DEPRECATION")
        val network = connectivity.allNetworks.firstOrNull { connectivity.getNetworkCapabilities(it)?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true } ?: return null
        return connectivity.getLinkProperties(network)?.linkAddresses?.map { it.address }?.filterIsInstance<Inet4Address>()?.firstOrNull()?.hostAddress
    }
}
