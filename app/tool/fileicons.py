"""Writes app/lib/ui/fileicon_data.dart from web/js/fileicons.js, so the phone shows the same file and program icons
as the Windows app. Run from the repository root: python app/tool/fileicons.py"""
import json, re, sys
src = open('web/js/fileicons.js', encoding='utf-8').read()
def obj(name):
    m = re.search(r'^const ' + name + r' = (\{.*\});?$', src, re.M)
    return json.loads(m.group(1))
SVG, EXT, NAMES, LANG = obj('SVG'), obj('EXT'), obj('NAMES'), obj('LANG')
def q(s):
    if "'" in s: return json.dumps(s).replace('$', r'\$')
    return "r'" + s + "'"
def m(name, d):
    return 'const Map<String, String> ' + name + ' = {\n' + ''.join('  %s: %s,\n' % (q(k), q(v)) for k, v in d.items()) + '};\n'
out = ("// Language and file-type icons, the same ones the Windows app shows next to file names and commands.\n"
       "// Generated from web/js/fileicons.js (Material Icon Theme 5.40.0, MIT, see web/vendor/material-icon-theme-LICENSE.txt).\n"
       "// Do not edit by hand: python app/tool/fileicons.py writes it again.\n\n"
       + m('fileSvg', SVG) + '\n' + m('fileExt', EXT) + '\n' + m('fileNames', NAMES) + '\n' + m('codeLang', LANG)
       + "\n/// The icons' licence, shown on the app's Licences page.\nconst fileIconLicence = " + json.dumps(open('web/vendor/material-icon-theme-LICENSE.txt', encoding='utf-8').read().strip()).replace('$', r'\$') + ';\n')
open('app/lib/ui/fileicon_data.dart', 'w', encoding='utf-8', newline='\n').write(out)
print(len(SVG), len(EXT), len(NAMES), len(out))
