import re, sys, pathlib
root = pathlib.Path(sys.argv[1])
phases = [
 ("4. Shell and Home", ["shell", "home", "compose", "search", "lists"]),
 ("5. Rafiq's place", ["rafiq", "rafiq_office", "rafiq_pages", "rafiq_device", "rafiq_call", "rafiq_more"]),
 ("6. Conversations", ["chat", "talk"]),
 ("7. Computers and work", ["computer", "files", "thread", "turn", "work", "asks", "rows"]),
 ("8. Models and providers", ["pick", "providers", "chatgpt_signin", "assistants"]),
 ("9. You and the first minute", ["you", "account", "welcome"]),
]
ui = ["look", "motion", "kit", "composer", "convo", "md", "media", "diff", "badge", "keys", "mark", "rafiq_face", "rafiq_cast"]
T = re.compile(r"""\bt\(\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""")
CLS = re.compile(r"^class (\w+) extends (StatelessWidget|StatefulWidget|PageRouteBuilder<\w+>|CustomPainter|CustomClipper<\w+>)", re.M)
def head(src):
    out = []
    for l in src.splitlines():
        if l.startswith("//"): out.append(l[2:].strip())
        else: break
    return " ".join(out)
def doc(src, name):
    m = re.search(r"((?:^///.*\n)+)class %s\b" % re.escape(name), src, re.M)
    return " ".join(x[3:].strip() for x in m.group(1).splitlines()) if m else ""
def section(path):
    src = path.read_text(encoding="utf-8")
    words, seen = [], set()
    for m in T.finditer(src):
        w = (m.group(1) or m.group(2) or "").replace("\'", "'")
        if w and w not in seen: seen.add(w); words.append(w)
    lines = [f"### `{path.relative_to(root).as_posix()}` ({src.count(chr(10))} lines)", "", head(src), ""]
    cl = [(m.group(1), m.group(2)) for m in CLS.finditer(src)]
    if cl:
        lines.append("**Pieces**")
        for n, k in cl:
            d = doc(src, n)
            lines.append(f"- [ ] `{n}`" + (f": {d}" if d else ""))
        lines.append("")
    if words:
        lines.append(f"**Every word it shows ({len(words)})**: each is a button, a label, a state or a message the new screen must still have")
        lines += [f"- [ ] {w}" for w in words]
        lines.append("")
    return lines, len(cl), len(words)
out = ["# Phone app 3.0: the inventory",
 "",
 "Made from the code (not from memory) before the redesign: every screen, every piece in it and every word it can show.",
 "Nothing here may be lost. Tick a line when the new design has it; a phase is done when its section is all ticked.",
 "Made by `python app/tool/inventory.py app` (run it again only before any line is ticked: it writes the file afresh).",
 ""]
tot = [0, 0, 0]
for title, names in phases:
    out += [f"## Phase {title}", ""]
    for n in names:
        l, c, w = section(root / "lib/screens" / f"{n}.dart"); out += l; tot[0] += 1; tot[1] += c; tot[2] += w
out += ["## Phases 2, 3 and 6: the building blocks (`lib/ui`)", ""]
for n in ui:
    l, c, w = section(root / "lib/ui" / f"{n}.dart"); out += l; tot[0] += 1; tot[1] += c; tot[2] += w
out += ["## States every screen has (checked per screen in phase 10)", "",
 "- [ ] Empty (nothing yet)", "- [ ] Loading", "- [ ] Error with a way out", "- [ ] Offline / the computer is asleep", "- [ ] First time",
 "- [ ] Arabic (right to left) and English", "- [ ] Dark and light, every accent", "- [ ] Small phone, large text", "- [ ] Reduced motion", ""]
(root / "REDESIGN.md").write_text("\n".join(out), encoding="utf-8", newline="\n")
print("files", tot[0], "pieces", tot[1], "words", tot[2], "lines", len(out))
