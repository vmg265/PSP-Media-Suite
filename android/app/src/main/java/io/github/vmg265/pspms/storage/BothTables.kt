package io.github.vmg265.pspms.storage

import me.jahnen.libaums.core.driver.BlockDeviceDriver
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Keeps both allocation tables of a FAT32 card the same.
 *
 * FAT32 stores its table of which block belongs to which file twice. libaums only updates the first
 * copy, which makes Windows offer to repair the card. This passes everything through and repeats
 * writes to the first table on the others.
 */
class BothTables(private val device: BlockDeviceDriver) : BlockDeviceDriver by device {
    private val start: Long
    private val length: Long
    private val copies: Int

    init {
        val boot = ByteBuffer.allocate(maxOf(512, device.blockSize)).order(ByteOrder.LITTLE_ENDIAN)
        device.read(0, boot)
        val sector = boot.getShort(11).toLong() and 0xFFFF
        start = (boot.getShort(14).toLong() and 0xFFFF) * sector
        length = (boot.getInt(36).toLong() and 0xFFFFFFFFL) * sector
        val mirrored = boot.getShort(40).toInt() and 0x80 == 0
        copies = if (mirrored) boot.get(16).toInt() else 1
    }

    override fun write(deviceOffset: Long, buffer: ByteBuffer) {
        val from = maxOf(deviceOffset, start)
        val to = minOf(deviceOffset + buffer.remaining(), start + length)
        val table = if (from < to) ByteArray((to - from).toInt()).also {
            buffer.duplicate().apply { position(buffer.position() + (from - deviceOffset).toInt()) }.get(it)
        } else null
        device.write(deviceOffset, buffer)
        if (table != null) for (n in 1 until copies) device.write(from + n * length, ByteBuffer.wrap(table))
    }
}
