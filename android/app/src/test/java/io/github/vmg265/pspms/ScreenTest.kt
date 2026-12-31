package io.github.vmg265.pspms

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTouchInput
import io.github.vmg265.pspms.media.Id3
import io.github.vmg265.pspms.media.Kind
import io.github.vmg265.pspms.media.Pictures
import io.github.vmg265.pspms.media.Tags
import io.github.vmg265.pspms.storage.DemoStorage
import io.github.vmg265.pspms.transfer.Item
import io.github.vmg265.pspms.ui.WaveColour
import io.github.vmg265.pspms.ui.WavePalette
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * Uses the real screens against a small Memory Stick.
 * Set PSPMS_SCREENSHOTS to a folder to keep pictures of them.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w384dp-h820dp-xhdpi")
class ScreenTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()
    private val model by lazy { (RuntimeEnvironment.getApplication() as App).model }
    private lateinit var card: File

    private val songs = listOf(
        "Blue Hour in Kyoto" to "Mio Arai", "Ferris" to "The Verandas", "Glass Elevator" to "The Verandas", "Low Orbit" to "Kestrel",
        "Marigold" to "Ana Ferreira", "Night Drive" to "Halcyon Rd.", "Onyx" to "Cold Harbour", "Paper Lanterns" to "Mio Arai",
        "Save Point" to "null pointer", "Sunday Static" to "Halcyon Rd.", "Terminal Velocity" to "Kestrel", "初恋の駅" to "新井ミオ",
    )

    @Before fun setUp() {
        card = File(RuntimeEnvironment.getApplication().filesDir, "card")
        listOf("MUSIC", "VIDEO", "PICTURE", "PSP/PLAYLIST/MUSIC").forEach { File(card, it).mkdirs() }
        songs.forEachIndexed { n, (title, artist) ->
            val song = File(card, "MUSIC/$title.mp3").apply { writeBytes(ByteArray(3_000_000 + n * 170_000)) }
            Id3.write(song, Tags(title, artist, "", if (title == "Save Point") null else Pictures.jpeg(DemoStorage.art(n, 300), 85)))
        }
        File(card, "VIDEO/Coast road.mp4").writeBytes(ByteArray(9_000_000))
        File(card, "VIDEO/Coast road.thm").writeBytes(Pictures.thumbnail(DemoStorage.art(8, 300)))
        File(card, "PSP/PLAYLIST/MUSIC/Bus ride.m3u8").writeText("\\MUSIC\\Ferris.mp3\n\\MUSIC\\Onyx.mp3\n\\MUSIC\\Gone.mp3")
    }

    private fun open(connected: Boolean = true) {
        compose.setContent { AppScreen(model) }
        if (connected) {
            compose.runOnUiThread { model.connectCard(card, "PSP Go", isUsb = false) }
            until { model.psp.value != null && model.shelves.value.values.none { it.loading } && model.shelves.value.getValue(Kind.AUDIO).files.size == 12 }
        }
    }

    private fun until(done: () -> Boolean) = try {
        compose.waitUntil(15_000) {
            shadowOf(Looper.getMainLooper()).idle() // Robolectric runs the main thread only when asked
            done()
        }
    } catch (e: Throwable) {
        throw AssertionError("Stuck. PSP ${model.psp.value}, connecting ${model.connecting.value}, shelves ${model.shelves.value.mapValues { (_, s) -> "${s.files.size} ${s.loading}" }}, log ${model.log.value}", e)
    }
    private fun shown(text: String) = until { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun tab(name: String) {
        compose.onNode(SemanticsMatcher("tab $name") {
            it.config.getOrElseNullable(SemanticsProperties.Role) { null } == Role.Tab && it.config.getOrElseNullable(SemanticsProperties.Text) { null }?.any { t -> t.text == name } == true
        }).performScrollTo().performClick()
        compose.waitForIdle()
    }

    /** Draws every window, so sheets and dialogs are in the picture too. */
    private fun picture(name: String) {
        val folder = System.getenv("PSPMS_SCREENSHOTS") ?: return
        Thread.sleep(500) // pictures load in the background
        compose.waitForIdle()
        compose.runOnUiThread {
            val global = Class.forName("android.view.WindowManagerGlobal")
            @Suppress("UNCHECKED_CAST")
            val windows = global.getDeclaredField("mViews").apply { isAccessible = true }.get(global.getMethod("getInstance").invoke(null)) as List<View>
            val first = windows.first()
            val bitmap = Bitmap.createBitmap(first.width, first.height, Bitmap.Config.ARGB_8888)
            windows.forEach { it.draw(Canvas(bitmap)) }
            File(folder, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
        }
    }

    @Test fun `without a PSP, every page says what to do`() {
        open(connected = false)
        picture("find")
        tab("Music")
        shown("Connect your PSP")
        compose.onNode(hasText("Sync")).assertIsNotEnabled()
        tab("Backup")
        shown("Connect your PSP first")
        picture("backup")
        tab("Settings")
        picture("settings")
    }

    @Test fun `music can be browsed, selected and deleted`() {
        open()
        tab("Music")
        shown("12 songs")
        until { model.shelves.value.getValue(Kind.AUDIO).files.take(6).all { model.knownDetails(it) != null } }
        picture("music")
        compose.onNodeWithText("Ferris").performTouchInput { longClick() }
        compose.onNodeWithText("Glass Elevator").performClick()
        shown("selected")
        picture("selected")
        compose.onNodeWithContentDescription("Delete").performClick()
        shown("Delete 2 songs?")
        compose.onNodeWithText("Delete").performClick()
        shown("10 songs")
        assertTrue(!File(card, "MUSIC/Ferris.mp3").exists())
        assertEquals("\\MUSIC\\Onyx.mp3\n\\MUSIC\\Gone.mp3", File(card, "PSP/PLAYLIST/MUSIC/Bus ride.m3u8").readText())
    }

    @Test fun `a song opens with its actions`() {
        open()
        tab("Music")
        shown("12 songs")
        compose.onNodeWithText("Ferris").performClick()
        listOf("Add to playlist", "Change cover", "Rename").forEach(::shown)
        picture("song")
    }

    @Test fun `playlists show what is missing and can be rearranged`() {
        open()
        tab("Playlists")
        shown("Bus ride")
        compose.onNodeWithText("Bus ride").performClick()
        shown("3 songs, 1 missing")
        picture("playlist")
        compose.onAllNodes(SemanticsMatcher("move down") { it.config.getOrElseNullable(SemanticsProperties.ContentDescription) { null }?.contains("Move down") == true })[0].performClick()
        until { File(card, "PSP/PLAYLIST/MUSIC/Bus ride.m3u8").readText().startsWith("\\MUSIC\\Onyx.mp3") }
    }

    @Test fun `the queue can be opened and enables Sync`() {
        open()
        tab("Music")
        compose.runOnUiThread {
            model.engine.clear()
            model.queue(listOf(Item(Kind.VIDEO, "Harbour walk", "https://y/1", artist = "A", seconds = 212), Item(Kind.AUDIO, "Summer mix", "https://y/2", isPlaylist = true, count = 18)))
        }
        compose.waitForIdle()
        compose.onNode(hasText("Sync")).assertIsEnabled()
        compose.onNodeWithText("in queue", useUnmergedTree = true).performClick()
        shown("Harbour walk")
        shown("Standard")
        picture("queue")
    }

    @Test fun `the connect sheet offers USB, SD card and Wi-Fi`() {
        open(connected = false)
        compose.onNodeWithText("Tap to connect", useUnmergedTree = true).performClick()
        listOf("USB cable (OTG)", "SD card in this phone", "Wi-Fi (FTP)").forEach(::shown)
        picture("connect")
    }

    @Test fun `seven taps on the logo turn on developer mode`() {
        open(connected = false)
        repeat(6) { compose.onNodeWithContentDescription("PSP Media Suite").performClick() }
        assertTrue(!model.settings.value.developer)
        compose.onNodeWithContentDescription("PSP Media Suite").performClick()
        shown("Demo PSP")
        assertTrue(model.settings.value.developer)
        picture("developer")
    }

    @Test @Config(qualifiers = "w820dp-h384dp-land-xhdpi") fun `it fits a phone on its side`() {
        open()
        tab("Music")
        shown("12 songs")
        picture("landscape")
        compose.onNodeWithText("Blue Hour in Kyoto").assertExists()
    }

    @Test fun `white text is readable on every wave colour`() {
        for (colour in WaveColour.entries) WavePalette(colour).run {
            for (ground in listOf(bright, middle, deep, surface, raised)) {
                assertTrue("$colour", 1.05f / (ground.luminance() + .05f) >= 4.5f)
            }
            assertTrue("$colour", (muted.luminance() + .05f) / (raised.luminance() + .05f) >= 4.5f)
        }
    }
}
