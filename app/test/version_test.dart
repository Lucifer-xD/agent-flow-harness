// The version the app shows is the version it is built as. The label is a constant, so nothing else catches a
// release that forgets it: from 3.1.0 to 3.9.0 the menu said 3.0.1.
import 'dart:io';

import 'package:afh_app/screens/you.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('the version the app shows is the one in pubspec.yaml', () {
    final line = File('pubspec.yaml').readAsLinesSync().firstWhere((l) => l.startsWith('version:'));
    expect(appVersion, line.substring('version:'.length).trim().split('+').first);
  });
}
