package io.github.vmg265.pspms.media

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Rect
import android.media.ExifInterface
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException

/** Pictures in the sizes the PSP wants. Android writes baseline JPEGs, the only kind it can show. */
object Pictures {
    fun albumArt(picture: Bitmap) = jpeg(fill(picture, 600, 600), 85)

    /** The .thm shown next to a video. */
    fun thumbnail(picture: Bitmap) = jpeg(fill(picture, 160, 120), 90)

    /** Scales to cover the size and crops what sticks out, from the centre. */
    fun fill(picture: Bitmap, width: Int, height: Int): Bitmap {
        val scale = maxOf(width / picture.width.toFloat(), height / picture.height.toFloat())
        val w = (width / scale).toInt().coerceIn(1, picture.width)
        val h = (height / scale).toInt().coerceIn(1, picture.height)
        val left = (picture.width - w) / 2
        val top = (picture.height - h) / 2
        val result = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val soft = if (picture.config == Bitmap.Config.HARDWARE) picture.copy(Bitmap.Config.ARGB_8888, false) else picture
        Canvas(result).drawBitmap(soft, Rect(left, top, left + w, top + h), Rect(0, 0, width, height), Paint(Paint.FILTER_BITMAP_FLAG))
        return result
    }

    fun jpeg(picture: Bitmap, quality: Int): ByteArray =
        ByteArrayOutputStream().also { picture.compress(Bitmap.CompressFormat.JPEG, quality, it) }.toByteArray()

    /** A photo at most 960x544 (or upright, 544x960), turned the right way up. */
    fun convertPhoto(source: File, target: File) {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(source.path, bounds)
        if (bounds.outWidth <= 0) throw IOException("This file could not be opened as a picture.")
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= 1200) sample *= 2
        var picture = BitmapFactory.decodeFile(source.path, BitmapFactory.Options().apply { inSampleSize = sample })
            ?: throw IOException("This file could not be opened as a picture.")
        val turn = when (runCatching { ExifInterface(source.path).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1) }.getOrDefault(1)) {
            3 -> 180f; 6 -> 90f; 8 -> 270f; else -> 0f
        }
        val long = maxOf(picture.width, picture.height)
        val short = minOf(picture.width, picture.height)
        val scale = minOf(1f, 960f / long, 544f / short)
        val matrix = Matrix().apply { postScale(scale, scale); postRotate(turn) }
        picture = Bitmap.createBitmap(picture, 0, 0, picture.width, picture.height, matrix, true)
        target.writeBytes(jpeg(picture, 88))
    }
}
