// Two-tone icons: a soft shape with one solid detail, drawn for AFH. Used where an icon is a place to go (Rafiq's
// doors) or the one key of a box, so they read at a glance and look like nobody else's set.
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'look.dart';

/// a = the soft shape, b = the solid detail, s = a stroke. `{c}` is the colour, `{w}` the stroke width.
const _a = 'fill="{c}" fill-opacity=".28"', _b = 'fill="{c}"';
const _s = 'fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"';

const Map<String, String> _duo = {
  'chat':
      '<path $_a d="M4 6.5A3.5 3.5 0 0 1 7.5 3h9A3.5 3.5 0 0 1 20 6.5v7a3.5 3.5 0 0 1-3.5 3.5H11l-4.2 3.4c-.5.4-1.3 0-1.3-.6V17A3.5 3.5 0 0 1 4 13.5z"/><circle $_b cx="8.4" cy="10" r="1.35"/><circle $_b cx="12" cy="10" r="1.35"/><circle $_b cx="15.6" cy="10" r="1.35"/>',
  'web':
      '<path $_a d="M3 7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3z"/><path $_b d="M3 7a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v1.6H3z"/><path $_b d="M10.2 11.4l7 2.6-2.9 1.2-1.2 2.9z"/>',
  'apps':
      '<rect $_a x="3.5" y="3.5" width="7.5" height="7.5" rx="2.4"/><rect $_a x="13" y="13" width="7.5" height="7.5" rx="2.4"/><rect $_a x="3.5" y="13" width="7.5" height="7.5" rx="2.4"/><rect $_b x="13" y="3.5" width="7.5" height="7.5" rx="2.4"/>',
  'clock': '<circle $_a cx="12" cy="12" r="9"/><path $_s d="M12 7.2V12l3.3 2.1"/>',
  'mem':
      '<path $_a d="M6.5 3h11A2.5 2.5 0 0 1 20 5.5v14.3c0 .9-1 1.4-1.7.8L12 16.4l-6.3 4.2c-.7.6-1.7.1-1.7-.8V5.5A2.5 2.5 0 0 1 6.5 3z"/><path $_b d="M12 5.6l1.3 2.9 2.9 1.3-2.9 1.3L12 14l-1.3-2.9-2.9-1.3 2.9-1.3z"/>',
  'set':
      '<rect $_a x="3" y="6" width="18" height="3.4" rx="1.7"/><rect $_a x="3" y="14.6" width="18" height="3.4" rx="1.7"/><circle $_b cx="8.2" cy="7.7" r="3.3"/><circle $_b cx="15.8" cy="16.3" r="3.3"/>',
  'call':
      '<path $_b d="M6.7 3.4l2.5-.4c.6-.1 1.2.3 1.4.9l.9 2.9c.2.6 0 1.2-.5 1.5L9.6 9.5a11 11 0 0 0 4.9 4.9l1.2-1.4c.4-.5 1-.7 1.5-.5l2.9.9c.6.2 1 .8.9 1.4l-.4 2.5c-.1.8-.8 1.3-1.5 1.3C11 18.6 5.4 13 5.4 4.9c0-.7.5-1.4 1.3-1.5z"/>',
  // his cards: one tall and two small, like the cards page itself
  'cards': '<rect $_a x="3" y="3" width="8" height="18" rx="2.6"/><rect $_b x="13" y="3" width="8" height="8" rx="2.6"/><rect $_a x="13" y="13" width="8" height="8" rx="2.6"/>',
  'plus': '<path $_s d="M12 5.5v13M5.5 12h13"/>',
  'back': '<path $_s d="M9.5 6l6 6-6 6"/>',
  'down': '<path $_s d="M6 9.5l6 6 6-6"/>',
  'mic': '<rect $_b x="8.8" y="3" width="6.4" height="11" rx="3.2"/><path $_s d="M5.8 11.2a6.2 6.2 0 0 0 12.4 0M12 17.6v3"/>',
  'send': '<path $_s d="M12 19V5.5M6 11l6-6 6 6"/>',
  'stop': '<rect $_b x="6.5" y="6.5" width="11" height="11" rx="3"/>',
  'server':
      '<rect $_a x="3.5" y="4" width="17" height="7" rx="2.6"/><rect $_a x="3.5" y="13" width="17" height="7" rx="2.6"/><circle $_b cx="7.6" cy="7.5" r="1.4"/><circle $_b cx="7.6" cy="16.5" r="1.4"/>',
  'eye': '<path $_a d="M2.3 12S5.8 5.4 12 5.4 21.7 12 21.7 12 18.2 18.6 12 18.6 2.3 12 2.3 12z"/><circle $_b cx="12" cy="12" r="3.3"/>',
  'cup': '<path $_a d="M4.5 8.5h11.6v5.6a5 5 0 0 1-5 5H9.5a5 5 0 0 1-5-5z"/><path $_s d="M16.2 10.4h1.4a2.4 2.4 0 0 1 0 4.8h-1.4M8.3 3.2v2.3M12 3.2v2.3"/>',
  'check': '<path $_s d="M5 12.5l4.5 4.5L19 7"/>',
  'spark':
      '<path $_a d="M12 2.6l2.3 6 6 2.3-6 2.3-2.3 6-2.3-6-6-2.3 6-2.3z"/><path $_b d="M18.6 14.6l.9 2.3 2.3.9-2.3.9-.9 2.3-.9-2.3-2.3-.9 2.3-.9z"/>',
  // a lock: what is kept for him
  'vault':
      '<path $_s d="M8 10.2V7.6a4 4 0 0 1 8 0v2.6"/><rect $_a x="4.4" y="10" width="15.2" height="11" rx="3.3"/><circle $_b cx="12" cy="14.4" r="1.9"/><rect $_b x="11.05" y="15.2" width="1.9" height="3.5" rx=".95"/>',
  'key':
      '<circle $_a cx="8" cy="15.5" r="5.2"/><circle $_b cx="8" cy="15.5" r="1.9"/><path $_s d="M12 11.6l7.4-7.4M16.2 7.4l2.6 2.6M18.6 5l1.9 1.9"/>',
  'people':
      '<path $_a d="M2.5 19.5c0-3.1 2.9-5.1 6.5-5.1s6.5 2 6.5 5.1c0 .8-.7 1.5-1.5 1.5H4c-.8 0-1.5-.7-1.5-1.5z"/><circle $_b cx="9" cy="8" r="3.6"/><path $_s d="M15.6 4.9a3.3 3.3 0 0 1 0 6.3M18.1 14.9c2 .7 3.4 2.2 3.4 4.3"/>',
  'person':
      '<path $_a d="M4 19.4c0-3.6 3.6-6 8-6s8 2.4 8 6c0 .9-.7 1.6-1.6 1.6H5.6C4.7 21 4 20.3 4 19.4z"/><circle $_b cx="12" cy="7.6" r="4.1"/>',
  'gauge': '<path $_a d="M3 14.5a9 9 0 0 1 18 0v1.4c0 .9-.7 1.6-1.6 1.6H4.6c-.9 0-1.6-.7-1.6-1.6z"/><path $_s d="M12 14.4l3.6-4.6"/><circle $_b cx="12" cy="14.6" r="1.7"/>',
};

class Duo extends StatelessWidget {
  const Duo(this.name, {super.key, this.size = 24, this.color, this.weight = 2.2});
  final String name;
  final double size, weight;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final c = color ?? context.p.text;
    final argb = c.toARGB32();
    final hex = '#${(argb & 0xFFFFFF).toRadixString(16).padLeft(6, '0')}';
    final body = (_duo[name] ?? '').replaceAll('{c}', hex).replaceAll('{w}', '$weight');
    // drawn for right-to-left, where "back" points right: it turns round in a left-to-right language
    final flip = name == 'back' && Directionality.of(context) == TextDirection.ltr;
    final svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">$body</svg>';
    final pic = SvgPicture.string(svg, width: size, height: size);
    final alpha = (argb >> 24 & 0xFF) / 255;
    final out = flip ? Transform.flip(flipX: true, child: pic) : pic;
    return alpha < 1 ? Opacity(opacity: alpha, child: out) : out;
  }
}
