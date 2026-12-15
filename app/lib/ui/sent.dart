// What Rafiq sent in his chat: a song with a player, a picture, a video, any other file to open, save or share.
//
// A file is brought here in pieces, so a long song crosses the account's line like a short one, and stays in the app's
// cache for the next time. Sound is played by the phone's own player (MainActivity.kt, AppDelegate.swift).
import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:crypto/crypto.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import '../core/l10n.dart';
import '../core/rafiq.dart';
import '../core/relay.dart';
import '../core/store.dart';
import 'kit.dart';
import 'look.dart';
import 'media.dart';
import 'motion.dart';

class SentFile {
  SentFile(J m)
    : path = '${m['path'] ?? ''}',
      name = '${m['name'] ?? ''}'.isEmpty ? baseName('${m['path'] ?? ''}') : '${m['name']}',
      mime = '${m['mime'] ?? ''}',
      caption = '${m['caption'] ?? ''}',
      size = (m['size'] as num?)?.toInt() ?? 0;
  final String path, name, mime, caption;
  final int size;

  bool get sound => mime.startsWith('audio/');
  bool get video => mime.startsWith('video/');
  bool get picture => RegExp(r'\.(png|jpe?g|gif|webp)$', caseSensitive: false).hasMatch(path);

  static List<SentFile> of(dynamic files) => [
    for (final f in asList(files))
      if ('${asMap(f)['path'] ?? ''}'.isNotEmpty) SentFile(asMap(f)),
  ];
}

/// Brings sent files to the phone, each once, with how far it has come (0..1).
class SentStore {
  static final Map<String, ValueNotifier<double?>> _going = {};
  static final Map<String, Future<File>> _jobs = {};
  @visibleForTesting
  static Pc? from;

  static ValueNotifier<double?> progress(SentFile f) => _going.putIfAbsent(f.path, () => ValueNotifier(null));

  static Future<File> _place(SentFile f) async {
    final key = sha1.convert('${Rafiq.i.host?.id ?? ''}|${f.path}|${f.size}'.codeUnits).toString().substring(0, 16);
    final dir = Directory('${(await getTemporaryDirectory()).path}/sent/$key');
    await dir.create(recursive: true);
    var name = f.name.replaceAll(RegExp(r'[<>:"/\\|?*\x00-\x1f]'), '_');
    if (name.length > 80) name = name.substring(name.length - 80);
    return File('${dir.path}/$name');
  }

  static Future<File> get(SentFile f) => _jobs[f.path] ??= _fetch(f).whenComplete(() {
    _jobs.remove(f.path); // braces: given back, whenComplete would wait for this very job and never end
  });

  static Future<File> _fetch(SentFile f) async {
    final to = await _place(f);
    if (await to.exists() && (f.size == 0 || await to.length() == f.size)) return to;
    final pc = from ?? Rafiq.i.pc;
    if (pc == null) throw ApiError(t('Not connected'), 0);
    final p = progress(f)..value = 0;
    final part = File('${to.path}.part');
    final out = await part.open(mode: FileMode.write);
    try {
      var at = 0;
      while (true) {
        final got = await pc.bytes('/api/agent/file/whole?path=${Uri.encodeQueryComponent(f.path)}&at=$at', timeout: const Duration(seconds: 90));
        await out.writeFrom(got);
        at += got.length;
        if (f.size > 0) p.value = math.min(1, at / f.size);
        if (got.isEmpty || (f.size > 0 && at >= f.size)) break;
      }
      if (f.size > 0 && at != f.size) throw ApiError(t('It did not arrive whole. Try again.'), 0);
      await out.close();
      return await part.rename(to.path);
    } catch (_) {
      await out.close().catchError((_) {});
      rethrow;
    } finally {
      p.value = null;
    }
  }
}

/// The one sound that plays: which file, where in it, how long it is.
class SoundBox extends ChangeNotifier {
  SoundBox._();
  static final SoundBox i = SoundBox._();
  static const _c = MethodChannel('afh/player');

  String path = '';
  bool playing = false;
  int at = 0, length = 0; // milliseconds
  Timer? _tick;

  Future<void> toggle(SentFile f) async {
    if (path == f.path && length > 0) {
      if (playing) {
        await _c.invokeMethod<void>('pause');
      } else {
        await _c.invokeMethod<void>('resume');
      }
      return _look();
    }
    final file = await SentStore.get(f);
    final ms = await _c.invokeMethod<int>('play', {'path': file.path}) ?? 0;
    path = f.path;
    length = ms;
    at = 0;
    playing = true;
    notifyListeners();
    _tick?.cancel();
    _tick = Timer.periodic(const Duration(milliseconds: 250), (_) => _look());
  }

  Future<void> seek(double part) async {
    at = (length * part).round();
    notifyListeners();
    await _c.invokeMethod<void>('seek', {'ms': at});
  }

  Future<void> _look() async {
    final m = await _c.invokeMapMethod<String, dynamic>('state').catchError((_) => null);
    if (m == null) return;
    at = (m['at'] as num?)?.toInt() ?? at;
    playing = m['playing'] == true;
    if (!playing) {
      _tick?.cancel();
      _tick = null;
    } else {
      _tick ??= Timer.periodic(const Duration(milliseconds: 250), (_) => _look());
    }
    notifyListeners();
  }

  static Future<void> video(File f) => _c.invokeMethod<void>('video', {'path': f.path});

  /// The phone's own look at a file (a PDF, a document). False where the phone has none, and it goes to the share sheet.
  static Future<bool> open(File f, String mime) async => await _c.invokeMethod<bool>('open', {'path': f.path, 'mime': mime}).catchError((_) => false) ?? false;
}

String _clock(int ms) => '${ms ~/ 60000}:${'${ms ~/ 1000 % 60}'.padLeft(2, '0')}';

Future<void> _try(BuildContext context, Future<void> Function() go) async {
  try {
    await go();
  } on ApiError catch (e) {
    if (context.mounted) toast(context, e.message);
  } on PlatformException {
    if (context.mounted) toast(context, t('This phone can\'t play it. Save it or share it.'));
  } catch (_) {
    if (context.mounted) toast(context, t('It did not arrive whole. Try again.'));
  }
}

Future<void> saveSent(BuildContext context, SentFile f) => _try(context, () async {
  final file = await SentStore.get(f);
  final where = await FilePicker.saveFile(fileName: f.name, bytes: await file.readAsBytes(), mimeType: f.mime.isEmpty ? 'application/octet-stream' : f.mime);
  if (where != null && context.mounted) toast(context, t('Saved'));
});

Future<void> shareSent(BuildContext context, SentFile f) => _try(context, () async {
  final box = context.findRenderObject() as RenderBox?; // an iPad needs to know where the sheet comes from
  final from = box != null && box.hasSize ? box.localToGlobal(Offset.zero) & box.size : null;
  final file = await SentStore.get(f);
  await SharePlus.instance.share(ShareParams(files: [XFile(file.path, mimeType: f.mime.isEmpty ? null : f.mime)], sharePositionOrigin: from));
});

Future<void> openSent(BuildContext context, SentFile f) => _try(context, () async {
  final file = await SentStore.get(f);
  if (f.video) return SoundBox.video(file);
  if (!await SoundBox.open(file, f.mime) && context.mounted) await shareSent(context, f);
});

void sentActions(BuildContext context, SentFile f) => actions(context, [
  if (!f.sound && !f.picture) Act(f.video ? t('Play') : t('Open'), f.video ? LucideIcons.play : LucideIcons.eye, () => openSent(context, f)),
  Act(t('Save to this phone'), LucideIcons.download, () => saveSent(context, f)),
  Act(t('Share'), LucideIcons.share2, () => shareSent(context, f)),
], title: f.name);

/// The files of one of his messages, one under another.
class SentCards extends StatelessWidget {
  const SentCards(this.files, {super.key});
  final List<SentFile> files;

  @override
  Widget build(BuildContext context) {
    final p = context.p, pc = Rafiq.i.pc;
    final pics = pc == null ? const <SentFile>[] : [for (final f in files) if (f.picture) f];
    ImageProvider pic(SentFile f, bool full) => NetworkImage(pc!.agentFileUrl(f.path, full: full), headers: pc.headers);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final f in files) ...[
          const SizedBox(height: 6),
          if (pics.contains(f))
            Press(
              onTap: () => viewImages(context, [for (final x in pics) pic(x, true)], pics.indexOf(f)),
              onLong: () => sentActions(context, f),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(20),
                child: Image(
                  image: ResizeImage.resizeIfNeeded(900, null, pic(f, false)),
                  width: 240,
                  fit: BoxFit.cover,
                  frameBuilder: (_, child, frame, sync) => sync || frame != null ? child : const Bone(w: 240, h: 170, r: 20),
                  errorBuilder: (_, _, _) => Container(width: 140, height: 96, color: p.fill, child: Icon(LucideIcons.imageOff, color: p.text3)),
                ),
              ),
            )
          else
            _Card(f),
          if (f.caption.isNotEmpty)
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(6, 6, 6, 2),
              child: Text(f.caption, textDirection: writeDir(f.caption), style: T.body.copyWith(color: p.text, fontSize: 14.5)),
            ),
        ],
      ],
    );
  }
}

class _Card extends StatefulWidget {
  const _Card(this.f);
  final SentFile f;
  @override
  State<_Card> createState() => _CardState();
}

class _CardState extends State<_Card> {
  double? _held; // the finger is on the bar: where

  @override
  Widget build(BuildContext context) {
    final p = context.p, f = widget.f, box = SoundBox.i;
    final tail = [Media.ext(f.name).toUpperCase(), if (f.size > 0) bytesText(f.size)].join(' · ');
    return ListenableBuilder(
      listenable: Listenable.merge([SentStore.progress(f), if (f.sound) box]),
      builder: (context, _) {
        final coming = SentStore.progress(f).value;
        final mine = f.sound && box.path == f.path && box.length > 0;
        final part = _held ?? (mine ? (box.at / box.length).clamp(0.0, 1.0) : 0.0);
        final line = coming != null
            ? t('Coming… {}%', '${(coming * 100).round()}')
            : mine
            ? '${_clock((part * box.length).round())} / ${_clock(box.length)}'
            : tail;
        final round = f.sound || f.video;
        return Press(
          onTap: () => f.sound ? _try(context, () => box.toggle(f)) : openSent(context, f),
          onLong: () => sentActions(context, f),
          scale: .985,
          label: f.name,
          child: Container(
            constraints: const BoxConstraints(maxWidth: 340),
            padding: const EdgeInsetsDirectional.fromSTEB(12, 12, 4, 12),
            decoration: BoxDecoration(color: p.dark ? p.raised : p.fill, borderRadius: BorderRadius.circular(22)),
            child: Row(
              children: [
                Container(
                  width: 46,
                  height: 46,
                  decoration: BoxDecoration(color: round ? p.inv : p.bg, borderRadius: BorderRadius.circular(round ? 23 : 15)),
                  alignment: Alignment.center,
                  child: coming != null
                      ? SizedBox(width: 22, height: 22, child: CircularProgressIndicator(value: coming == 0 ? null : coming, strokeWidth: 2.4, color: round ? p.onInv : p.text2))
                      : Icon(round ? (mine && box.playing ? LucideIcons.pause : LucideIcons.play) : fileIcon(f.name), size: 21, color: round ? p.onInv : fileColor(f.name, p) ?? p.text2),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(f.name, maxLines: 1, overflow: TextOverflow.ellipsis, style: T.label.copyWith(color: p.text, fontSize: 14.5, fontWeight: FontWeight.w600)),
                      if (f.sound) _bar(p, mine, part),
                      SizedBox(height: f.sound ? 0 : 3),
                      Text(line, textDirection: TextDirection.ltr, maxLines: 1, style: T.tiny.copyWith(color: p.text3, fontFeatures: const [FontFeature.tabularFigures()])),
                    ],
                  ),
                ),
                Ic(LucideIcons.ellipsis, size: 42, icon_: 19, color: p.text3, tip: t('Save or share'), onTap: () => sentActions(context, f)),
              ],
            ),
          ),
        );
      },
    );
  }

  /// Where it is in the sound. Time runs left to right in every language.
  Widget _bar(Pal p, bool mine, double part) => LayoutBuilder(
    builder: (context, box) {
      double at(double x) => (x / box.maxWidth).clamp(0.0, 1.0);
      return GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTapUp: mine ? (d) => SoundBox.i.seek(at(d.localPosition.dx)) : null,
        onHorizontalDragUpdate: mine ? (d) => setState(() => _held = at(d.localPosition.dx)) : null,
        onHorizontalDragEnd: mine
            ? (_) {
                final to = _held;
                setState(() => _held = null);
                if (to != null) SoundBox.i.seek(to);
              }
            : null,
        child: SizedBox(
          height: 22,
          child: Stack(
            alignment: Alignment.centerLeft,
            children: [
              Container(height: 4, decoration: BoxDecoration(color: p.text.withValues(alpha: .16), borderRadius: BorderRadius.circular(2))),
              Container(width: box.maxWidth * part, height: 4, decoration: BoxDecoration(color: p.text, borderRadius: BorderRadius.circular(2))),
              if (mine)
                Positioned(
                  left: (box.maxWidth - 12) * part,
                  child: Container(width: 12, height: 12, decoration: BoxDecoration(color: p.text, shape: BoxShape.circle)),
                ),
            ],
          ),
        ),
      );
    },
  );
}
