// Rafiq's cast: the characters it can be picked as, the personality each one has (how it moves when idle, the reactions
// it likes), and what an emoji makes its whole body do. The same lists as the desktop's (web/js/agent.js, web/js/rafiq3d.js).
import '../core/rafiq.dart';

class Persona {
  const Persona(this.idle, this.every, [this.react = const {}]);

  /// Its idle moves, one picked now and then (bounce, wiggle, spin, lookaround, float, squish, stretch, doze, scan, proud, groove, wave).
  final List<String> idle;

  /// About how often, in milliseconds.
  final int every;

  /// The reactions it gives its own way (a cat laughs 😹).
  final Map<String, String> react;
}

const personas = <String, Persona>{
  'cheerful': Persona(['bounce', 'lookaround', 'wave'], 6000),
  'lazy': Persona(['stretch', 'doze', 'doze'], 7000, {'😂': '😹', '❤️': '😻', '😮': '🙀', '😢': '😿', '😉': '😼'}),
  'shy': Persona(['lookaround', 'squish'], 6500, {'❤️': '🥰', '😂': '😅'}),
  'calm': Persona(['lookaround'], 9000, {'🔥': '👌', '😂': '😄'}),
  'mischief': Persona(['wiggle', 'spin', 'lookaround'], 5000, {'❤️': '😏', '👍': '😉'}),
  'kind': Persona(['float', 'wave'], 7000, {'❤️': '🤗', '😢': '🥺', '👍': '🙏'}),
  'robot': Persona(['scan', 'scan', 'lookaround'], 5500, {'❤️': '💯', '😂': '😆', '🔥': '💯'}),
  'jelly': Persona(['squish', 'bounce'], 5000, {'❤️': '🫶'}),
  'floaty': Persona(['float', 'spin', 'float'], 5000, {'😮': '👀', '😂': '😆'}),
  'dreamy': Persona(['float', 'doze'], 8000, {'❤️': '🥰'}),
  'curious': Persona(['lookaround', 'lookaround', 'bounce'], 4500, {'😮': '👀', '👍': '🤔'}),
  'wise': Persona(['lookaround'], 9000, {'🔥': '👌', '😂': '😄', '👍': '💯'}),
  'groove': Persona(['groove', 'groove', 'spin'], 4500, {'👍': '🔥', '❤️': '🫶'}),
  'proud': Persona(['proud', 'lookaround'], 6500, {'👍': '😎', '🔥': '😎'}),
  'hype': Persona(['bounce', 'spin', 'groove'], 4000, {'👍': '🥳', '🔥': '🎉', '❤️': '💖'}),
  'sweet': Persona(['wave', 'squish'], 6500, {'❤️': '🥰', '👍': '🤗'}),
  'sporty': Persona(['bounce', 'bounce', 'wiggle'], 4500, {'👍': '💪', '🔥': '💪'}),
};

Persona personaOf(RafiqLook l) => personas[l.persona] ?? personas['cheerful']!;

/// The reaction it puts on your message, the way its personality says it.
String styled(RafiqLook l, String emoji) => personaOf(l).react[emoji] ?? emoji;

/// What an emoji makes its body do: laugh, love, surprise, sad, wink, hype, agree, bow, think.
const _moods = <String, String>{
  '❤️': 'love',
  '😍': 'love',
  '🥰': 'love',
  '😘': 'love',
  '💖': 'love',
  '😻': 'love',
  '🫶': 'love',
  '🤗': 'love',
  '😮': 'surprise',
  '😲': 'surprise',
  '🤯': 'surprise',
  '😱': 'surprise',
  '🙀': 'surprise',
  '👀': 'surprise',
  '😢': 'sad',
  '🥺': 'sad',
  '😭': 'sad',
  '💔': 'sad',
  '😿': 'sad',
  '😂': 'laugh',
  '🤣': 'laugh',
  '😆': 'laugh',
  '😄': 'laugh',
  '😹': 'laugh',
  '😅': 'laugh',
  '😉': 'wink',
  '😏': 'wink',
  '😎': 'wink',
  '😼': 'wink',
  '🔥': 'hype',
  '🎉': 'hype',
  '🥳': 'hype',
  '💪': 'hype',
  '🙏': 'bow',
  '👍': 'agree',
  '👌': 'agree',
  '💯': 'agree',
  '🤔': 'think',
};
String moodOf(String emoji) => _moods[emoji] ?? (emoji.isEmpty ? '' : 'agree');

/// What you are saying, felt before you send it (the same guesses as the server's peers.GUESSES).
final _guesses = <(RegExp, String)>[
  (RegExp(r'هه|خخخ|😂|🤣|😆|\blo+l\b|\bha(ha)+\b|\blmao\b', caseSensitive: false), '😂'),
  (RegExp(r'بحبك|حبيبي|❤|😍|🥰|\blove you\b|<3', caseSensitive: false), '❤️'),
  (RegExp(r'تعبان|زعلان|حزين|مات|مريض|😢|😭|🥺|\bsad\b|\bsick\b', caseSensitive: false), '😢'),
  (RegExp(r'شكرا|متشكر|تسلم|ميرسي|🙏|\bthanks?\b|\bthank you\b', caseSensitive: false), '🙏'),
  (RegExp(r'خلصت|نجحت|اتقبلت|مبروك|🎉|🔥|\bdone\b|\bpassed\b', caseSensitive: false), '🔥'),
];
String guessFeel(String text) {
  for (final (re, e) in _guesses) {
    if (re.hasMatch(text)) return e;
  }
  return '';
}

class Character {
  const Character(this.id, this.name, this.sub, this.hi, this.look);
  final String id, name, sub, hi;
  final Map<String, String> look;

  /// As Look keys: its name, line and blurb stay out (the name is yours to give).
  Map<String, String> get asLook => {'wear2': '#ff4d5e', ...look, 'preset': id, 'avatar': '', 'character': '', 'accent': ''};
}

Map<String, String> _l(String persona, String kind, String wear, String body, String body2, String shape, String eyes, String mouth, String extra, String face, [String wear2 = '#ff4d5e']) => {
  'persona': persona,
  'kind': kind,
  'wear': wear,
  'body': body,
  'body2': body2,
  'shape': shape,
  'eyes': eyes,
  'mouth': mouth,
  'extra': extra,
  'face': face,
  'wear2': wear2,
};

final characters = <Character>[
  Character('rafiq', 'Rafiq', 'The original. Holds every thread', 'أهلاً يا كبير! أنا رجعت 😄', _l('cheerful', 'box', 'none', '#34312f', '#161514', 'stone', 'round', 'smile', 'strands', 'bare')),
  Character('mishmish', 'Mishmish', 'A lazy cat. Stretches a lot', 'ميااو… صحيتني ليه 😴', _l('lazy', 'ball', 'none', '#ff9f43', '#d9661f', 'round', 'round', 'smile', 'cat', 'plate')),
  Character('arnab', 'Arnab', 'Quick, and a bit shy', 'إ… إزيك؟ 🙈', _l('shy', 'egg', 'none', '#f6d6e4', '#d58db0', 'tall', 'dot', 'smile', 'bunny', 'bare')),
  Character('dobb', 'Dobb', 'Big, calm and warm', 'أهلاً يا صاحبي، على مهلك 🐻', _l('calm', 'box', 'none', '#a86b45', '#6b3f25', 'wide', 'round', 'smile', 'bear', 'plate')),
  Character('afreet', 'Afreet', 'Mischief, in shades', 'مين ندهلي؟ 😏', _l('mischief', 'box', 'shades', '#ff5a5f', '#b0242c', 'square', 'pill', 'smile', 'horns', 'plate')),
  Character('nour', 'Nour', 'Kind, and glows a little', 'نورت يا حبيبي ✨', _l('kind', 'ball', 'none', '#ffd166', '#e09c1a', 'round', 'happy', 'smile', 'halo', 'bare')),
  Character('zizo', 'Zizo', 'A robot. Fast and exact', 'تم التشغيل. جاهز للأوامر 🤖', _l('robot', 'robot', 'none', '#8b7bff', '#4b3bd1', 'tall', 'pill', 'none', 'strands', 'plate')),
  Character('boba', 'Boba', 'Soft as jelly', 'بوبا هنا! 🫧', _l('jelly', 'pear', 'none', '#4cc9f0', '#1f7fb5', 'round', 'dot', 'open', 'strands', 'bare')),
  Character('shabah', 'Shabah', 'A friendly ghost. Floats around', 'بووو! 👻 خضيتك؟', _l('floaty', 'ghost', 'none', '#eceaff', '#a59fd6', 'round', 'round', 'open', 'strands', 'bare')),
  Character('ghayma', 'Ghayma', 'A cloud with its head in the sky', 'صباح الهدوء ☁️', _l('dreamy', 'cloud', 'none', '#f2f6ff', '#9fb4d9', 'wide', 'happy', 'smile', 'strands', 'bare')),
  Character(
    'fetr',
    'Fetr',
    'A mushroom. Curious about everything',
    'إيه ده؟ وده؟ وده كمان؟ 🍄',
    _l('curious', 'mushroom', 'none', '#f5ead6', '#cdb48e', 'tall', 'round', 'smile', 'strands', 'bare', '#e63946'),
  ),
  Character('ostaz', 'Ostaz', 'Glasses, bow tie, answers', 'اتفضل، أنا سامعك 🧐', _l('wise', 'egg', 'glasses', '#3d5a80', '#1d2d44', 'tall', 'round', 'smile', 'strands', 'plate', '#f2c14e')),
  Character('dj', 'DJ Bass', 'Lives with headphones on', 'يلا نشغّلها 🎧', _l('groove', 'ball', 'headphones', '#b388ff', '#6a3fd1', 'round', 'happy', 'smile', 'strands', 'plate', '#ff4fa3')),
  Character('malik', 'Malik', 'A king. Knows it, too', 'الملك وصل 👑', _l('proud', 'box', 'crown', '#2ec4b6', '#13807a', 'pebble', 'pill', 'smile', 'strands', 'plate')),
  Character('farha', 'Farha', 'Every day is a party', 'هييييه! 🥳🎉', _l('hype', 'ball', 'partyhat', '#ff70a6', '#d63a78', 'round', 'happy', 'open', 'strands', 'bare', '#ffd60a')),
  Character('warda', 'Warda', 'Sweet, with a flower', 'صباح الورد 🌸', _l('sweet', 'egg', 'flower', '#b8f2e6', '#5fbfa8', 'round', 'dot', 'smile', 'strands', 'bare', '#ff8fab')),
  Character('captain', 'Captain', 'Sporty. Never sits still', 'يلا بينا يا بطل! 💪', _l('sporty', 'box', 'cap', '#ff9e00', '#c76a00', 'pebble', 'pill', 'smile', 'strands', 'plate', '#1d4ed8')),
  Character('classic', 'Classic', 'His first look: green, with a visor', 'أهلاً! رجعت بشكلي القديم 😄', _l('cheerful', 'box', 'none', '#3fcf8e', '#1f9d6b', 'pebble', 'pill', 'smile', 'strands', 'plate')),
  Character('tito', 'Tito', 'A small robot with a bow tie', 'تيتو في الخدمة 🎀', _l('robot', 'robot', 'bowtie', '#d9dde3', '#8a93a0', 'pebble', 'round', 'smile', 'strands', 'plate', '#e63946')),
];
