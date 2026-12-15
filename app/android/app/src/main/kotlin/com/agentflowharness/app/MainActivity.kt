package com.agentflowharness.app

import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File
import kotlin.concurrent.thread

/** The app's window, plus what Flutter can't do itself: take what other apps share, and keep the
 *  connection open with a notification while work runs on a computer. */
class MainActivity : FlutterFragmentActivity() {
    private var channel: MethodChannel? = null
    private var pending: Map<String, Any?>? = null
    private var opened: String? = null // what a tapped notification wants on screen ("rafiq"), until Flutter asks

    companion object {
        @Volatile var visible = false // the app is on screen: a push for what is already there stays quiet
        @Volatile var live: MainActivity? = null
    }

    /** Firebase gave this phone a new push token: the app hands it to the AFH account. */
    fun pushToken(token: String) {
        channel?.invokeMethod("pushToken", token)
    }

    /** A short sound from its samples (16-bit, one channel, 22050 a second, after a 44-byte header). It follows the
     *  phone's own setting for interface sounds, and frees itself when it has played. */
    private fun playSound(wav: ByteArray) {
        try {
            val size = (wav.size - 44) and 1.inv()
            val track = AudioTrack.Builder()
                .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
                .setAudioFormat(AudioFormat.Builder().setEncoding(AudioFormat.ENCODING_PCM_16BIT).setSampleRate(22050).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
                .setBufferSizeInBytes(size)
                .setTransferMode(AudioTrack.MODE_STATIC)
                .build()
            track.write(wav, 44, size)
            track.setNotificationMarkerPosition(size / 2 - 1)
            track.setPlaybackPositionUpdateListener(object : AudioTrack.OnPlaybackPositionUpdateListener {
                override fun onMarkerReached(t: AudioTrack) = t.release()
                override fun onPeriodicNotification(t: AudioTrack) {}
            })
            track.play()
        } catch (e: Exception) { // no sound on this phone right now: nothing depends on it
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        // AFH's own sounds: the app makes each one as a few notes and hands the samples over to be played
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "afh/sound").setMethodCallHandler { call, result ->
            val wav = call.argument<ByteArray>("wav")
            if (call.method == "play" && wav != null && wav.size > 46) thread { playSound(wav) }
            result.success(null)
        }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "afh/player").setMethodCallHandler { call, result -> SentPlayer.handle(this, call, result) }
        channel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "afh/native").apply {
            setMethodCallHandler { call, result ->
                when (call.method) {
                    "shared" -> {
                        result.success(pending)
                        pending = null
                    }
                    "live" -> try {
                        LiveService.show(this@MainActivity, call.argument<String>("title") ?: "AFH", call.argument<String>("text") ?: "")
                        result.success(true)
                    } catch (e: Exception) { // the system may refuse it while the app is in the background
                        result.success(false)
                    }
                    "background" -> result.success(moveTaskToBack(true))
                    "awake" -> { // a call is running: the screen does not dim
                        if (call.argument<Boolean>("on") == true) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                        result.success(true)
                    }
                    "callOn" -> try { // a call is on: the microphone stays open with the app behind
                        CallService.show(this@MainActivity, call.argument<String>("title") ?: "AFH", call.argument<String>("text") ?: "")
                        result.success(true)
                    } catch (e: Exception) {
                        result.success(false)
                    }
                    "callOff" -> {
                        stopService(Intent(this@MainActivity, CallService::class.java))
                        result.success(true)
                    }
                    "liveStop" -> {
                        stopService(Intent(this@MainActivity, LiveService::class.java))
                        result.success(true)
                    }
                    "pushToken" -> Push.token { t ->
                        // a debug build says its token in the log, so a test can ring this phone without an account
                        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) android.util.Log.d("AFH", "push token: $t")
                        runOnUiThread { result.success(t) }
                    }
                    "pushSetup" -> { // what the service needs with the app closed: on or off, its colour, its words
                        getSharedPreferences("afh.push", MODE_PRIVATE).edit()
                            .putBoolean("on", call.argument<Boolean>("on") ?: true)
                            .putInt("color", (call.argument<Number>("color") ?: 0xFFFF5A3C).toInt())
                            .putString("needs", call.argument<String>("needs")).apply()
                        result.success(true)
                    }
                    "rafiqNote" -> { // the app itself heard the agent while in the background: the same notification
                        Push.show(this@MainActivity, call.argument<String>("title") ?: "AFH", call.argument<String>("body") ?: "", call.argument<String>("kind") ?: "message")
                        result.success(true)
                    }
                    "opened" -> {
                        result.success(opened)
                        opened = null
                    }
                    else -> result.notImplemented()
                }
            }
        }
        take(intent)
    }

    override fun onResume() {
        super.onResume()
        plain(window.decorView)
    }

    override fun onStart() {
        super.onStart()
        visible = true
        live = this
    }

    override fun onStop() {
        visible = false
        super.onStop()
    }

    /** With a real keyboard attached, Android paints a pale highlight over whichever view has the focus: here that is
     *  the whole app. Flutter draws its own focus, so the system's is switched off. */
    private fun plain(v: View) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) v.defaultFocusHighlightEnabled = false
        if (v is ViewGroup) for (i in 0 until v.childCount) plain(v.getChildAt(i))
    }

    override fun onDestroy() {
        if (live === this) live = null
        if (isFinishing) {
            stopService(Intent(this, LiveService::class.java))
            stopService(Intent(this, CallService::class.java))
            SentPlayer.stop()
        }
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        take(intent)
    }

    private fun take(i: Intent?) {
        val open = i?.getStringExtra("afh.open")
        if (i != null && open != null && (i.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) == 0) { // a notification was tapped
            i.removeExtra("afh.open")
            opened = open
            channel?.invokeMethod("openNow", null)
        }
        if (i == null || (i.action != Intent.ACTION_SEND && i.action != Intent.ACTION_SEND_MULTIPLE)) return
        if (i.getBooleanExtra("afh.taken", false) || (i.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return
        i.putExtra("afh.taken", true)
        @Suppress("DEPRECATION")
        val uris: List<Uri> = if (i.action == Intent.ACTION_SEND) listOfNotNull(i.getParcelableExtra<Uri>(Intent.EXTRA_STREAM)) else i.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM) ?: emptyList()
        val text = listOfNotNull(i.getStringExtra(Intent.EXTRA_SUBJECT), i.getStringExtra(Intent.EXTRA_TEXT)).distinct().joinToString("\n")
        thread {
            val files = uris.take(10).mapNotNull { copyIn(it) }
            runOnUiThread {
                pending = mapOf("text" to text, "files" to files)
                channel?.invokeMethod("sharedNow", null)
            }
        }
    }

    private fun copyIn(uri: Uri): Map<String, Any?>? = try {
        var name = "file"
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c -> if (c.moveToFirst()) name = c.getString(0) ?: name }
        val mime = contentResolver.getType(uri) ?: "application/octet-stream"
        if (!name.contains('.') && mime.startsWith("image/")) name += "." + mime.substringAfter('/').replace("jpeg", "jpg")
        val dir = File(cacheDir, "shared").apply { mkdirs() }
        val out = File(dir, System.nanoTime().toString() + "-" + name.replace(Regex("[^\\w.\\- ]"), "_").takeLast(80))
        contentResolver.openInputStream(uri)!!.use { input -> out.outputStream().use { input.copyTo(it) } }
        mapOf("path" to out.path, "name" to name, "mime" to mime)
    } catch (e: Exception) {
        null
    }
}
