package io.github.vmg265.pspms.transfer

import io.github.vmg265.pspms.storage.Entry
import io.github.vmg265.pspms.storage.PspStorage
import kotlin.math.abs

enum class Section(val label: String, val path: String) {
    MUSIC("Music", "MUSIC"), VIDEO("Videos", "VIDEO"), PHOTOS("Photos", "PICTURE"),
    PLAYLISTS("Playlists", "PSP/PLAYLIST"), SAVES("Game saves", "PSP/SAVEDATA"),
}

/** Copies a PSP's library to a folder on the phone and back. Never deletes anything. */
object Backup {
    data class Copy(val path: String, val size: Long)
    data class Plan(val copies: List<Copy>, val present: Int, val changed: Int) { val size get() = copies.sumOf { it.size } }

    /** Lists what is missing or older on [target]. */
    fun plan(source: PspStorage, target: PspStorage, sections: Collection<Section>): Plan {
        val copies = ArrayList<Copy>()
        var present = 0
        var changed = 0
        fun walk(folder: String, section: Section) {
            val there = target.list(folder).associateBy { it.name.lowercase() }
            for (entry in source.list(folder)) {
                if (entry.name.startsWith(".") || entry.name.endsWith(".part")) continue
                val path = "$folder/${entry.name}"
                val other = there[entry.name.lowercase()]
                when {
                    entry.isFolder -> walk(path, section)
                    other == null -> copies += Copy(path, entry.size)
                    differs(entry, other, section) -> { copies += Copy(path, entry.size); changed++ }
                    else -> present++
                }
            }
        }
        sections.forEach { walk(it.path, it) }
        return Plan(copies, present, changed)
    }

    private fun differs(ours: Entry, theirs: Entry, section: Section): Boolean {
        // Copies get a new date on Android, so for media only the size can tell them apart.
        val ahead = ours.modified - theirs.modified
        val wholeHours = abs(ahead - Math.round(ahead / 3_600_000.0) * 3_600_000) <= 2000 // FAT keeps local time
        val newer = ahead > 2000 && !wholeHours
        // Saves often change without changing size, so their dates count too.
        return if (section == Section.SAVES || section == Section.PLAYLISTS) newer || ours.size != theirs.size && ahead > -2000 else ours.size != theirs.size
    }

    fun run(source: PspStorage, target: PspStorage, plan: Plan, cancelled: () -> Boolean, onProgress: (Float, String) -> Unit) {
        val total = plan.size.coerceAtLeast(1).toFloat()
        var done = 0L
        for (copy in plan.copies) {
            val name = copy.path.substringAfterLast('/')
            onProgress(done / total, name)
            source.open(copy.path).use { input ->
                target.write(copy.path, input, copy.size, cancelled) { p -> onProgress((done + copy.size * p) / total, name) }
            }
            done += copy.size
        }
    }
}
