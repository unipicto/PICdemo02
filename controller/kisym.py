"""Minimal reader for KiCad symbol libraries: s-expressions, one symbol's text (flattened if derived), its pins."""
import os
import re

SYMBOLS = os.environ.get("KICAD10_SYMBOL_DIR", r"C:\Program Files\KiCad\10.0\share\kicad\symbols")
LOCAL = []                                       # folders searched first: a project's own symbol file
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()]+')
_text = {}


def parse(text):
    """S-expression text -> nested lists; strings keep their quotes."""
    stack = [[]]
    for tok in TOKEN.findall(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(tok)
    return stack[0]


def spans(text, start=0, level=2):
    """(start, end) of each list at the given depth, scanning from an opening bracket at `start` to its close."""
    out, depth, quote, i, begin = [], 0, False, start, None
    while i < len(text):
        ch = text[i]
        if quote:
            i += ch == "\\"
            quote = ch != '"'
        elif ch == '"':
            quote = True
        elif ch == "(":
            depth += 1
            if depth == level:
                begin = i
        elif ch == ")":
            if depth == level:
                out.append((begin, i + 1))
            depth -= 1
            if depth == 0:
                break
        i += 1
    return out


def block(lib, name):
    """The text of one top-level symbol of a library."""
    if lib not in _text:
        _text[lib] = open(next(p for p in (os.path.join(d, lib + ".kicad_sym") for d in LOCAL + [SYMBOLS]) if os.path.exists(p)), encoding="utf-8").read()
    text = _text[lib]
    a, b = spans(text, text.index('\n\t(symbol "%s"\n' % name) + 2, level=1)[0]
    return text[a:b]


def symbol(lib, name):
    """(text of the symbol named lib:name, pins). pins: (unit, number, name, type, x, y, angle), y up as in the library."""
    raw = block(lib, name)
    kids = [raw[a:b] for a, b in spans(raw)]
    base = [k for k in kids if k.startswith("(extends")]
    if base:                                     # derived: the parent's drawing and options under this symbol's properties
        parent = parse(base[0])[0][1].strip('"')
        old = (lambda p: [p[a:b] for a, b in spans(p)])(block(lib, parent))
        title = lambda k: k.split('"')[1]
        own = {title(k): k for k in kids if k.startswith("(property")}
        kids = [own.pop(title(k), k) if k.startswith("(property") else k.replace('(symbol "%s_' % parent, '(symbol "%s_' % name) for k in old]
        first = max(i for i, k in enumerate(kids) if k.startswith("(property")) + 1
        kids[first:first] = own.values()         # properties only the derived symbol has
    raw = '(symbol "%s:%s"\n\t\t%s\n\t)' % (lib, name, "\n\t\t".join(kids))
    pins = []
    for sub in (s for s in parse(raw)[0] if isinstance(s, list) and s[0] == "symbol"):
        unit, style = (int(v) for v in sub[1].strip('"').rsplit("_", 2)[1:])
        if style > 1:
            continue                             # the alternate drawing of the same unit
        for pin in (p for p in sub if isinstance(p, list) and p[0] == "pin"):
            at = next(p for p in pin if isinstance(p, list) and p[0] == "at")
            get = lambda key: next(p for p in pin if isinstance(p, list) and p[0] == key)[1].strip('"')
            pins.append((unit, get("number"), get("name"), pin[1], float(at[1]), float(at[2]), int(float(at[3])) if len(at) > 3 else 0))
    return raw, pins


if __name__ == "__main__":
    import sys
    for arg in sys.argv[1:]:
        raw, pins = symbol(*arg.split(":"))
        print("==", arg, "units:", sorted({p[0] for p in pins}))
        print("  ", " ".join("%s=%s/%s@%d" % (n, nm, t, u) for u, n, nm, t, *_ in sorted(pins, key=lambda p: (p[0], len(p[1]), p[1]))))


def resolve(p):
    """Every pin of a circuit.py part: (unit, number, type, x, y, angle, net or None for not connected)."""
    lib, name = p["sym"].split(":")
    raw, pins = symbol(lib, name)
    used, out = set(), []
    for unit, number, pin_name, kind, x, y, angle in pins:
        key = number if number in p["pins"] or number in p["nc"] else pin_name
        assert key in p["pins"] or key in p["nc"], "%s (%s): pin %s %s has no net" % (p["ref"], p["sym"], number, pin_name)
        used.add(key)
        out.append((unit, number, kind, x, y, angle, p["pins"].get(key)))
    assert used == set(p["pins"]) | set(p["nc"]), "%s: no such pin: %s" % (p["ref"], (set(p["pins"]) | set(p["nc"])) - used)
    return raw, out


def uid(*key):
    """The same id for the same thing on every run: the schematic and the board refer to each other by these."""
    import uuid
    # the seed keeps the project's first name: changing it would give every part a new ID and break the link to the board
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "photodemo01/controller/" + "/".join(str(k) for k in key)))
