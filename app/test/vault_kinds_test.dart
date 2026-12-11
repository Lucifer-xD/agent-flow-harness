// The vault's kinds on the phone: what a card number tells, how it is shaped as it is typed, and what the phone
// falls back to with a computer that sends no list of kinds.
import 'dart:convert';
import 'dart:io';

import 'package:afh_app/core/relay.dart';
import 'package:afh_app/core/vault_kinds.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('a card number says who issued it and is shaped in its groups', () {
    expect(cardBrand('4242 4242 4242 4242'), 'Visa');
    expect(cardBrand('5555555555554444'), 'Mastercard');
    expect(cardBrand('378282246310005'), 'American Express');
    expect(cardBrand('5078031234567890'), 'Meeza');
    expect(cardBrand(''), '');
    expect(cardGroups('4242424242424242'), '4242 4242 4242 4242');
    expect(cardGroups('378282246310005'), '3782 822463 10005');
    expect(cardGroups('42424'), '4242 4');
  });

  test('an expiry takes its slash by itself', () {
    expect(expText('0'), '0');
    expect(expText('08'), '08');
    expect(expText('082'), '08/2');
    expect(expText('0827'), '08/27');
    expect(expText('08/'), '08/');
    expect(expText('08/2799'), '08/27');
  });

  test('an older computer sends no kinds: the phone keeps the ones every AFH knows', () {
    final old = vaultKinds(null);
    expect([for (final k in old) k['k']], ['login', 'key', 'password', 'note']);
    expect(kindOf(old, 'card')['k'], 'password'); // a kind it does not know is shown as a plain secret
    expect(holdsPart({'hasUser': true, 'hasValue': true, 'hasOtp': false}, 'user'), isTrue);
    expect(holdsPart({'hasUser': true, 'hasValue': true, 'hasOtp': false}, 'otp'), isFalse);
  });

  test('the kinds the engine sends are read whole', () {
    final kinds = vaultKinds(jsonDecode(File('test/vault_types.json').readAsStringSync()));
    expect([for (final k in kinds) k['k']].take(3), ['login', 'key', 'card']);
    final card = [for (final f in partsOf(kindOf(kinds, 'card'))) f['k']];
    expect(card.take(4), ['value', 'holder', 'exp', 'cvv']);
    final J item = {'kind': 'card', 'brand': 'Visa', 'last4': '4242', 'type': 'Debit', 'has': ['value', 'exp']};
    expect(holdsOf(item, kinds), ['card:Visa:4242', 'Debit']);
    expect(holdsOf({'kind': 'key', 'has': ['value', 'id']}, kinds), ['Key or token', 'Key ID or client ID']);
  });
}
