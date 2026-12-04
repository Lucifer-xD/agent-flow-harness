// Checks the phone's reading and writing of a shared provider against the desktop's own:
//
//   dart run tool/share_check.dart take <code file> [password]    what the phone takes from a desktop code
//   dart run tool/share_check.dart make <phone.json> [password]   a code for a provider as the phone has it
import 'dart:convert';
import 'dart:io';

import 'package:afh_app/core/sharecode.dart';
import 'package:afh_app/core/sharemap.dart';

void main(List<String> args) {
  final pw = args.length > 2 ? args[2] : '';
  if (args[0] == 'take') {
    final k = takeEntry(decodeShare(File(args[1]).readAsStringSync(), password: pw)['provider'] as Map);
    stdout.write(jsonEncode({
      'id': k.id, 'name': k.name, 'kind': k.kind, 'base': k.base, 'catalog': k.catalog, 'headers': k.headers, 'params': k.params, //
      'models': k.models, 'about': k.about, 'key': k.key, 'auth': k.auth, 'accounts': k.accounts,
    }));
    return;
  }
  final j = jsonDecode(File(args[1]).readAsStringSync()) as Map<String, dynamic>;
  final entry = entryOf(
    id: j['id'] as String,
    name: j['name'] as String,
    kind: j['kind'] as String,
    base: j['base'] as String,
    catalog: j['catalog'] as String?,
    headers: Map<String, String>.from(j['headers'] as Map? ?? const {}),
    params: Map<String, String>.from(j['params'] as Map? ?? const {}),
    models: List<String>.from(j['models'] as List? ?? const []),
    about: Map<String, dynamic>.from(j['about'] as Map? ?? const {}),
    key: j['key'] as String? ?? '',
    auth: j['auth'] == null ? null : Map<String, dynamic>.from(j['auth'] as Map),
    kept: j['kept'] == null ? null : Map<String, dynamic>.from(j['kept'] as Map),
  );
  stdout.write(encodeShare({'format': shareFormat, 'version': shareVersion, 'app': 'phone', 'made': 1, 'secrets': true, 'provider': entry}, password: pw));
}
