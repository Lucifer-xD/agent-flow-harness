// Notifications (approvals you can answer without opening the app, finished work, reminders), what
// other apps share into AFH, and staying connected while a thread runs (Android).
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_timezone/flutter_timezone.dart';
import 'package:http/http.dart' as http;
import 'package:timezone/data/latest.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

import 'hub.dart';
import 'l10n.dart';
import 'rafiq.dart';
import 'relay.dart';
import 'store.dart';
import 'tools.dart' show ToolError;

const _channel = MethodChannel('afh/native');
const _keys = MethodChannel('afh/keyboard');

/// iPhone: make the system close the keyboard, even when nothing in the app seems to hold it open.
void endEditing() {
  if (Platform.isIOS) _keys.invokeMethod<void>('hide').catchError((_) {});
}

/// What another app shared: text and copies of its files.
class Shared {
  Shared(this.text, this.files);
  final String text;
  final List<Att> files;
}

class Native {
  static void Function(Shared s)? onShared;

  static void listen() {
    if (!Platform.isAndroid) return;
    _channel.setMethodCallHandler((c) async {
      if (c.method == 'sharedNow') unawaited(_take());
      if (c.method == 'openNow') unawaited(_opened());
      if (c.method == 'pushToken' && c.arguments is String) unawaited(Push.register(token: c.arguments as String));
    });
    _take();
    unawaited(_opened());
    Push.start();
  }

  /// A notification the phone showed with the app closed was tapped: go where it points.
  static Future<void> _opened() async {
    final what = await _channel.invokeMethod<String>('opened').catchError((_) => null);
    if (what == 'rafiq') Notify.onOpenRafiq?.call();
  }

  static const _clip = MethodChannel('afh/clipboard');

  /// iPhone: is there a picture on the clipboard (asking this shows no prompt), and the picture itself.
  static Future<bool> hasPicture() async => Platform.isIOS && (await _clip.invokeMethod<bool>('has').catchError((_) => false) ?? false);
  static Future<Att?> picture() async {
    final b = await _clip.invokeMethod<Uint8List>('get');
    return b == null ? null : Media.keepBytes(b, 'pasted.jpg');
  }

  /// Back on the first screen: the app steps aside but keeps running, so work that is on keeps reporting.
  static void background() => _channel.invokeMethod('background').catchError((_) => null);

  /// The screen stays on (a call is running), or goes back to dimming by itself.
  static void awake(bool on) => (Platform.isIOS ? _keys : _channel).invokeMethod('awake', {'on': on}).catchError((_) => null);

  static Future<void> _take() async {
    final got = await _channel.invokeMapMethod<String, dynamic>('shared').catchError((_) => null);
    if (got == null) return;
    final files = <Att>[];
    for (final f in (got['files'] as List? ?? const [])) {
      try {
        files.add(await Media.keep('${f['path']}', label: '${f['name']}'));
        File('${f['path']}').deleteSync();
      } catch (_) {}
    }
    final text = '${got['text'] ?? ''}'.trim();
    if (text.isNotEmpty || files.isNotEmpty) onShared?.call(Shared(text, files));
  }
}

/// A call with the agent, as the phone knows calls. iPhone: it is reported to the system (CallKit), so it goes on
/// with the app behind and sits in the Dynamic Island and on the lock screen, where it can be muted or hung up.
/// Android: a notification keeps the microphone open while the app is behind.
class CallLine {
  static const _c = MethodChannel('afh/call');

  /// Hung up, or muted, from outside the app (iPhone).
  static void Function()? onHangUp;
  static void Function(bool muted)? onMute;
  static bool _on = false, _wired = false, _shown = false, _off = false;
  static String _name = '';

  /// It rings. On the iPhone the system hears of the call now, before its sound starts.
  static Future<void> ringing(String name) async {
    _name = name;
    _off = !Settings.i.flag('rafiq.island', true);
    if (_off || !Platform.isIOS || _on) return;
    if (!_wired) {
      _wired = true;
      _c.setMethodCallHandler((c) async {
        if (c.method == 'hangup') {
          _on = false;
          onHangUp?.call();
        } else if (c.method == 'mute') {
          onMute?.call(c.arguments == true);
        }
      });
    }
    try {
      _on = await _c.invokeMethod<bool>('start', {'name': name}).timeout(const Duration(seconds: 4)) ?? false;
    } catch (_) {
      _on = false;
    }
  }

  /// It picked up. Android: the microphone is allowed by now, so the notification that keeps it open can start.
  static void pickedUp() {
    if (Platform.isIOS) {
      if (_on) _c.invokeMethod<void>('connected').catchError((_) {});
    } else if (Platform.isAndroid && !_shown && !_off) {
      _shown = true;
      _channel.invokeMethod('callOn', {'title': t('On a call with {}', _name), 'text': t('Tap to go back to the call')}).catchError((_) => null);
    }
  }

  static void end() {
    if (Platform.isIOS && _on) _c.invokeMethod<void>('end').catchError((_) {});
    if (Platform.isAndroid && _shown) _channel.invokeMethod('callOff').catchError((_) => null);
    _on = false;
    _shown = false;
  }
}

/// Allow / Deny pressed on a notification while the app itself isn't running: answer from here.
@pragma('vm:entry-point')
Future<void> onNotificationAction(NotificationResponse r) async {
  if (r.payload == null || (r.actionId != 'allow' && r.actionId != 'deny')) return;
  WidgetsFlutterBinding.ensureInitialized();
  final p = jsonDecode(r.payload!) as Map<String, dynamic>;
  final token = await const FlutterSecureStorage().read(key: 'relay.token');
  if (token == null) return;
  try {
    await http.post(
      Uri.parse('$server/r/${p['cid']}/api/sessions/${p['sid']}/permissions/${p['rid']}'),
      headers: {'authorization': 'Bearer $token', 'content-type': 'application/json'},
      body: jsonEncode({'decision': r.actionId == 'allow' ? 'once' : 'reject'}),
    );
  } catch (_) {}
}

/// Notifications with the app closed (Android): Firebase gives this phone a token, the AFH account keeps it, and
/// the computer the user's agent lives on asks the AFH server to ring the account's phones (relay/push.py).
/// An iPhone installed outside the App Store has no push: there the agent's Telegram bot does this.
class Push {
  static String? token; // this phone's, once Firebase gave one
  static String? _sentFor; // the account it was handed to
  static bool get on => Platform.isAndroid && token != null;

  /// At start, and whenever the account or the notification settings change.
  static void start() {
    if (!Platform.isAndroid) return;
    Settings.i.addListener(_changed);
    Rafiq.i.addListener(_setup);
    unawaited(register());
  }

  static String _was = '';
  static void _changed() {
    final now = '${Settings.i.relayToken != null}/${Settings.i.flag('rafiq.notify', true)}';
    if (now == _was) return;
    _was = now;
    unawaited(register());
  }

  static String _setupWas = '';
  static void _setup() {
    final now = '${Settings.i.flag('rafiq.notify', true)}/${Rafiq.i.look.accent}/$arabic';
    if (now == _setupWas) return;
    _setupWas = now;
    _channel.invokeMethod('pushSetup', {'on': Settings.i.flag('rafiq.notify', true), 'color': Rafiq.i.look.accent, 'needs': t('{} needs you to go on.')}).catchError((_) => null);
  }

  /// Hands this phone's token to the AFH account (or takes it back when notifications are off or signed out).
  static Future<void> register({String? token}) async {
    if (!Platform.isAndroid) return;
    try {
      Push.token = token ?? Push.token ?? await _channel.invokeMethod<String>('pushToken');
    } catch (_) {}
    _setup();
    final t = Push.token, session = Settings.i.relayToken;
    if (t == null || session == null) return;
    final want = Settings.i.flag('rafiq.notify', true);
    final mark = '$session/$t/$want';
    if (_sentFor == mark) return;
    try {
      final res = await http
          .post(Uri.parse('$server/relay/api/push/${want ? 'token' : 'forget'}'), headers: {'authorization': 'Bearer $session', 'content-type': 'application/json'}, body: jsonEncode({'token': t, 'platform': 'android'}))
          .timeout(const Duration(seconds: 20));
      if (res.statusCode < 300) _sentFor = mark;
    } catch (_) {}
  }

  /// Before signing out of the account: this phone stops ringing for it.
  static Future<void> forget() async {
    final t = token, session = Settings.i.relayToken;
    if (!Platform.isAndroid || t == null || session == null) return;
    _sentFor = null;
    try {
      await http
          .post(Uri.parse('$server/relay/api/push/forget'), headers: {'authorization': 'Bearer $session', 'content-type': 'application/json'}, body: jsonEncode({'token': t}))
          .timeout(const Duration(seconds: 8));
    } catch (_) {}
  }

  static void note(String title, String body, String kind) => _channel.invokeMethod('rafiqNote', {'title': title, 'body': body, 'kind': kind}).catchError((_) => null);
}

class Notify {
  static final _plugin = FlutterLocalNotificationsPlugin();
  static bool _ready = false;
  static bool inFront = true; // the app is on screen
  static String? openThread; // "computer/thread" on screen right now
  static void Function(String cid, String sid)? onOpen;
  static void Function(String chat)? onOpenChat;
  static void Function()? onOpenRafiq;
  static bool rafiqOpen = false; // its place is on screen right now

  static Future<void> init() async {
    if (_ready) return;
    _ready = true;
    tzdata.initializeTimeZones();
    try {
      tz.setLocalLocation(tz.getLocation((await FlutterTimezone.getLocalTimezone()).identifier));
    } catch (_) {}
    try {
      await _plugin.initialize(
        settings: InitializationSettings(
          android: const AndroidInitializationSettings('ic_notify'),
          iOS: DarwinInitializationSettings(
            requestAlertPermission: false,
            requestBadgePermission: false,
            requestSoundPermission: false,
            notificationCategories: [
              DarwinNotificationCategory(
                'ask',
                actions: [
                  DarwinNotificationAction.plain('allow', t('Allow'), options: {DarwinNotificationActionOption.foreground}),
                  DarwinNotificationAction.plain('deny', t('Deny'), options: {DarwinNotificationActionOption.foreground}),
                ],
              ),
            ],
          ),
        ),
        onDidReceiveNotificationResponse: _tapped,
        onDidReceiveBackgroundNotificationResponse: onNotificationAction,
      );
      final launch = await _plugin.getNotificationAppLaunchDetails();
      if (launch?.didNotificationLaunchApp == true && launch!.notificationResponse != null) _tapped(launch.notificationResponse!);
    } catch (e) {
      debugLog('notifications: $e');
    }
  }

  static void _tapped(NotificationResponse r) {
    if (r.payload == null) return;
    final p = jsonDecode(r.payload!) as Map<String, dynamic>;
    if (r.actionId == 'allow' || r.actionId == 'deny') {
      final ask = Hubs.i.allAsks.where((a) => a.id == p['rid']).firstOrNull;
      if (ask != null) {
        unawaited(ask.reply(r.actionId == 'allow' ? 'once' : 'reject').catchError((_) {}));
      } else {
        onNotificationAction(r);
      }
      return;
    }
    if (p['rafiq'] != null) onOpenRafiq?.call();
    if (p['chat'] != null) onOpenChat?.call('${p['chat']}');
    if (p['sid'] != null) onOpen?.call('${p['cid']}', '${p['sid']}');
  }

  static Future<bool> allowed() async {
    await init();
    try {
      final ok = Platform.isIOS
          ? await _plugin.resolvePlatformSpecificImplementation<IOSFlutterLocalNotificationsPlugin>()?.requestPermissions(alert: true, sound: true, badge: true)
          : await _plugin.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()?.requestNotificationsPermission();
      return ok != false;
    } catch (_) {
      return false;
    }
  }

  static int _id(String s) => s.hashCode & 0x3fffffff;

  static Future<void> _show(String key, String title, String body, {required String channel, required String channelName, J? payload, bool ask = false, bool loud = false, Color? color}) async {
    if (!_ready) return;
    try {
      await _plugin.show(
        id: _id(key),
        title: title,
        body: body,
        payload: payload == null ? null : jsonEncode(payload),
        notificationDetails: NotificationDetails(
          android: AndroidNotificationDetails(
            channel,
            channelName,
            importance: ask || loud ? Importance.high : Importance.defaultImportance,
            priority: ask || loud ? Priority.high : Priority.defaultPriority,
            styleInformation: BigTextStyleInformation(body),
            // what Rafiq says carries his own small sign; everything else carries AFH's mark
            icon: channel == 'rafiq' ? 'ic_rafiq' : null,
            color: color ?? const Color(0xFFFF5A3C),
            actions: ask
                ? [
                    AndroidNotificationAction('allow', t('Allow'), showsUserInterface: false, cancelNotification: true),
                    AndroidNotificationAction('deny', t('Deny'), showsUserInterface: false, cancelNotification: true),
                  ]
                : null,
          ),
          iOS: DarwinNotificationDetails(presentAlert: true, presentSound: true, categoryIdentifier: ask ? 'ask' : null),
        ),
      );
    } catch (e) {
      debugLog('notify: $e');
    }
  }

  /// A thread wants an approval or an answer.
  static void ask(Ask a) {
    if (!Settings.i.flag('notify.asks', true) || (inFront && openThread == '${a.hub.computer.id}/${a.sid}') || inFront) return;
    final body = a.isQuestion
        ? '${asList(a.meta['questions']).firstOrNull?['question'] ?? t('It has a question for you.')}'
        : a.isDesign
        ? t('It made designs for you to choose from.')
        : '${a.meta['description'] ?? a.meta['title'] ?? a.action}\n${a.meta['command'] ?? a.resources.take(3).map(baseName).join(', ')}';
    _show(
      a.id,
      a.thread,
      body.trim(),
      channel: 'asks',
      channelName: t('Needs you'),
      ask: !a.isQuestion && !a.isDesign,
      payload: {'cid': a.hub.computer.id, 'sid': a.sid, 'rid': a.id},
    );
  }

  static void gone(String rid) {
    if (_ready) unawaited(_plugin.cancel(id: _id(rid)).catchError((_) {}));
  }

  /// The app is open: what its notifications said is on screen now.
  static Future<void> clear() async {
    if (!_ready) return;
    try {
      for (final n in await _plugin.getActiveNotifications()) {
        if (n.id != null && (n.channelId == 'asks' || n.channelId == 'done' || n.channelId == 'rafiq')) await _plugin.cancel(id: n.id!, tag: n.tag);
      }
    } catch (_) {}
  }

  /// A thread finished on a computer.
  static void finished(Hub h, J s, {bool failed = false, String error = ''}) {
    if (!Settings.i.flag('notify.done', true) || inFront) return;
    if (h.rafiqs('${s['id']}')) return; // the agent's own notification carries what it said
    _show(
      '${s['id']}',
      threadName(s),
      failed ? '${t('Stopped on an error')}${error.isEmpty ? '' : ': $error'}' : t('Finished on {}', h.computer.name),
      channel: 'done',
      channelName: t('Finished work'),
      payload: {'cid': h.computer.id, 'sid': '${s['id']}'},
    );
  }

  /// A chat's reply is ready (the app was in the background).
  static void reply(Chat c, String text) {
    if (!Settings.i.flag('notify.done', true) || inFront) return;
    final body = text.trim().replaceAll(RegExp(r'[#*`>]+'), '');
    _show(
      c.id,
      c.title.isEmpty ? t('Reply ready') : c.title,
      body.length > 180 ? '${body.substring(0, 180)}…' : body,
      channel: 'done',
      channelName: t('Finished work'),
      payload: {'chat': c.id},
    );
  }

  /// The user's agent said something while the app was in the background.
  static void rafiqSaid(String name, String text) {
    if (!Settings.i.flag('rafiq.notify', true) || inFront) return;
    final body = text.trim().replaceAll(RegExp(r'[#*`>]+'), '');
    if (body.isEmpty) return;
    // Android with push: the phone's own service shows it, so the same words from Firebase are not shown twice
    if (Push.on) return Push.note(name, body.length > 300 ? '${body.substring(0, 299)}…' : body, 'message');
    _show('rafiq', name, body.length > 240 ? '${body.substring(0, 240)}…' : body, channel: 'rafiq', channelName: name, payload: {'rafiq': 1}, loud: true, color: Color(Rafiq.i.look.accent));
  }

  /// The user's agent is calling: something can't wait (AFH 1.82). Loud, even with the app open behind another.
  static void rafiqCalling(String name, String reason) {
    if (!Settings.i.flag('rafiq.notify', true) || inFront) return;
    final body = reason.trim().isEmpty ? t('{} is calling', name) : '📞 ${reason.trim()}';
    if (Push.on) return; // the push for the call is already on its way from his computer
    _show('rafiq.call', t('{} is calling', name), body, channel: 'rafiq', channelName: name, payload: {'rafiq': 1}, loud: true, color: Color(Rafiq.i.look.accent));
  }

  /// The user's agent is waiting on an approval or an answer.
  static void rafiqNeeds(String name) {
    if (!Settings.i.flag('rafiq.notify', true) || inFront) return;
    final h = Rafiq.i.host;
    // the question itself is already on the phone, with its buttons: one notification, not two
    if (h != null && Settings.i.flag('notify.asks', true) && (Hubs.i.of(h.id)?.asks.values.any((a) => a.sid == Rafiq.i.thread) ?? false)) return;
    if (Push.on) return Push.note(name, t('{} needs you to go on.', name), 'ask');
    _show('rafiq.needs', name, t('{} needs you to go on.', name), channel: 'rafiq', channelName: name, payload: {'rafiq': 1}, loud: true, color: Color(Rafiq.i.look.accent));
  }

  /// Keeps the connection open in the background (Android) while something runs.
  static Timer? _soon;
  static bool _liveOn = false;
  static void working() {
    if (!Platform.isAndroid) return;
    _soon?.cancel();
    _soon = Timer(const Duration(milliseconds: 600), () async {
      final running = Hubs.i.threads(running: true);
      final agent = Rafiq.i.wantsLine; // the user's agent is working, or was asked to stay in touch
      final want = (Settings.i.flag('notify.live', true) && running.isNotEmpty) || agent;
      if (!want) {
        if (_liveOn) unawaited(_channel.invokeMethod('liveStop').catchError((_) => null));
        _liveOn = false;
        if (!inFront) Hubs.i.pause();
        return;
      }
      if (!_liveOn && !inFront) return; // Android only lets it start while the app is on screen
      final String title, text;
      if (running.isNotEmpty) {
        final (h, s) = running.first;
        title = running.length == 1 ? threadName(s) : t('{} threads are working', running.length);
        text = t('Connected to {}', h.computer.name);
      } else {
        title = Rafiq.i.working ? t('{} is working', Rafiq.i.name) : t('{} is with you', Rafiq.i.name);
        text = t('Connected to {}', Rafiq.i.host?.name ?? '');
      }
      final on = await _channel.invokeMethod('live', {'title': title, 'text': text}).catchError((_) => false);
      _liveOn = on == true;
    });
  }

  static bool get keepsLine => _liveOn || Platform.isIOS;

  /// Reminders the assistant sets.
  static Future<void> remind(String message, DateTime when) async {
    if (!await allowed()) throw ToolError('The user did not allow notifications for AFH.');
    await _plugin.zonedSchedule(
      id: when.millisecondsSinceEpoch ~/ 1000 % 2147483647,
      scheduledDate: tz.TZDateTime.from(when, tz.local),
      notificationDetails: const NotificationDetails(
        android: AndroidNotificationDetails('reminders', 'Reminders', channelDescription: 'Reminders the assistant sets for you', importance: Importance.high, priority: Priority.high),
        iOS: DarwinNotificationDetails(presentAlert: true, presentSound: true),
      ),
      androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
      title: t('Reminder'),
      body: message,
    );
  }
}

bool get isIOS => defaultTargetPlatform == TargetPlatform.iOS;
