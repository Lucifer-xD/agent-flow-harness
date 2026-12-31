"""Writes Rafiq's drawn name and his small sign (web/js/rafiqmark.js for the Windows app, app/lib/ui/rafiq_mark.dart
for the phone) from one outline file, scripts/rafiq-wordmark.json, so the two can never drift apart. The outlines are
the word in IBM Plex Sans Arabic Bold, taken from the font once: its body, and its five dots apart so three of them can
be coloured. Run it after changing either template below:  python scripts/rafiq-mark.py"""

import io
import json
from pathlib import Path

repo = str(Path(__file__).resolve().parent.parent)
d = json.loads((Path(__file__).resolve().parent / "rafiq-wordmark.json").read_text(encoding="utf-8"))
x0, y0, x1, y1 = d["box"]; pad = 40
vb = (x0 - pad, -(y1 + pad), (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad)
top = sorted([p for p in d["dots"] if p["cy"] > 0], key=lambda p: -p["cx"])
low = [p for p in d["dots"] if p["cy"] <= 0]
assert len(top) == 3 and len(low) == 2
S = ["#ffb11f", "#ff7747", "#ff3d8a"]
ink = d["body"] + "".join(p["d"] for p in low)
GLYPH_SHELL = "M8.5 9.5h7A5.5 5.5 0 0 1 21 15v2.5a5.5 5.5 0 0 1-5.5 5.5h-7A5.5 5.5 0 0 1 3 17.5V15a5.5 5.5 0 0 1 5.5-5.5Z"
EYES = "M10.5 16.2a1.9 1.9 0 1 1-3.8 0a1.9 1.9 0 0 1 3.8 0ZM17.3 16.2a1.9 1.9 0 1 1-3.8 0a1.9 1.9 0 0 1 3.8 0Z"
GDOTS = [(5.6, 5.4, S[2]), (12, 3.3, S[1]), (18.4, 5.4, S[0])]
VB = "%d %d %d %d" % vb

js = f'''// Rafiq's written name and his small sign (1.86). The word is the app's own Arabic face, IBM Plex Sans Arabic Bold,
// as outlines, with nothing redrawn: only its dots carry colour. Its three upper dots are the three points of his crest,
// in the colours of AFH's mark and in its order; the two under the last letter are his eyes, and stay the colour of
// the text. The outlines are written by scripts/rafiq-mark.py from the font, so the phone app draws the very same word.
// Never set alone where the public reads it: it stands with AFH's mark ("Rafiq from AFH").
export const STRANDS = {json.dumps(S)};
export const WORD_BOX = [{vb[2]}, {vb[3]}];   // its picture's width and height: keep that shape when sizing it
const INK = "{ink}";
const DOTS = {json.dumps([p["d"] for p in top])};
/** The drawn word. It takes the colour of the text around it; its three upper dots keep their own. */
export const wordSvg = () => `<svg class="rq-word" viewBox="{VB}" role="img" aria-label="Rafiq"><g transform="scale(1,-1)"><path fill="currentColor" d="${{INK}}"/>${{DOTS.map((p, i) => `<path fill="${{STRANDS[i]}}" d="${{p}}"/>`).join("")}}</g></svg>`;
/** His smallest sign, for 16 to 24 pixels: the three points over his head. `mono` draws it in one colour, for places that allow one. */
export const glyphSvg = (mono = false) => `<svg class="rq-glyph" viewBox="0 0 24 24" aria-hidden="true">${{{json.dumps(GDOTS)}.map(([x, y, c]) => `<circle cx="${{x}}" cy="${{y}}" r="2.1" fill="${{mono ? "currentColor" : c}}"/>`).join("")}}<path fill="currentColor" fill-rule="evenodd" d="{GLYPH_SHELL}{EYES}"/></svg>`;
'''
io.open(repo + "/web/js/rafiqmark.js", "w", encoding="utf-8", newline="\n").write(js)

dart = f'''// Rafiq's written name and his small sign (3.9.0), the same outlines the Windows app draws (web/js/rafiqmark.js):
// the app's Arabic face as it is, with only its dots in colour. The three upper dots are the points of his crest, in the
// colours of AFH's mark; the two under the last letter are his eyes and stay the colour of the text.
// Written by scripts/rafiq-mark.py from the font's outlines: change it there, never by hand.
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'mark.dart';

const rafiqStrands = [Color(0xFFFFB11F), Color(0xFFFF7747), Color(0xFFFF3D8A)];
const _ink = '{ink}';
const _dots = {json.dumps([p["d"] for p in top]).replace('"', "'")};
const _strandHex = {json.dumps(S).replace('"', "'")};
String _hex(Color c) => '#${{(c.toARGB32() & 0xFFFFFF).toRadixString(16).padLeft(6, '0')}}';

/// The drawn word, [height] tall, in [color] (the text colour around it when left out).
class RafiqWord extends StatelessWidget {{
  const RafiqWord({{super.key, this.height = 28, this.color}});
  final double height;
  final Color? color;
  static const aspect = {vb[2]} / {vb[3]};

  @override
  Widget build(BuildContext context) {{
    final c = _hex(color ?? DefaultTextStyle.of(context).style.color ?? const Color(0xFF19181B));
    final dots = [for (var i = 0; i < 3; i++) '<path fill="${{_strandHex[i]}}" d="${{_dots[i]}}"/>'].join();
    return SvgPicture.string('<svg viewBox="{VB}" xmlns="http://www.w3.org/2000/svg"><g transform="scale(1,-1)"><path fill="$c" d="$_ink"/>$dots</g></svg>',
        height: height, width: height * aspect, semanticsLabel: 'Rafiq');
  }}
}}

/// His smallest sign: the three points over his head. With [mono] it is one colour.
class RafiqGlyph extends StatelessWidget {{
  const RafiqGlyph({{super.key, this.size = 20, this.color, this.mono = false}});
  final double size;
  final Color? color;
  final bool mono;

  @override
  Widget build(BuildContext context) {{
    final c = _hex(color ?? DefaultTextStyle.of(context).style.color ?? const Color(0xFF19181B));
    const at = {json.dumps([[x, y] for x, y, _ in GDOTS])};
    const own = {json.dumps([c for _, _, c in GDOTS]).replace('"', "'")};
    final dots = [for (var i = 0; i < 3; i++) '<circle cx="${{at[i][0]}}" cy="${{at[i][1]}}" r="2.1" fill="${{mono ? c : own[i]}}"/>'].join();
    return SvgPicture.string('<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">$dots<path fill="$c" fill-rule="evenodd" d="{GLYPH_SHELL}{EYES}"/></svg>', width: size, height: size);
  }}
}}

/// His name as it is signed: the drawn word, a hairline, and AFH's mark. His name never stands alone where others see
/// it: it is always Rafiq, from AFH.
class RafiqSign extends StatelessWidget {{
  const RafiqSign({{super.key, this.height = 30, this.color}});
  final double height;
  final Color? color;

  @override
  Widget build(BuildContext context) {{
    final c = color ?? DefaultTextStyle.of(context).style.color ?? const Color(0xFF19181B);
    return Semantics(
      label: 'Rafiq, from AFH',
      image: true,
      excludeSemantics: true,
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            RafiqWord(height: height, color: c),
            Container(width: 1, height: height * .52, margin: EdgeInsets.symmetric(horizontal: height * .36), color: c.withValues(alpha: .22)),
            AfhLogo(width: height, intro: false),
          ],
        ),
      ),
    );
  }}
}}
'''
io.open(repo + "/app/lib/ui/rafiq_mark.dart", "w", encoding="utf-8", newline="\n").write(dart)
print("viewBox", VB, "aspect", round(vb[2] / vb[3], 3), "ink", len(ink))
