# Phone notifications with the app closed

When the personal agent says something and nobody is watching it on a computer, the phones on the same AFH
account are notified, even with the AFH app closed.

```
agent's computer ──(afh/engine/push.py)──▶ AFH server ──(relay/push.py)──▶ Firebase Cloud Messaging ──▶ phone
```

- **The computer** (the one the agent lives on) decides what is worth a notification: an answer to a message that
  was sent from a phone or the website, anything the agent says on its own (a routine, a trigger, the check-in,
  the morning brief), and a question it waits on. Quiet hours hold back what it says on its own. It sends the
  agent's name and the first 300 characters, or only "<name> sent you a message" when "Show the message" is off.
- **The AFH server** keeps one row per phone (the push token and the account it belongs to) and passes the words
  to Firebase. It does not store them.
- **The phone** (Android) shows the notification unless the app is on screen. A tap opens the agent.

An iPhone needs Apple's push service, which only works for apps signed with a paid Apple Developer account, so an
iPhone that got AFH another way is not notified this way. The agent's Telegram bot covers it.

## Running your own

The Firebase project is not in this repository. To send notifications from your own build and server:

1. Make a Firebase project and add an Android app with the package name `com.agentflowharness.app`.
2. **App:** from the project's `google-services.json`, write `app/android/app/src/main/res/values/push.xml`
   (ignored by git):

   ```xml
   <resources>
       <string name="google_app_id" translatable="false">1:…:android:…</string>
       <string name="gcm_defaultSenderId" translatable="false">project number</string>
       <string name="google_api_key" translatable="false">the Android API key</string>
       <string name="project_id" translatable="false">project id</string>
   </resources>
   ```

   Without this file the app builds and runs as before, and asks Firebase for nothing.
3. **Server:** put a service account key of that project (Project settings → Service accounts) on the relay's
   machine as `/etc/afh-relay-fcm.json`, readable by the `afh-relay` user only, or point `AFH_FCM_KEY_FILE` at it.
   Without it the relay answers that notifications are not set up.
