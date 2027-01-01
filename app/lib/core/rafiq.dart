// Rafiq: the user's own agent. It lives on one of their computers (often a server that is always on); the phone
// talks to that computer through the AFH server: its one conversation, what it remembers, its routines, its apps
// and its browser.
import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'l10n.dart';
import 'line.dart';
import 'native.dart';
import 'provshare.dart';
import 'relay.dart';
import 'store.dart';

/// How it looks: the colours and choices of its Look, with what the phone needs filled in.
class RafiqLook {
  RafiqLook(J raw)
    : body = _colour(raw['body'], 0xFF34312F),
      body2 = _colour(raw['body2'], 0xFF161514),
      accentRaw = '${raw['accent'] ?? ''}',
      mineRaw = '${raw['mine'] ?? ''}',
      replyRaw = '${raw['reply'] ?? ''}',
      face = '${raw['face'] ?? 'bare'}',
      eyes = '${raw['eyes'] ?? 'round'}',
      mouth = '${raw['mouth'] ?? 'smile'}',
      extra = '${raw['extra'] ?? 'strands'}',
      shape = '${raw['shape'] ?? 'stone'}',
      avatar = '${raw['avatar'] ?? ''}',
      character = '${raw['character'] ?? ''}',
      kind = '${raw['kind'] ?? 'box'}',
      wear = '${raw['wear'] ?? 'none'}',
      wear2 = _colour(raw['wear2'], 0xFFFF4D5E),
      persona = '${raw['persona'] ?? 'cheerful'}',
      preset = '${raw['preset'] ?? ''}',
      moves = {if (raw['moves'] is Map) for (final e in (raw['moves'] as Map).entries) '${e.key}': '${e.value}'},
      raw = raw;
  final int body, body2, wear2;

  /// [kind]: its body (box, ball, ghost, egg, robot, mushroom, cloud, pear); [wear]: what it wears; [persona]: how it moves and
  /// reacts; [preset]: the character it was picked from ("" = made by hand).
  final String accentRaw, mineRaw, replyRaw, face, eyes, mouth, extra, shape, avatar, character, kind, wear, persona, preset;

  /// A face of its own, alive: how its character moves in each moment (idle, listen, think, work, talk, wait, sleep; joy,
  /// oops, hello played once; trail). Empty for the built-in body, which has a rig of its own.
  final Map<String, String> moves;
  final J raw;

  /// The colour his crest gives his page (AFH 1.86): the middle strand of AFH's mark.
  static const crest = 0xFFFF5F4E;

  /// His crest is on: the three strands of AFH's mark. Anything that is not another thing to have on top is the crest
  /// (an AFH before 1.86 still says tuft or antenna: the crest stands where they did).
  bool get wearsCrest => !const {'none', 'halo', 'cat', 'bunny', 'bear', 'horns'}.contains(extra);

  /// His page takes its colour from his crest, not from his body: he wears it over a body with no colour of its own
  /// (ink, graphite), with the face he came with, and was given no accent. The same rule as the Windows app's
  /// (web/js/agent.js pageColours) and the engine's (peers.look_colour).
  bool get crestColoured => accentRaw.isEmpty && avatar.isEmpty && extra == 'strands' && _plain(body);

  /// A body dark enough that dark eyes would be lost on it: a bare face on it is lit in bone white.
  bool get darkBody {
    double lin(int v) => math.pow(v / 255, 2.2).toDouble();
    return .2126 * lin((body >> 16) & 255) + .7152 * lin((body >> 8) & 255) + .0722 * lin(body & 255) < .17;
  }

  static bool _plain(int c) {
    final r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
    return (math.max(r, math.max(g, b)) - math.min(r, math.min(g, b))) / 255 < .12;
  }

  int get accent => accentRaw.isEmpty ? (crestColoured ? crest : body) : _colour(accentRaw, body);

  /// The messages' own colours in its chat, when one was given by its code: yours, and its own. Null: they follow its colour.
  int? get mine => mineRaw.isEmpty ? null : _colour(mineRaw, body);
  int? get reply => replyRaw.isEmpty ? null : _colour(replyRaw, body);

  /// A colour as it is kept (#rrggbb) from what was typed: with or without the #, three digits, any case. Null when it is not one.
  static String? code(String typed) {
    var s = typed.trim().replaceFirst('#', '');
    if (RegExp(r'^[0-9a-fA-F]{3}$').hasMatch(s)) s = s.split('').map((c) => '$c$c').join();
    return RegExp(r'^[0-9a-fA-F]{6}$').hasMatch(s) ? '#${s.toLowerCase()}' : null;
  }

  static int _colour(Object? v, int fallback) {
    final s = '${v ?? ''}';
    if (s.length != 7 || !s.startsWith('#')) return fallback;
    final n = int.tryParse(s.substring(1), radix: 16);
    return n == null ? fallback : 0xFF000000 | n;
  }

  String get key => '$body.$body2.$face.$eyes.$mouth.$extra.$shape.$kind.$wear.$wear2.${avatar.length}.${avatar.hashCode}.${moves.values.join(',')}';
}

/// One step in words: what he said it is for, or what it did, its pattern in the user's language ("Opened {}") with its
/// one argument. '' when the step came with neither (an AFH before 1.81).
String stepLine(J l) {
  final why = '${l['why'] ?? ''}'.trim();
  if (why.isNotEmpty) return why;
  final text = '${l['text'] ?? ''}';
  if (text.isEmpty) return '';
  return text.contains('{}') ? t(text, '${l['arg'] ?? ''}') : t(text);
}

String hex(int argb) => '#${(argb & 0xFFFFFF).toRadixString(16).padLeft(6, '0')}';

class Rafiq extends ChangeNotifier {
  Rafiq._();
  static final Rafiq i = Rafiq._();

  Computer? host; // the computer it lives on
  J view = {};
  bool loaded = false, finding = false;
  String? error;

  /// Messages on their way, shown at once.
  final List<(String, String, List<Att>)> sending = [];

  /// Goes up by one each time it has something new to say: its body hops.
  final joy = ValueNotifier<int>(0);

  /// He is calling (AFH 1.82): the reason and when, until you answer, decline, or it stops ringing.
  final ring = ValueNotifier<J?>(null);
  String _rang = '';

  /// What he does on his own: the dial, the night review, what he watches, today's plan (AFH 1.82 and later).
  J get initiative => asMap(view['initiative']);
  bool get hasInitiative => view['initiative'] is Map;

  /// Pick up or decline his call. Picking up opens the call screen (the caller does that).
  Future<void> answerRing(bool yes) async {
    ring.value = null;
    try {
      await _do('companion', {'call': yes ? 'answer' : 'decline'});
    } catch (_) {}
  }

  void _ringing(Object? c) {
    if (c is! Map) {
      if (ring.value != null) ring.value = null;
      return;
    }
    final call = asMap(c);
    final id = '${call['id'] ?? ''}';
    if (id.isEmpty || id == _rang) return;
    _rang = id;
    ring.value = call;
    Notify.rafiqCalling(name, '${call['reason'] ?? ''}');
  }

  /// The newest thing it said (for the card on Home).
  String said = '';

  Timer? _timer;
  bool _watching = false, _busy = false, _front = true;
  String _lastSeen = '';
  int _waitingSeen = 0;
  DateTime _found = DateTime.fromMillisecondsSinceEpoch(0);

  // ---- what the screens read ----
  J get profile => asMap(view['profile']);
  String get name => '${profile['name'] ?? Settings.i.str('rafiq.name', 'Rafiq')}';
  RafiqLook get look => RafiqLook(asMap(profile['look']).isEmpty ? _keptLook() : asMap(profile['look']));
  List<J> get messages => asList(view['messages']);
  List<J> get waiting => asList(view['waiting']);
  List<String> get memory => [for (final m in (view['memory'] as List? ?? const [])) '$m'];

  /// How many lines its memory holds at most (AFH 1.68 says; 200 since then).
  int get memoryMax => view['memoryMax'] is num ? (view['memoryMax'] as num).toInt() : 200;

  /// The projects it runs through AFH, kept by AFH itself: name, computer, folder, sessions, how the last one ended.
  List<J> get projects => [
    for (final m in (view['projects'] as List? ?? const []))
      if (m is Map) asMap(m),
  ];
  List<J> get routines => asList(view['routines']);
  String get checkin => '${view['checkin'] ?? ''}';

  /// What wakes it when something happens (a mail, a page, a file, a link). Null when its computer's AFH is too old for them.
  List<J>? get triggers => view['triggers'] == null ? null : asList(view['triggers']);

  /// Its Telegram bot, where it reaches the user with AFH closed: {on, bot, paired, who, link}.
  J get telegram => asMap(asMap(view['channels'])['telegram']);
  bool get hasChannels => view['channels'] != null;
  String get thread => '${view['thread'] ?? Settings.i.str('rafiq.thread')}';

  /// Is this thread on that computer the agent's own conversation?
  bool isIts(String computer, String sid) => sid.isNotEmpty && sid == thread && computer == (host?.id ?? Settings.i.str('rafiq.host'));
  String get doing => '${view['doing'] ?? ''}';

  /// The step he is on, in words: his own when he gave them, else what it does ("Opened booking.com"); '' from an
  /// AFH before 1.81 there.
  String get doingLine => stepLine(asMap(view['doingLine']));

  /// It is writing to you right now (its computer says so); null from an older AFH there.
  bool? get typing => view['typing'] as bool?;

  /// The work it handed to AFH sessions (its own machine or your computers): when it left, when it came back, where.
  List<J> get jobs => asList(view['jobs']);

  /// His day in one view (AFH 1.72+ where he lives): what waits for you, what he works on, what comes next, what he
  /// finished and what he made. An older AFH there sends none.
  J get board => asMap(view['board']);
  bool get hasBoard => view['board'] is Map;

  /// Those it is out working on right now.
  List<J> get outJobs => [for (final j in jobs) if (j['ended'] == null && !const {'done', 'failed', 'stopped'}.contains('${j['state']}')) j];

  /// Paused by the user: it finished its step and waits (runner.Run.pause).
  bool get paused => view['paused'] == true;

  /// A "not a robot" check stopped it: {site, kind}. The user passes it on its screen.
  J? get check => view['check'] is Map ? asMap(view['check']) : null;

  /// The user's computers that take work from it down their line, and the tasks it gave them (desk.py).
  List<J> get deskComputers => asList(asMap(view['desk'])['computers']);
  List<J> get deskTasks => asList(asMap(view['desk'])['tasks']);
  bool get browser => view['browser'] == true;
  J get model => asMap(asMap(view['abilities'])['model']);
  List<J> get apps => asList(asMap(view['abilities'])['apps']);
  bool get online => host == null ? false : onLine ? (Lines.i.online[host!.id] ?? true) : host!.online;

  /// It lives on the user's server and this phone reaches it down its own line (no computer, no account needed).
  bool get onLine => host?.id.startsWith(linePrefix) == true;
  LineRow? get line => onLine ? Lines.i.find(host!.id) : null;

  /// awake | working | waiting | asleep (its computer is off) | lost (no computer has it)
  String get state {
    if (host == null) return 'lost';
    if (!online || (error != null && !loaded)) return 'asleep';
    final s = '${view['state'] ?? 'idle'}';
    if (sending.isNotEmpty && s == 'idle') return 'working';
    return s == 'idle' ? 'awake' : s;
  }

  bool get working => state == 'working' || state == 'waiting';
  Pc? get pc {
    if (host == null) return null;
    final l = line;
    if (l != null) return LinePc(l);
    return onLine ? null : Pc(host!);
  }

  DateTime? _synced;
  Future<void>? _syncing;

  /// The phone and Rafiq's computer keep one set of providers: what is added in AFH on the phone is there
  /// for Rafiq, with every account, and what its computer has is here. At most once in 45 seconds.
  Future<void> shareProviders({bool force = false}) {
    final p = pc;
    if (p == null || !online) return Future.value();
    if (!onLine && !Account.i.sync) return Future.value(); // Sync off: the computers keep their own sign-ins
    if (!force && _synced != null && DateTime.now().difference(_synced!) < const Duration(seconds: 45)) return Future.value();
    return _syncing ??= syncProviders(p).then<void>((_) => _synced = DateTime.now()).catchError((Object _) {}).whenComplete(() => _syncing = null);
  }

  J _keptLook() {
    try {
      return asMap(jsonDecode(Settings.i.str('rafiq.look', '{}')));
    } catch (_) {
      return {};
    }
  }

  // ---- finding it ----

  /// Which computer it lives on: the one chosen before, or the one the user's computers call its home.
  Future<void> find({bool force = false}) async {
    if (finding) return;
    if (!force && host != null && online && DateTime.now().difference(_found).inSeconds < 60) return;
    finding = true;
    try {
      await Lines.i.load();
      final kept = Settings.i.str('rafiq.host');
      // a Rafiq on the user's own server, reached down this phone's line: the one chosen, or the only one there is
      final lines = Lines.i.rows;
      final viaLine = lines.where((l) => l.id == kept).firstOrNull ??
          (kept.isEmpty || kept.startsWith(linePrefix) || !Account.i.sync ? lines.firstOrNull : null);
      if (viaLine != null) {
        if (host?.id != viaLine.id) {
          view = {};
          loaded = false;
          error = null;
        }
        host = viaLine.computer(online: Lines.i.online[viaLine.id] ?? true);
        Settings.i.put('rafiq.host', viaLine.id, quiet: true);
        _found = DateTime.now();
        return;
      }
      // Sync off: the Rafiq of a computer stays on that computer (the AFH server doesn't pass it to the phone)
      final all = Account.i.sync ? Account.i.computers : <Computer>[];
      final able = [for (final c in all) if (c.online && c.atLeast(1, 42)) c];
      Computer? pick = able.where((c) => c.id == kept).firstOrNull;
      if (pick == null && able.isNotEmpty) {
        // any of them knows where it lives
        for (final c in able) {
          try {
            final o = asMap(await Pc(c).get('/api/agent'));
            final home = '${o['home'] ?? 'self'}';
            pick = home == 'self' ? c : (able.where((x) => x.id == home).firstOrNull ?? c);
            break;
          } catch (_) {}
        }
      }
      pick ??= all.where((c) => c.id == kept).firstOrNull;
      if (pick?.id != host?.id) {
        host = pick;
        view = {};
        loaded = false;
        error = null;
      } else if (pick != null) {
        host = pick; // the same computer, as it is now (online or not)
      }
      if (pick != null && pick.online) Settings.i.put('rafiq.host', pick.id, quiet: true);
      _found = DateTime.now();
    } finally {
      finding = false;
      notifyListeners();
    }
  }

  /// Talk to the Rafiq at the end of this line from now on (put there or connected from this phone).
  Future<void> useLine(LineRow l) async {
    Settings.i.put('rafiq.host', l.id, quiet: true);
    host = l.computer(online: Lines.i.online[l.id] ?? true);
    view = {};
    loaded = false;
    error = null;
    notifyListeners();
    await refresh();
    unawaited(shareProviders(force: true)); // its model sign-ins: the phone's, sealed, down the line
  }

  /// Forgets a line on this phone (Rafiq stays on the server).
  Future<void> forgetLine(String id) async {
    await Lines.i.remove(id);
    if (host?.id == id) {
      host = null;
      view = {};
      loaded = false;
      Settings.i.put('rafiq.host', '', quiet: true);
      await find(force: true);
    }
    notifyListeners();
  }

  /// The user's own choice of where it lives (Settings).
  Future<void> moveTo(Computer c) async {
    Settings.i.put('rafiq.host', c.id, quiet: true);
    host = c;
    view = {};
    loaded = false;
    error = null;
    notifyListeners();
    await refresh();
  }

  // ---- its conversation ----

  void _take(Object? got) {
    final v = asMap(got);
    if (v['messages'] is! List) return;
    final before = _newest(view);
    view = v;
    _overlay(); // a change of its look still on its way stays on the screen
    loaded = true;
    error = v['error'] == null ? null : '${v['error']}';
    final now = _newest(v);
    if (before.isNotEmpty && now.isNotEmpty && now != before) joy.value++;
    if (now.isNotEmpty) _lastSeen = now;
    for (final m in messages.reversed) {
      if (m['role'] == 'agent' && '${m['text'] ?? ''}'.isNotEmpty) {
        said = '${m['text']}';
        break;
      }
    }
    _waitingSeen = waiting.length;
    final have = {for (final m in messages) if (m['role'] == 'user') '${m['text']}'.trim()};
    sending.removeWhere((s) => s.$3.isEmpty && have.contains(s.$2.trim()));
    Settings.i.put('rafiq.name', name, quiet: true);
    if ('${v['thread'] ?? ''}'.isNotEmpty) Settings.i.put('rafiq.thread', '${v['thread']}', quiet: true);
    Settings.i.put('rafiq.look', jsonEncode(asMap(profile['look'])), quiet: true);
    // it may live somewhere else than the computer that answered: talk to its home from now on
    final home = '${v['home'] ?? 'self'}';
    if (home != 'self' && home != host?.id) {
      final there = Account.i.computers.where((c) => c.id == home && c.online).firstOrNull;
      if (there != null) {
        host = there;
        Settings.i.put('rafiq.host', there.id, quiet: true);
      }
    }
  }

  /// Its finished words that came after the message with this id (all of them when it is empty): what a call reads aloud.
  List<J> saidAfter(String id) {
    final all = messages;
    final at = id.isEmpty ? -1 : all.lastIndexWhere((m) => '${m['id']}' == id);
    return [
      for (final m in all.skip(at + 1))
        if (m['role'] == 'agent' && m['live'] != true && '${m['text'] ?? ''}'.trim().isNotEmpty) m,
    ];
  }

  /// The id of the newest message of any kind.
  String get lastId => messages.isEmpty ? '' : '${messages.last['id']}';

  /// The id of its newest finished words.
  String _newest(J v) {
    for (final m in asList(v['messages']).reversed) {
      if (m['role'] == 'agent' && m['live'] != true && '${m['text'] ?? ''}'.isNotEmpty) return '${m['id']}';
    }
    return '';
  }

  Future<void> refresh() async {
    if (_busy) return;
    if (host == null || !online) await find(force: host != null);
    final p = pc;
    if (p == null || !online) {
      if (line != null) unawaited(Lines.i.check(line!)); // asleep: look again whether the server is back
      notifyListeners();
      return;
    }
    _busy = true;
    try {
      _take(await p.get('/api/agent/chat'));
      if (line != null) {
        Lines.i.online[host!.id] = true;
        unawaited(joinAccount(line!));
        unawaited(keepRafiqNew(line!));
      }
    } on ApiError catch (e) {
      error = e.message;
      if (line != null && e.status == 0) Lines.i.online[host!.id] = false;
      if (e.offline) {
        unawaited(Account.i.refresh().then((_) => find(force: true)));
      }
    } catch (e) {
      error = '$e';
    } finally {
      _busy = false;
      notifyListeners();
    }
  }

  Future<J> _do(String what, [J body = const {}]) async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    final got = asMap(await p.post('/api/agent/chat/$what', body));
    _take(got);
    notifyListeners();
    return got;
  }

  /// Words, photos and files for it. The files go to its computer first, then the message names them.
  /// [voice]: said on a call, so its answer comes back short and made for the ear.
  Future<void> send(String text, {List<Att> files = const [], bool voice = false}) async {
    text = text.trim();
    if (text.isEmpty && files.isEmpty) return;
    final p = pc;
    if (files.isNotEmpty && p != null && !p.computer.atLeast(1, 50)) {
      throw ApiError(t('Update AFH on {} to 1.50 to send photos and files to {}.', p.computer.name, name), 0);
    }
    final mine = (newId(), text, List<Att>.of(files));
    sending.add(mine);
    notifyListeners();
    _soon(200);
    try {
      final paths = <String>[];
      for (final f in files) {
        paths.add(await p!.upload(f.label, await f.file.readAsBytes(), f.mime));
      }
      await _do('send', {'text': text, if (paths.isNotEmpty) 'files': paths, if (voice) 'voice': true});
    } catch (_) {
      sending.remove(mine);
      notifyListeners();
      rethrow;
    }
    if (sending.remove(mine)) notifyListeners(); // the answer already holds the message
    _soon(500);
  }

  Future<void> stop() => _do('stop');
  Future<void> pause(bool on) => _do('pause', {'on': on});
  Future<void> deskOp(String op, String id) => _do('desk', {'op': op, 'id': id});

  /// The user's answer to what a task he sent waits on (a question, or a choice between designs), given in his
  /// chat: it goes through him to the computer that task runs on.
  Future<void> taskAnswer(String job, String rid, {String decision = 'answer', List<J>? answers}) async {
    await _do('desk', {'op': 'answer', 'id': job, 'rid': rid, 'decision': decision, 'answers': ?answers});
    _soon(400);
  }

  /// One screen of the designs that task is asking about, as HTML.
  Future<String> taskFile(String job, String path) async {
    final p = pc;
    if (p == null) return '';
    return '${asMap(await p.post('/api/agent/chat/desk', {'op': 'file', 'id': job, 'path': path}))['html'] ?? ''}';
  }

  // ---- a live voice call ----

  /// What a live voice model is told before a call so that it speaks as this agent: written by its computer
  /// from its name, character, memory and the last things said.
  Future<String> callBrief() async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    if (!p.computer.atLeast(1, 51)) throw ApiError(t('Update AFH on {} to 1.51 for the live voice.', p.computer.name), 0);
    return '${asMap(await p.post('/api/agent/chat/call'))['brief'] ?? ''}';
  }

  final List<J> _callLines = [];
  Timer? _callTimer;
  bool _keeping = false;

  /// Words said on a live call ('user' or 'agent'). They are kept in its conversation, in order, once it is
  /// not in the middle of something (so they never land inside a reply it is writing).
  void callSaid(String who, String text) {
    if (text.trim().isEmpty) return;
    _callLines.add({'who': who, 'text': text.trim()});
    _callTimer ??= Timer.periodic(const Duration(seconds: 2), (_) => keepCall());
  }

  Future<void> keepCall() async {
    if (_callLines.isEmpty) {
      _callTimer?.cancel();
      _callTimer = null;
      return;
    }
    if (_keeping || pc == null || !online || working || sending.isNotEmpty) return;
    _keeping = true;
    final lines = List<J>.of(_callLines);
    try {
      await _do('call', {'said': lines});
      _callLines.removeRange(0, lines.length);
    } catch (_) {
    } finally {
      _keeping = false;
    }
  }

  // Its name, look and personality change on the phone at once; its computer hears it behind. Taps that come
  // while one is on its way are sent together afterwards, and an answer on its way never undoes a newer tap.
  J _unsent = {}, _flying = {};
  bool _sendingProfile = false;

  static J _patched(J base, J patch) => {
    ...base,
    ...patch,
    if (patch['look'] is Map) 'look': {...asMap(base['look']), ...asMap(patch['look'])},
  };

  void _overlay() {
    if (_flying.isEmpty && _unsent.isEmpty) return;
    view = {...view, 'profile': _patched(_patched(profile, _flying), _unsent)};
    Settings.i.put('rafiq.look', jsonEncode(asMap(profile['look'])), quiet: true);
  }

  Future<void> setProfile(J fields) async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    _unsent = _patched(_unsent, fields);
    _overlay();
    notifyListeners();
    if (_sendingProfile) return;
    _sendingProfile = true;
    try {
      while (_unsent.isNotEmpty) {
        _flying = _unsent;
        _unsent = {};
        try {
          final got = await p.post('/api/agent/chat/profile', _flying);
          _flying = {};
          _take(got);
        } catch (_) {
          _flying = {};
          _unsent = {};
          unawaited(refresh()); // show what its computer really has
          rethrow;
        }
      }
    } finally {
      _sendingProfile = false;
      notifyListeners();
    }
  }

  // ---- how it lives with the user (AFH 1.55: companion.py) ----

  /// Its rules, quiet hours, morning brief, chat memory size… (empty from an AFH before 1.55).
  J get companion => asMap(view['companion']);
  bool get hasCompanion => view['companion'] is Map;

  /// What it learned by itself and the user hasn't said is right yet.
  List<String> get unsure => [for (final m in (view['unsure'] as List? ?? const [])) '$m'];
  bool get quiet => view['quiet'] == true;
  Future<void> setCompanion(J patch) => _do('companion', patch);
  Future<void> react(String id, String emoji) => _do('react', {'id': id, 'emoji': emoji});
  Future<void> foldNow() => _do('compact');

  /// His AFH can go back in the conversation (1.84 on).
  bool get canRewind => view['rewinds'] == true;

  /// The conversation back to before a message: `back` (its words come back to edit), `again` (the same message once
  /// more, for another answer), `undo` (what the last `back` took away returns).
  Future<J> rewind(String op, {String id = '', bool files = false}) async {
    final got = await _do('rewind', {'op': op, 'id': id, 'files': files});
    if (op == 'again') _soon(400);
    return asMap(got['back']);
  }
  Future<void> resetBrowser() => _do('reset', {'what': 'browser'});

  /// Which parts of him are not as he came, and the lines of his memory that speak of who he is now (AFH 1.88 on).
  /// Null from an older AFH: there is nothing to offer then.
  J? get original => view['original'] is Map ? asMap(view['original']) : null;
  List<String> get notOriginal => [for (final x in (original?['changed'] as List? ?? const [])) '$x'];

  /// Parts of him back to how he came: face, colours, name, page, voice, memory. [forget]: the memory lines that go
  /// with "memory" (only lines his AFH offered are taken).
  Future<void> backToOriginal(List<String> parts, {List<String> forget = const []}) async {
    _unsent = {}; // a change of his look that had not left yet does not come back over it
    await _do('reset', {'what': 'original', 'parts': parts, 'forget': forget});
  }
  Future<void> resetAll({bool apps = true}) async {
    await _do('reset', {'what': 'all', 'confirm': 'reset', 'apps': apps});
    Settings.i.put('rafiq.name', '', quiet: true);
    Settings.i.put('rafiq.look', '{}', quiet: true);
  }

  /// The health of the computer it lives on: disk, memory, load, its browser, its model.
  Future<J> health() async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    return asMap(asMap(await p.post('/api/agent/chat/health'))['health']);
  }
  Future<void> setMemory(J change) => _do('memory', change);
  Future<void> setRoutine(J change) => _do('routine', change);
  Future<void> setTrigger(J change) => _do('trigger', change);
  Future<void> setChannel(J change) => _do('channel', change);
  Future<J> models() async => asMap(await pc!.post('/api/agent/chat/models'));
  Future<void> setModel(J ref) => _do('model', ref);

  /// What is left on the plans its machine is signed in to, its own model's first (engine: peers.agent_usage). The
  /// last answer is kept, so a page opens with numbers and then refreshes them.
  J usageNow = const {};
  Future<J> usage({bool force = false}) async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    usageNow = asMap(await p.post('/api/agent/chat/usage', {if (force) 'force': true}));
    return usageNow;
  }
  /// Its vault: {action: list | save | remove, …}. Values go in and never come back (engine/vault.py).
  List<J>? vaultNow;
  Object? vaultKindsNow; // the kinds that machine's vault keeps, as it sent them (core/vault_kinds.dart)
  Future<List<J>> vault(J body) async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    final all = asMap(await p.post('/api/agent/chat/vault', body));
    if (all['types'] is List) vaultKindsNow = all['types'];
    final got = all['items'];
    return vaultNow = [for (final i in got is List ? got : const []) if (i is Map) asMap(i)];
  }

  /// Its people: other people's agents it can talk to (engine/people.py). {op: list | me | invite | look | join |
  /// set | remove | history, …}; every answer carries the page again, or `error` with a sentence for the user.
  J? peopleNow;
  Future<J> people(J body) async {
    final p = pc;
    if (p == null) throw ApiError(t('No computer of yours has {} yet.', name), 0);
    final got = asMap(await p.post('/api/agent/chat/people', body));
    if (got['contacts'] is List) peopleNow = got;
    return got;
  }

  Future<J> appsDo(J body) async {
    final got = asMap(await pc!.post('/api/agent/chat/apps', body));
    return got;
  }

  Future<void> answer(String rid, String decision, {String? message, List<J>? answers}) async {
    final p = pc;
    if (p == null) return;
    _take(await p.post('/api/agent/chat/answer/$rid', {'decision': decision, 'message': ?message, 'answers': ?answers}));
    notifyListeners();
    _soon(400);
  }

  // ---- keeping up ----

  /// Its screen is open: follow it closely.
  void watch(bool on) {
    if (_watching == on) return;
    _watching = on;
    if (on) unawaited(refresh());
    _soon(on ? 600 : 4000);
  }

  /// The app came to the front or went to the back.
  void front(bool on) {
    _front = on;
    _soon(on ? 300 : 6000);
  }

  /// Should Android keep the connection open in the background (with its small notification)?
  bool get wantsLine => host != null && online && (working || Settings.i.flag('rafiq.touch'));

  void start() {
    Account.i.addListener(_accountChanged);
    unawaited(Lines.i.load());
    _soon(1500);
  }

  void _accountChanged() {
    final h = host;
    if (h != null) {
      final now = Account.i.computers.where((c) => c.id == h.id).firstOrNull;
      if (now != null && (now.online != h.online || now.version != h.version)) {
        host = now;
        notifyListeners();
        if (now.online) _soon(300);
      }
    } else if (Account.i.signedIn) {
      _soon(400);
    }
    if (_syncWas != Account.i.sync) {
      _syncWas = Account.i.sync;
      unawaited(find(force: true).then((_) => refresh()));
    }
  }

  bool? _syncWas;

  void _soon(int ms) {
    _timer?.cancel();
    _timer = Timer(Duration(milliseconds: ms), _tick);
  }

  /// Stop looking altogether: the pictures in the tests end with nothing left running.
  @visibleForTesting
  void still() {
    _timer?.cancel();
    _timer = null;
    _watching = false;
    error = null;
    notifyListeners();
  }

  Future<void> _tick() async {
    if (!Account.i.signedIn && Lines.i.rows.isEmpty) return _soon(20000); // no account and no server of its own yet
    try {
      if (_front && _watching) {
        await refresh();
      } else {
        await _pulse();
      }
    } catch (_) {}
    Notify.working();
    final int next;
    if (_front) {
      next = _watching ? (working || sending.isNotEmpty ? 1100 : 3200) : (working ? 5000 : 25000);
    } else if (Notify.keepsLine && wantsLine) {
      next = working ? 4000 : 20000;
    } else {
      return; // resting until the app is opened again
    }
    _soon(next);
  }

  /// A few words on it (cheap): its state and newest message. In the background this is what tells the user.
  Future<void> _pulse() async {
    if (host == null || !online) await find();
    final p = pc;
    if (p == null || !online) return;
    final J got;
    try {
      got = asMap(await p.get('/api/agent/pulse'));
    } on ApiError catch (e) {
      if (e.offline) unawaited(Account.i.refresh());
      return;
    }
    if (got['error'] != null) return;
    final last = asMap(got['last']);
    final id = '${last['id'] ?? ''}';
    final waitingNow = (got['waiting'] as num?)?.toInt() ?? 0;
    view = {
      ...view,
      'state': got['state'],
      'doing': got['doing'] ?? '',
      'doingLine': got['doingLine'] ?? const {},
      'browser': got['browser'] == true,
      if ('${got['thread'] ?? ''}'.isNotEmpty) 'thread': got['thread'],
      if (view['profile'] == null || '${got['name']}' != name) 'profile': {...profile, 'name': got['name'], 'look': got['look']},
    };
    loaded = true;
    error = null;
    if ('${got['thread'] ?? ''}'.isNotEmpty) Settings.i.put('rafiq.thread', '${got['thread']}', quiet: true);
    if (id.isNotEmpty) said = '${last['text'] ?? ''}';
    if (id.isNotEmpty && id != _lastSeen) {
      if (_lastSeen.isNotEmpty) {
        joy.value++;
        if (got['quiet'] != true) Notify.rafiqSaid(name, '${last['text'] ?? ''}'); // the user's quiet hours: no sound, it waits in the chat
      }
      _lastSeen = id;
    }
    if (waitingNow > _waitingSeen && got['quiet'] != true) Notify.rafiqNeeds(name);
    _waitingSeen = waitingNow;
    _ringing(got['calling']);
    notifyListeners();
  }
}

// ---- its browser, live ---------------------------------------------------------------------

/// Where its pointer is and what it just did there.
class DevicePoint {
  DevicePoint(this.x, this.y, this.kind, this.what, this.seq);
  final double x, y;
  final String kind, what;
  final int seq;
}

/// The agent's browser as it is right now: pictures as they come, its pointer, and the user's own hands on it
/// (Take control). One of these per open view.
class DeviceLink extends ChangeNotifier {
  DeviceLink(this.pc);
  final Pc pc;

  final frame = ValueNotifier<Uint8List?>(null);
  final point = ValueNotifier<DevicePoint?>(null);
  bool open = false, working = false, control = false, live = false, away = false;
  J? check; // a "not a robot" check on its page: {site, kind}
  J? rec; // recording "show it once": {steps, since}
  String url = '', what = '';
  double width = 1280, height = 800;
  String? error;
  int frames = 0;

  http.Client? _client;
  bool _stopped = false;
  int _seq = 0;
  final List<J> _queue = [];
  Timer? _flush;
  bool _sending = false;

  void start() {
    _stopped = false;
    unawaited(_loop());
  }

  void stop() {
    _stopped = true;
    _flush?.cancel();
    _client?.close();
    _client = null;
  }

  @override
  void dispose() {
    stop();
    frame.dispose();
    point.dispose();
    super.dispose();
  }

  Future<void> _loop() async {
    var wait = 600;
    while (!_stopped) {
      final client = http.Client();
      _client = client;
      try {
        final req = http.Request('GET', Uri.parse(pc.url('/api/agent/device/stream')))..headers.addAll(pc.headers);
        final res = await client.send(req).timeout(const Duration(seconds: 25));
        if (res.statusCode != 200) {
          final text = await res.stream.bytesToString().timeout(const Duration(seconds: 10), onTimeout: () => '');
          String? m;
          try {
            m = asMap(jsonDecode(text))['error'] as String?;
          } catch (_) {}
          throw ApiError(m ?? (res.statusCode == 404 ? t('Update AFH on {} to 1.48 to see its browser live.', pc.computer.name) : 'HTTP ${res.statusCode}'), res.statusCode);
        }
        live = true;
        error = null;
        wait = 600;
        notifyListeners();
        final buf = BytesBuilder(copy: false);
        var have = Uint8List(0);
        await for (final chunk in res.stream) {
          if (_stopped) break;
          if (have.isEmpty) {
            have = chunk is Uint8List ? chunk : Uint8List.fromList(chunk);
          } else {
            buf
              ..add(have)
              ..add(chunk);
            have = buf.takeBytes();
          }
          var at = 0;
          while (have.length - at >= 5) {
            final n = (have[at + 1] << 24) | (have[at + 2] << 16) | (have[at + 3] << 8) | have[at + 4];
            if (have.length - at - 5 < n) break;
            final body = Uint8List.sublistView(have, at + 5, at + 5 + n);
            if (have[at] == 70) {
              frames++;
              frame.value = Uint8List.fromList(body);
            } else if (have[at] == 74) {
              try {
                _note(asMap(jsonDecode(utf8.decode(body))));
              } catch (_) {}
            }
            at += 5 + n;
          }
          have = at == 0 ? have : Uint8List.fromList(Uint8List.sublistView(have, at));
        }
      } catch (e) {
        if (!_stopped) error = e is ApiError ? e.message : t('The line to {} dropped. Trying again…', pc.computer.name);
      } finally {
        client.close();
      }
      if (_stopped) return;
      live = false;
      notifyListeners();
      await Future<void>.delayed(Duration(milliseconds: wait));
      wait = (wait * 2).clamp(600, 6000);
    }
  }

  void _note(J n) {
    switch ('${n['t']}') {
      case 'state':
        _state(n);
      case 'url':
        url = '${n['url'] ?? ''}';
      case 'act':
        what = '${n['what'] ?? ''}';
        final x = (n['x2'] ?? n['x']) as num?, y = (n['y2'] ?? n['y']) as num?;
        if (x != null && y != null) point.value = DevicePoint(x.toDouble(), y.toDouble(), '${n['kind'] ?? ''}', what, ++_seq);
      case 'control':
        control = n['on'] == true;
        away = n['away'] == true;
      case 'error':
        error = '${n['error'] ?? ''}';
      case 'check':
        check = n['check'] is Map ? asMap(n['check']) : null;
      case 'rec':
        rec = n['rec'] is Map ? asMap(n['rec']) : null;
      default:
        return;
    }
    notifyListeners();
  }

  void _state(J n) {
    open = n['open'] == true;
    working = n['working'] == true;
    control = n['control'] == true;
    check = n['check'] is Map ? asMap(n['check']) : null;
    rec = n['rec'] is Map ? asMap(n['rec']) : null;
    if (n['url'] != null) url = '${n['url']}';
    final w = (n['width'] as num?)?.toDouble() ?? 0, h = (n['height'] as num?)?.toDouble() ?? 0;
    if (w > 0 && h > 0) {
      width = w;
      height = h;
    }
    if (!open) frame.value = null;
  }

  Future<void> _op(J body) async {
    final got = asMap(await pc.post('/api/agent/device', body));
    if (got['error'] != null) throw ApiError('${got['error']}', 400);
    if (got.containsKey('open')) _state(got);
    notifyListeners();
  }

  Future<void> take() => _op({'op': 'take'});
  Future<void> release() => _op({'op': 'release'});
  Future<void> nav(String go) => _op({'op': 'nav', 'go': go});

  /// Show it once (showme.py): record what the user does here; stop with a name (and maybe a repeat) to teach it.
  Future<void> record() => _op({'op': 'record', 'on': true});
  Future<J> finishRecording({required bool save, String name = '', String every = '', String time = '09:00', int weekday = 0}) async {
    final got = asMap(await pc.post('/api/agent/device', {'op': 'record', 'on': false, 'save': save, 'name': name, 'every': every, 'time': time, 'weekday': weekday}));
    if (got['error'] != null) throw ApiError('${got['error']}', 400);
    if (got.containsKey('open')) _state(got);
    notifyListeners();
    return got;
  }

  /// ChatGPT (chat) / Gemini (web): its browser opens the site's sign-in page, and the wheel is the user's.
  Future<void> signIn(String provider) => _op({'op': 'signin', 'provider': provider});

  /// Saves the login its browser now holds as that provider there: {ok, account} or {ok: false, error}.
  Future<J> signedIn(String provider) async =>
      asMap(await pc.call('POST', '/api/agent/device', body: {'op': 'signed-in', 'provider': provider}, timeout: const Duration(seconds: 150)));

  /// One mouse, wheel or key event of the user's. They go out in small batches, many a second.
  void input(J e) {
    if (!control) return;
    final last = _queue.isEmpty ? null : _queue.last;
    if (last != null && e['k'] == 'm' && last['k'] == 'm') {
      _queue[_queue.length - 1] = e;
    } else if (last != null && e['k'] == 'w' && last['k'] == 'w') {
      _queue[_queue.length - 1] = {...e, 'dx': (last['dx'] as num) + (e['dx'] as num), 'dy': (last['dy'] as num) + (e['dy'] as num)};
    } else {
      _queue.add(e);
    }
    _flush ??= Timer(const Duration(milliseconds: 28), _send);
  }

  Future<void> _send() async {
    _flush = null;
    if (_sending || _queue.isEmpty || _stopped) return;
    _sending = true;
    final batch = _queue.take(80).toList();
    _queue.removeRange(0, batch.length);
    try {
      await pc.post('/api/agent/device', {'op': 'input', 'events': batch});
    } on ApiError catch (e) {
      if (e.message.contains('Take control')) {
        control = false;
        notifyListeners();
      }
    } catch (_) {}
    _sending = false;
    if (_queue.isNotEmpty && !_stopped) _flush ??= Timer(const Duration(milliseconds: 12), _send);
  }
}
