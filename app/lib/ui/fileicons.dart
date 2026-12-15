// The icon of a file's language and of the program a command runs, the same ones the Windows app shows,
// and commands and their output as people read them (web/js/fileicons.js, web/js/tidy.js).
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'fileicon_data.dart';
import 'zero.dart';

String _base(String p) => p.split(RegExp(r'[\\/]')).last.toLowerCase();

/// The icon name for a file path: its exact name first (Dockerfile, package.json), then its extension.
String fileKind(String path) {
  final name = _base(path);
  if (fileNames[name] != null) return fileNames[name]!;
  if (name.startsWith('.env')) return 'settings';
  if (name.startsWith('dockerfile')) return 'docker';
  final dot = name.lastIndexOf('.');
  return (dot > 0 || (dot == 0 && name.length > 1) ? fileExt[name.substring(dot + 1)] : null) ?? 'file';
}

/// The icon of a file ([path]) or of a kind by name ([kind]: "python", "git", "folder").
class FileIc extends StatelessWidget {
  const FileIc(this.path, {super.key, this.size = 16, this.kind});
  final String path;
  final String? kind;
  final double size;
  @override
  Widget build(BuildContext context) {
    final k = kind ?? fileKind(path);
    final svg = fileSvg[k];
    // a file of no known kind: the plain line icon reads better than a grey sheet
    if (svg == null || k == 'file') return Icon(LucideIcons.file, size: size, color: context.p.text3);
    return SvgPicture.string(svg, width: size, height: size);
  }
}

/// The part of a command worth reading in one line: what runs, without the wrapper it runs through
/// (`ssh ... "..."`, `bash -lc "..."`, `powershell -Command "..."`, `cmd /c ...`). `via` names the wrapper.
(String text, String via) shortCommand(String cmd) {
  var s = cmd.trim(), via = '';
  const opts = r'((?:-[A-Za-z]\s*\S+\s+|-[A-Za-z]+\s+)*)';
  RegExpMatch? m;
  if ((m = RegExp('^ssh\\s+$opts(\\S+)\\s+(["\'])([\\s\\S]*)\\3\\s*\$').firstMatch(s)) != null) {
    via = 'ssh';
    s = m![4]!;
  } else if ((m = RegExp('^ssh\\s+$opts(\\S+@\\S+)\\s+(\\S[\\s\\S]*)\$').firstMatch(s)) != null) {
    via = 'ssh';
    s = m![3]!;
  } else if ((m = RegExp('^(?:bash|sh|zsh)\\s+-l?c\\s+(["\'])([\\s\\S]*)\\1\\s*\$').firstMatch(s)) != null) {
    s = m![2]!;
  } else if ((m = RegExp('^(?:powershell|pwsh)(?:\\.exe)?\\s+(?:-NoProfile\\s+)?(?:-Command\\s+)?(["\'])([\\s\\S]*)\\1\\s*\$', caseSensitive: false).firstMatch(s)) != null) {
    via = 'powershell';
    s = m![2]!;
  } else if ((m = RegExp(r'^cmd(?:\.exe)?\s+/c\s+([\s\S]*)$', caseSensitive: false).firstMatch(s)) != null) {
    s = m![1]!.replaceFirstMapped(RegExp(r'^"([\s\S]*)"$'), (x) => x[1]!);
  }
  return (s.replaceAll(RegExp(r'\s+'), ' ').trim(), via);
}

const _programs = <String, String>{
  'python': 'python', 'python3': 'python', 'py': 'python', 'pip': 'python', 'pip3': 'python', 'pytest': 'python', 'uv': 'python', 'uvx': 'python', 'poetry': 'python', 'conda': 'python', 'ruff': 'python', 'mypy': 'python', 'black': 'python',
  'jupyter': 'jupyter', 'node': 'nodejs', 'nodejs': 'nodejs', 'deno': 'nodejs', 'bun': 'nodejs', 'bunx': 'nodejs', 'nvm': 'nodejs', 'tsx': 'typescript', 'tsc': 'typescript', 'ts-node': 'typescript',
  'npm': 'npm', 'npx': 'npm', 'pnpm': 'npm', 'yarn': 'npm', 'git': 'git', 'gh': 'git', 'docker': 'docker', 'docker-compose': 'docker', 'podman': 'docker',
  'go': 'go', 'cargo': 'rust', 'rustc': 'rust', 'rustup': 'rust', 'java': 'java', 'javac': 'java', 'mvn': 'java', 'gradle': 'java', 'gradlew': 'java', 'kotlin': 'kotlin', 'kotlinc': 'kotlin',
  'dotnet': 'csharp', 'csc': 'csharp', 'php': 'php', 'composer': 'php', 'ruby': 'ruby', 'gem': 'ruby', 'bundle': 'ruby', 'rails': 'ruby', 'rake': 'ruby',
  'powershell': 'powershell', 'pwsh': 'powershell', 'bash': 'console', 'sh': 'console', 'zsh': 'console', 'cmd': 'console', 'echo': 'console',
  'gcc': 'c', 'cc': 'c', 'clang': 'c', 'make': 'c', 'cmake': 'c', 'g++': 'cpp', 'clang++': 'cpp', 'swift': 'swift', 'dart': 'dart', 'flutter': 'dart', 'lua': 'lua', 'perl': 'perl',
  'rscript': 'r', 'julia': 'julia', 'elixir': 'elixir', 'mix': 'elixir', 'zig': 'zig', 'scala': 'scala', 'sbt': 'scala', 'ghc': 'haskell', 'cabal': 'haskell', 'stack': 'haskell', 'vim': 'vim', 'nvim': 'vim',
  'sqlite3': 'database', 'psql': 'database', 'mysql': 'database', 'mongosh': 'database', 'redis-cli': 'database', 'prisma': 'prisma',
  'tar': 'zip', 'zip': 'zip', 'unzip': 'zip', '7z': 'zip', 'gzip': 'zip', 'openssl': 'certificate', 'ssh-keygen': 'key', 'gpg': 'key',
  'cat': 'document', 'type': 'document', 'head': 'document', 'tail': 'document', 'less': 'document', 'more': 'document', 'wc': 'document',
  'ls': 'folder', 'dir': 'folder', 'cd': 'folder', 'pwd': 'folder', 'tree': 'folder', 'mkdir': 'folder', 'cp': 'folder', 'mv': 'folder', 'copy': 'folder', 'move': 'folder', 'xcopy': 'folder', 'robocopy': 'folder', 'du': 'folder', 'df': 'folder',
  'curl': 'app:globe', 'wget': 'app:globe', 'invoke-webrequest': 'app:globe', 'ping': 'app:globe', 'ssh': 'app:monitor', 'scp': 'app:monitor', 'rsync': 'app:monitor',
  'grep': 'app:search', 'rg': 'app:search', 'findstr': 'app:search', 'find': 'app:search', 'select-string': 'app:search', 'rm': 'app:trash', 'del': 'app:trash', 'rmdir': 'app:trash',
  'systemctl': 'settings', 'service': 'settings', 'chmod': 'lock', 'chown': 'lock', 'sudo': 'lock', 'kill': 'app:stop', 'pkill': 'app:stop', 'taskkill': 'app:stop',
};
const _skip = {'cd', 'set', 'export', 'source', 'sudo', 'env', 'time', 'nohup', 'call', 'exec', 'command'};
const _weak = {'folder', 'document', 'console', 'lock', 'settings', 'app:search', 'app:trash', 'app:stop'}; // everyday commands: a real program beside them wins

/// Which program a command runs, as the name of an icon: a file-type icon ("python", "npm", "git") or one of
/// the app's own ("app:globe" for curl). null when nothing fits. Wrappers are looked through.
String? commandKind(String cmd) {
  final (text, via) = shortCommand(cmd);
  String? weak;
  for (final part in text.split(RegExp(r'&&|\|\||;|\|'))) {
    final seg = part.trim();
    final quoted = RegExp('^(["\'])(.+?)\\1').firstMatch(seg);
    final words = quoted != null
        ? [quoted[2]!.replaceAll(RegExp(r'\s+'), '_')]
        : seg.split(RegExp(r'\s+')).where((w) => w.isNotEmpty && !RegExp(r'^[A-Za-z_][A-Za-z0-9_]*=').hasMatch(w)).toList();
    while (words.length > 1 && _skip.contains(words[0].toLowerCase())) {
      words.removeAt(0);
    }
    var w = (words.isEmpty ? '' : words[0]).replaceAll(RegExp('^["\'(&\\s]+|["\')]+\$'), '');
    if (w.isEmpty) continue;
    w = w.split(RegExp(r'[\\/]')).last.toLowerCase().replaceFirst(RegExp(r'\.(exe|cmd|bat|ps1|sh)$'), '');
    final k = _programs[w] ??
        (RegExp(r'^python[\d.]*$').hasMatch(w) || RegExp(r'^pip[\d.]*$').hasMatch(w)
            ? 'python'
            : RegExp(r'^node\d*$').hasMatch(w)
            ? 'nodejs'
            : RegExp(r'^(get-childitem|set-location|new-item|copy-item|move-item|test-path)$').hasMatch(w)
            ? 'folder'
            : w == 'get-content'
            ? 'document'
            : w == 'remove-item'
            ? 'app:trash'
            : RegExp(r'^[a-z]+-[a-z]+$').hasMatch(w) && via == 'powershell'
            ? 'powershell'
            : null);
    if (k != null && !_weak.contains(k)) return k;
    weak ??= k;
  }
  return weak ?? (via == 'powershell' ? 'powershell' : via == 'ssh' ? 'app:monitor' : via.isNotEmpty ? 'console' : null);
}

const _appIcons = <String, IconData>{
  'app:globe': LucideIcons.globe,
  'app:monitor': LucideIcons.monitor,
  'app:search': LucideIcons.search,
  'app:trash': LucideIcons.trash2,
  'app:stop': LucideIcons.octagonX,
};

/// The icon of the program a command runs (Python, npm, Git…), or the plain terminal.
class CmdIc extends StatelessWidget {
  const CmdIc(this.command, {super.key, this.size = 16, this.color});
  final String command;
  final double size;
  final Color? color;
  @override
  Widget build(BuildContext context) {
    final k = commandKind(command);
    if (k == null) return Icon(LucideIcons.terminal, size: size, color: color ?? context.p.text3);
    if (k.startsWith('app:')) return Icon(_appIcons[k] ?? LucideIcons.terminal, size: size, color: color ?? context.p.text3);
    return FileIc('', kind: k, size: size);
  }
}

/// A command's output with its progress redraws folded: a line rewritten with carriage returns keeps its last
/// state, and a run of lines that differ only in their numbers or bar (a download counting up) keeps the newest.
String tidyOutput(String text) {
  if (text.isEmpty) return '';
  final lines = <String>[];
  String? prev;
  final progress = RegExp(r'\d\s*%|[▀-▟#=]{3,}|\b\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?\b|\bETA\b|\b\d+(?:\.\d+)?\s*[kKMG]i?B/s');
  for (var raw in text.split('\n')) {
    if (raw.contains('\r')) {
      final parts = raw.split('\r').where((x) => x.trim().isNotEmpty).toList();
      raw = parts.isEmpty ? '' : parts.last;
    }
    final key = progress.hasMatch(raw) ? raw.replaceAll(RegExp(r'[▀-▟#=>\-\s]+'), ' ').replaceAll(RegExp(r'\d+(?:\.\d+)?'), '0').trim() : null;
    if (key != null && key == prev) {
      lines[lines.length - 1] = raw;
    } else {
      lines.add(raw);
    }
    prev = key;
  }
  return lines.join('\n');
}
