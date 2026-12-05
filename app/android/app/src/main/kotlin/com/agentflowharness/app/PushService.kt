package com.agentflowharness.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.Looper
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/** What the user's agent says, with the app closed: the AFH server hands it to Firebase, and Android wakes this
 *  service for it. Nothing is shown while the app is on screen (the words are already there). */
class PushService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        Handler(Looper.getMainLooper()).post { MainActivity.live?.pushToken(token) }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val d = message.data
        val body = d["body"] ?: return
        Push.show(this, d["title"] ?: "AFH", body, d["kind"] ?: "message")
    }
}

object Push {
    private const val CHANNEL = "rafiq" // the same one the app's own notifications for the agent use
    private const val ID = 7301
    private const val TWICE = 15 * 60 * 1000L

    /** This phone's push token, or null when the build has no Firebase project in it (res/values/push.xml). */
    fun token(done: (String?) -> Unit) {
        try {
            FirebaseMessaging.getInstance().token.addOnCompleteListener { t -> done(if (t.isSuccessful) t.result else null) }
        } catch (e: Exception) {
            done(null)
        }
    }

    /** Shows the agent's words. The app and Firebase may both bring the same message: it is shown once. */
    fun show(c: Context, title: String, body: String, kind: String) {
        if (MainActivity.visible && kind != "test") return
        val prefs = c.getSharedPreferences("afh.push", Context.MODE_PRIVATE)
        if (!prefs.getBoolean("on", true)) return
        val text = if (kind == "ask") prefs.getString("needs", null)?.replace("{}", title) ?: body else body
        val mark = "$kind:${text.hashCode()}"
        val now = System.currentTimeMillis()
        if (prefs.getString("last", "") == mark && now - prefs.getLong("at", 0) < TWICE) return
        prefs.edit().putString("last", mark).putLong("at", now).apply()

        val nm = c.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, title, NotificationManager.IMPORTANCE_HIGH))
        }
        val open = Intent(c, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP).putExtra("afh.open", "rafiq")
        val tap = PendingIntent.getActivity(c, ID, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        @Suppress("DEPRECATION")
        val b = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(c, CHANNEL) else Notification.Builder(c).setPriority(Notification.PRIORITY_HIGH)
        val n = b.setSmallIcon(R.drawable.ic_notify).setContentTitle(title).setContentText(text).setStyle(Notification.BigTextStyle().bigText(text))
            .setColor(prefs.getInt("color", 0xFFFF5A3C.toInt())).setContentIntent(tap).setAutoCancel(true).setShowWhen(true).build()
        try {
            nm.notify(ID, n)
        } catch (e: SecurityException) { // notifications are not allowed for AFH
        }
    }
}
