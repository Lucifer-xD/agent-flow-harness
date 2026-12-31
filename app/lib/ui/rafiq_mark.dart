// Rafiq's written name and his small sign (3.9.0), the same outlines the Windows app draws (web/js/rafiqmark.js):
// the app's Arabic face as it is, with only its dots in colour. The three upper dots are the points of his crest, in the
// colours of AFH's mark; the two under the last letter are his eyes and stay the colour of the text.
// Written by scripts/rafiq-mark.py from the font's outlines: change it there, never by hand.
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'mark.dart';

const rafiqStrands = [Color(0xFFFFB11F), Color(0xFFFF7747), Color(0xFFFF3D8A)];
const _ink = 'M376 -230Q207 -230 121.0 -158.0Q35 -86 35 45Q35 90 47.5 146.5Q60 203 82 256L178 228Q158 185 146.5 141.0Q135 97 135 65Q135 2 188.0 -33.0Q241 -68 336 -68H416Q500 -68 544.0 -52.5Q588 -37 602 0H476Q395 0 349.5 47.5Q304 95 304 180Q304 232 319.5 276.5Q335 321 362.5 353.5Q390 386 427.5 404.5Q465 423 509 423Q598 423 651.0 351.0Q704 279 711 150H762V30L732 0H704Q695 -63 671.5 -107.0Q648 -151 608.5 -178.0Q569 -205 511.5 -217.5Q454 -230 376 -230ZM404 200Q404 173 426.0 161.5Q448 150 486 150H611Q609 206 576.5 239.5Q544 273 496 273Q457 273 430.5 252.5Q404 232 404 200ZM732 120 762 150H792Q872 150 872 220V363H982V220Q982 150 1052 150H1092V30L1062 0Q982 0 940.5 32.5Q899 65 885 135H879Q865 65 831.0 32.5Q797 0 732 0ZM1062 120 1092 150H1286Q1320 150 1348.5 154.0Q1377 158 1396.5 168.0Q1416 178 1427.0 195.0Q1438 212 1438 238V284H1432Q1403 205 1299 205Q1218 205 1172.5 247.5Q1127 290 1127 365Q1127 417 1142.5 461.5Q1158 506 1185.5 538.5Q1213 571 1250.5 589.5Q1288 608 1332 608Q1430 608 1484.5 526.0Q1539 444 1539 298Q1539 207 1523.0 149.0Q1507 91 1475.5 58.0Q1444 25 1396.5 12.5Q1349 0 1286 0H1062ZM1330 335Q1368 335 1394.0 338.5Q1420 342 1436 350Q1430 399 1397.5 428.5Q1365 458 1319 458Q1280 458 1253.5 437.5Q1227 417 1227 385Q1227 358 1249.0 346.5Q1271 335 1309 335ZM1514 -90H1554Q1645 -90 1687.5 -53.0Q1730 -16 1729 70Q1729 93 1726.0 118.5Q1723 144 1718 173L1697 306L1806 323L1821 230Q1829 182 1833.5 141.5Q1838 101 1838 75Q1838 3 1820.0 -55.0Q1802 -113 1766.0 -154.5Q1730 -196 1677.0 -218.0Q1624 -240 1555 -240H1514ZM996 -215Q970 -215 953.5 -199.0Q937 -183 937 -148Q937 -113 953.5 -97.0Q970 -81 996 -81H1016Q1042 -81 1058.5 -97.0Q1075 -113 1075 -148Q1075 -183 1058.5 -199.0Q1042 -215 1016 -215ZM838 -215Q812 -215 795.5 -199.0Q779 -183 779 -148Q779 -113 795.5 -97.0Q812 -81 838 -81H858Q884 -81 900.5 -97.0Q917 -113 917 -148Q917 -183 900.5 -199.0Q884 -215 858 -215Z';
const _dots = ['M1322 688Q1296 688 1279.5 704.0Q1263 720 1263 755Q1263 790 1279.5 806.0Q1296 822 1322 822H1342Q1368 822 1384.5 806.0Q1401 790 1401 755Q1401 720 1384.5 704.0Q1368 688 1342 688Z', 'M578 503Q552 503 535.5 519.0Q519 535 519 570Q519 605 535.5 621.0Q552 637 578 637H598Q624 637 640.5 621.0Q657 605 657 570Q657 535 640.5 519.0Q624 503 598 503Z', 'M420 503Q394 503 377.5 519.0Q361 535 361 570Q361 605 377.5 621.0Q394 637 420 637H440Q466 637 482.5 621.0Q499 605 499 570Q499 535 482.5 519.0Q466 503 440 503Z'];
const _strandHex = ['#ffb11f', '#ff7747', '#ff3d8a'];
String _hex(Color c) => '#${(c.toARGB32() & 0xFFFFFF).toRadixString(16).padLeft(6, '0')}';

/// The drawn word, [height] tall, in [color] (the text colour around it when left out).
class RafiqWord extends StatelessWidget {
  const RafiqWord({super.key, this.height = 28, this.color});
  final double height;
  final Color? color;
  static const aspect = 1883 / 1142;

  @override
  Widget build(BuildContext context) {
    final c = _hex(color ?? DefaultTextStyle.of(context).style.color ?? const Color(0xFF19181B));
    final dots = [for (var i = 0; i < 3; i++) '<path fill="${_strandHex[i]}" d="${_dots[i]}"/>'].join();
    return SvgPicture.string('<svg viewBox="-5 -862 1883 1142" xmlns="http://www.w3.org/2000/svg"><g transform="scale(1,-1)"><path fill="$c" d="$_ink"/>$dots</g></svg>',
        height: height, width: height * aspect, semanticsLabel: 'Rafiq');
  }
}

/// His smallest sign: the three points over his head. With [mono] it is one colour.
class RafiqGlyph extends StatelessWidget {
  const RafiqGlyph({super.key, this.size = 20, this.color, this.mono = false});
  final double size;
  final Color? color;
  final bool mono;

  @override
  Widget build(BuildContext context) {
    final c = _hex(color ?? DefaultTextStyle.of(context).style.color ?? const Color(0xFF19181B));
    const at = [[5.6, 5.4], [12, 3.3], [18.4, 5.4]];
    const own = ['#ff3d8a', '#ff7747', '#ffb11f'];
    final dots = [for (var i = 0; i < 3; i++) '<circle cx="${at[i][0]}" cy="${at[i][1]}" r="2.1" fill="${mono ? c : own[i]}"/>'].join();
    return SvgPicture.string('<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">$dots<path fill="$c" fill-rule="evenodd" d="M8.5 9.5h7A5.5 5.5 0 0 1 21 15v2.5a5.5 5.5 0 0 1-5.5 5.5h-7A5.5 5.5 0 0 1 3 17.5V15a5.5 5.5 0 0 1 5.5-5.5ZM10.5 16.2a1.9 1.9 0 1 1-3.8 0a1.9 1.9 0 0 1 3.8 0ZM17.3 16.2a1.9 1.9 0 1 1-3.8 0a1.9 1.9 0 0 1 3.8 0Z"/></svg>', width: size, height: size);
  }
}

/// His name as it is signed: the drawn word, a hairline, and AFH's mark. His name never stands alone where others see
/// it: it is always Rafiq, from AFH.
class RafiqSign extends StatelessWidget {
  const RafiqSign({super.key, this.height = 30, this.color});
  final double height;
  final Color? color;

  @override
  Widget build(BuildContext context) {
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
  }
}
