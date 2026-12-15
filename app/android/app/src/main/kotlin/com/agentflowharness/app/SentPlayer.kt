package com.agentflowharness.app

import android.app.Activity
import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.view.Gravity
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.MediaController
import android.widget.VideoView
import androidx.core.content.FileProvider
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File

/** A song or a recording Rafiq sent, played by the phone itself. Other sound stops while it plays, and it stops for a
 *  call; a video opens over the app, a document in whatever app the phone opens it with. */
object SentPlayer {
    private var player: MediaPlayer? = null
    private var focus: AudioFocusRequest? = null

    fun handle(a: Activity, call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "play" -> play(a, call.argument<String>("path") ?: "", result)
            "pause" -> { player?.let { if (it.isPlaying) it.pause() }; result.success(null) }
            "resume" -> { hold(a); player?.start(); result.success(null) }
            "seek" -> { player?.seekTo(call.argument<Int>("ms") ?: 0); result.success(null) }
            "state" -> result.success(mapOf("at" to (player?.currentPosition ?: 0), "playing" to (player?.isPlaying ?: false)))
            "video" -> { video(a, call.argument<String>("path") ?: ""); result.success(null) }
            "open" -> result.success(open(a, call.argument<String>("path") ?: "", call.argument<String>("mime") ?: ""))
            else -> result.notImplemented()
        }
    }

    private fun play(a: Activity, path: String, result: MethodChannel.Result) {
        stop()
        val p = MediaPlayer()
        var told = false
        p.setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
        p.setOnPreparedListener {
            if (told) return@setOnPreparedListener
            told = true
            hold(a)
            it.start()
            result.success(it.duration)
        }
        p.setOnErrorListener { _, what, _ ->
            if (!told) {
                told = true
                result.error("play", "$what", null)
            }
            if (player === p) player = null
            p.release()
            true
        }
        p.setOnCompletionListener { release(a) }
        player = p
        try {
            p.setDataSource(path)
            p.prepareAsync()
        } catch (e: Exception) {
            told = true
            stop()
            result.error("play", e.message, null)
        }
    }

    fun stop() {
        player?.release()
        player = null
    }

    private fun hold(c: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val m = c.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val f = focus ?: AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setOnAudioFocusChangeListener { how -> if (how < 0 && how != AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK) player?.let { if (it.isPlaying) it.pause() } }
            .build().also { focus = it }
        m.requestAudioFocus(f)
    }

    private fun release(c: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        focus?.let { (c.getSystemService(Context.AUDIO_SERVICE) as AudioManager).abandonAudioFocusRequest(it) }
    }

    private fun video(a: Activity, path: String) {
        player?.let { if (it.isPlaying) it.pause() }
        val d = Dialog(a, android.R.style.Theme_Black_NoTitleBar_Fullscreen)
        val v = VideoView(a)
        val box = FrameLayout(a).apply {
            setBackgroundColor(Color.BLACK)
            addView(v, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER))
        }
        d.setContentView(box)
        v.setMediaController(MediaController(d.context).apply { setAnchorView(v) })
        v.setVideoURI(Uri.fromFile(File(path)))
        v.setOnPreparedListener { v.start() }
        d.setOnDismissListener { v.stopPlayback() }
        d.show()
        d.window?.let { w ->
            w.setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT)
            // over the camera's cut-out too: the app must not show above the picture
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) w.attributes = w.attributes.apply { layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES }
        }
    }

    private fun open(a: Activity, path: String, mime: String): Boolean = try {
        val uri = FileProvider.getUriForFile(a, a.packageName + ".sent", File(path))
        a.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime.ifEmpty { "*/*" }).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        true
    } catch (e: ActivityNotFoundException) {
        false
    } catch (e: IllegalArgumentException) {
        false
    }
}
