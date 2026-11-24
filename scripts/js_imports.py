"""Regenerate the import lines of web/js ES modules from what each module uses and others export.

    python3 scripts/js_imports.py [web/js]

Each module's leading `import { … } from "…";` lines are replaced. A name is imported when it is used
as a bare identifier and exported by exactly one other module. Dev tooling for the no-bundler frontend.
"""
import os
import re
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else "web/js")
EXPORT = re.compile(r"^export\s+(?:async\s+)?(?:function\s+([\w$]+)|(?:const|let)\s+(.*))", re.M)
IDENT = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)")
OBJ_KEY = re.compile(r"([{,]\s*)[A-Za-z_$][\w$]*(?=\s*:(?!:))")


def declarators(s: str) -> list[str]:
    parts, depth, q, start, i = [], 0, None, 0, 0
    while i < len(s):
        ch = s[i]
        if q:
            if ch == "\\":
                i += 2
                continue
            if ch == q:
                q = None
        elif ch in "'\"`":
            q = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(s[start:i])
            start = i + 1
        elif ch == ";" and depth == 0:
            break
        i += 1
    parts.append(s[start:i])
    return [m.group(1) for p in parts if (m := re.match(r"\s*([\w$]+)\s*(=|$)", p))]


def rel(o: Path, frm: Path) -> str:
    r = os.path.relpath(o, frm.parent)
    return r if r.startswith(".") else "./" + r


mods = {p: p.read_text() for p in sorted(root.rglob("*.js"))}
owner: dict[str, Path] = {}
for p, s in mods.items():
    for m in EXPORT.finditer(s):
        for n in ([m.group(1)] if m.group(1) else declarators(m.group(2))):
            if n in owner:
                sys.exit(f"{n} exported by both {owner[n]} and {p}")
            owner[n] = p
for p, s in mods.items():
    lines = s.split("\n")
    head = []
    while lines and (lines[0].startswith("//") or lines[0].startswith("import ") or not lines[0].strip()):
        if not lines[0].startswith("import "):
            head.append(lines[0])
        lines.pop(0)
    body = "\n".join(lines)
    own = {n for n, o in owner.items() if o == p}
    scan = body.replace("...", " ").replace("${", " {")      # spread is not property access; ${ is not $
    scan = OBJ_KEY.sub(r"\1 ", scan)                          # object-literal keys ({ key: … , key: …) are not uses
    used = set(IDENT.findall(scan))
    imps: dict[Path, list[str]] = {}
    for n in sorted(used - own):
        if n in owner:
            imps.setdefault(owner[n], []).append(n)
    imp_lines = [f'import {{ {", ".join(ns)} }} from "{rel(o, p)}";' for o, ns in sorted(imps.items())]
    comments = [h for h in head if h.strip()]
    p.write_text("\n".join(comments + imp_lines) + "\n\n" + body.lstrip("\n"))
print(f"{len(mods)} modules, {len(owner)} exports")
