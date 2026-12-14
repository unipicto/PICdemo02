"""Draw circuit.py as a KiCad schematic, one page per block, then let KiCad check it.

    <KiCad>/bin/python.exe controller/make_schematic.py             the controller
    <KiCad>/bin/python.exe controller/make_schematic.py linecard    another board with a circuit.py of its own

Netlist style: every pin carries a named label, there are no wires. A net on one page is a
local label, a net on several pages a global one. After writing, KiCad's own netlist export
is compared pin by pin with circuit.py, and KiCad's electrical rule check must be clean.
"""
import os
import subprocess
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PROJECT = sys.argv[1] if len(sys.argv) > 1 else "controller"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), PROJECT))
import circuit
import kisym

HERE = circuit.HERE
KICAD_CLI = os.path.join(os.path.dirname(sys.executable), "kicad-cli.exe")
G = 1.27
TITLE = getattr(circuit, "TITLE", "controller board")
kisym.LOCAL.append(HERE)
FLAT = {"Device:R", "Device:C", "Device:L"}               # drawn turned, in a grid; everything else upright in columns
FONT = "(effects (font (size 1.27 1.27))%s)"
REV = getattr(circuit, "REV", "A")




uid = kisym.uid


def snap(v):
    return round(round(v / G) * G, 4)


resolve = kisym.resolve

pages, order = {}, []
for p in circuit.parts:
    p["raw"], p["resolved"] = resolve(p)
    if p["group"] not in pages:
        order.append(p["group"])
    pages.setdefault(p["group"], []).append(p)

where = {}                                                # net -> pages it appears on
for p in circuit.parts:
    for pin in p["resolved"]:
        if pin[6]:
            where.setdefault(pin[6], set()).add(p["group"])
kinds = {}
for p in circuit.parts:
    for pin in p["resolved"]:
        if pin[6]:
            kinds.setdefault(pin[6], []).append(pin[2])
count = {net: len(k) for net, k in kinds.items()}
assert all(n > 1 for n in count.values()), "nets with a single pin: %s" % [n for n in count if count[n] < 2]
needs_flag = sorted(net for net, k in kinds.items() if "power_in" in k and "power_out" not in k)
flag_raw, _ = kisym.symbol("power", "PWR_FLAG")


def to_sheet(sx, sy, turned, x, y, angle):
    """Library pin (y up) -> sheet position (y down) and the direction its label runs."""
    if turned:
        return sx - y, sy - x, {270: 180, 90: 0, 0: 270, 180: 90}[angle]
    return sx + x, sy - y, {0: 180, 180: 0, 90: 270, 270: 90}[angle]


def label(net, x, y, direction, page):
    just = " (justify right)" if direction in (180, 270) else " (justify left)"
    if len(where[net]) > 1:
        return ('(global_label "%s" (shape passive) (at %.4f %.4f %d) %s (uuid "%s")\n'
                '  (property "Intersheetrefs" "${INTERSHEET_REFS}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes))))'
                % (net, x, y, direction, FONT % just, uid(page, "g", net, x, y)))
    return '(label "%s" (at %.4f %.4f %d) %s (uuid "%s"))' % (net, x, y, direction, FONT % (just + " bottom" if 0 else just), uid(page, "l", net, x, y))


def draw(page, sheet_uuid, number):
    """One page: columns of upright symbols, then a grid of turned two-pin parts."""
    items = []                                            # (part, unit, pins of that unit)
    for p in pages[page]:
        units = sorted({pin[0] for pin in p["resolved"]} - {0}) or [1]
        for unit in units:
            pins = [pin for pin in p["resolved"] if pin[0] == unit or (pin[0] == 0 and unit == units[0])]
            items.append((p, unit, pins))
    tall = [it for it in items if it[0]["sym"] not in FLAT]
    flat = [it for it in items if it[0]["sym"] in FLAT]
    reach = lambda pins: 5 + 1.15 * max([len(pin[6] or "") for pin in pins] + [4])      # room for a label beside a pin
    out, cache = [], {flag_raw.split('"')[1]: flag_raw}
    for paper, (wide, high) in (("A4", (297, 210)), ("A3", (420, 297)), ("A2", (594, 420))):
        placed, x, y, column = [], 15.0, 30.0, 0.0
        bottom = high - 50
        for p, unit, pins in tall:
            xs, ys = [pin[3] for pin in pins], [pin[4] for pin in pins]
            upright = [pin for pin in pins if pin[5] in (90, 270)]             # pins at the top or bottom: their labels run vertically
            w, h = max(xs) - min(xs) + 2 * reach(pins) + 4, max(ys) - min(ys) + (2 * reach(upright) if upright else 0) + 14
            if y + h > bottom and y > 30:
                x, y, column = x + column, 30.0, 0.0
            placed.append((p, unit, pins, snap(x + reach(pins) + 2 - min(xs)), snap(y + h / 2 + (max(ys) + min(ys)) / 2), False))
            y, column = y + h, max(column, w)
        x, y = x + column, 30.0
        cell = 2 * (6 + 1.15 * max([len(pin[6] or "") for _, _, pins in flat for pin in pins] + [4])) + 8
        for p, unit, pins in flat:
            if y + 12 > bottom:
                x, y = x + cell, 30.0
            placed.append((p, unit, pins, snap(x + cell / 2), snap(y + 6), True))
            y += 11.43
        if x + (cell if flat else 0) < wide - 12:
            break
    else:
        raise AssertionError(page + " does not fit on A2")
    seen, flags = set(), [n for n in needs_flag if min(where[n], key=order.index) == page]
    for p, unit, pins, sx, sy, turned in placed:
        cache[p["sym"]] = p["raw"]
        up = 0 if not turned else 90
        xs = [pin[3] for pin in pins]
        ys = [pin[4] for pin in pins]
        ry, vy = (sy - 2.6, sy + 2.6) if turned else (sy - max(ys) - 4.5 - (6 if any(pin[5] == 270 for pin in pins) else 0),) * 2
        if not turned:
            vy = ry + 2.2
        rx, side = sx, ""
        if not turned and any(pin[5] == 270 for pin in pins) and max(xs) - min(xs) < 8:      # narrow part with a top pin: name it at its right
            rx, ry, vy, side = sx + max(xs) + 4, sy - 1.2, sy + 1.2, " (justify left)"
        out.append('(symbol (lib_id "%s") (at %.4f %.4f %d) (unit %d) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "%s")\n'
                   '  (property "Reference" "%s" (at %.4f %.4f %d) %s)\n  (property "Value" "%s" (at %.4f %.4f %d) %s)\n'
                   '  (property "Footprint" "%s" (at %.4f %.4f 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                   '  (property "Part" "%s" (at %.4f %.4f 0) (effects (font (size 1.27 1.27)) (hide yes)))\n%s\n'
                   '  (instances (project "%s" (path "/%s/%s" (reference "%s") (unit %d)))))'
                   % (p["sym"], sx, sy, up, unit, uid(p["ref"], unit), p["ref"], rx, ry, up, FONT % side, p["value"], rx, vy, up, FONT % side,
                      p["footprint"], sx, sy, circuit.part_number(p).replace('"', "'"), sx, sy, "\n".join('  (pin "%s" (uuid "%s"))' % (pin[1], uid(p["ref"], unit, pin[1])) for pin in pins),
                      PROJECT, uid("root"), sheet_uuid, p["ref"], unit))
        for _, number_, kind, px, py, angle, net in pins:
            x, y, direction = to_sheet(sx, sy, turned, px, py, angle)
            if net is None:
                if (x, y) not in seen:
                    out.append('(no_connect (at %.4f %.4f) (uuid "%s"))' % (x, y, uid(page, "nc", x, y)))
            elif (x, y, net) not in seen:
                out.append(label(net, x, y, direction, page))
            seen.add((x, y) if net is None else (x, y, net))
    for i, net in enumerate(flags):                       # nets fed through a diode, inductor or connector: tell the rule check they are driven
        fx, fy = snap(20 + 28 * i), snap(high - 38)
        out.append('(symbol (lib_id "power:PWR_FLAG") (at %.4f %.4f 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "%s")\n'
                   '  (property "Reference" "#FLG%02d%02d" (at %.4f %.4f 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
                   '  (property "Value" "PWR_FLAG" (at %.4f %.4f 0) (effects (font (size 1.27 1.27)) (hide yes)))\n  (pin "1" (uuid "%s"))\n'
                   '  (instances (project "%s" (path "/%s/%s" (reference "#FLG%02d%02d") (unit 1)))))'
                   % (fx, fy, uid(page, "flag", net), number, i, fx, fy, fx, fy, uid(page, "flagpin", net), PROJECT, uid("root"), sheet_uuid, number, i))
        out.append(label(net, fx, fy, 270, page))
    out.append('(text "%s" (exclude_from_sim no) (at 15 20 0) (effects (font (size 2.5 2.5) (bold yes)) (justify left bottom)) (uuid "%s"))'
               % (page.replace('"', "'"), uid(page, "title")))
    return paper, cache, out


def sheet_file(paper, title, body, cache, own_uuid, tail=""):
    return ('(kicad_sch (version 20231120) (generator "picdemo01") (generator_version "8.0")\n(uuid "%s")\n(paper "%s")\n'
            '(title_block (title "%s") (rev "%s") (comment 1 "PICdemo01 %s: unbuilt design, generated by controller/make_schematic.py"))\n'
            '(lib_symbols\n%s\n)\n%s\n%s)\n' % (own_uuid, paper, title.replace('"', "'"), REV, TITLE, "\n".join(cache[k] for k in sorted(cache)), "\n".join(body), tail))


os.makedirs(os.path.join(HERE, "sheets"), exist_ok=True)
for old in os.listdir(os.path.join(HERE, "sheets")):
    os.remove(os.path.join(HERE, "sheets", old))
boxes = []
for i, page in enumerate(order):
    sheet_uuid, name = uid("sheet", page), "%02d" % (i + 1)
    paper, cache, body = draw(page, sheet_uuid, i + 2)
    with open(os.path.join(HERE, "sheets", name + ".kicad_sch"), "w", encoding="utf-8", newline="\n") as f:
        f.write(sheet_file(paper, page.split(":")[0].split(" (")[0], body, cache, uid("file", page)))
    x, y = 20 + 135 * (i % 2), 38 + 12 * (i // 2)
    boxes.append('(sheet (at %.2f %.2f) (size 125 5) (stroke (width 0.15) (type solid)) (fill (color 0 0 0 0.0)) (uuid "%s")\n'
                 '  (property "Sheetname" "%s %s" (at %.2f %.2f 0) (effects (font (size 1.27 1.27)) (justify left bottom)))\n'
                 '  (property "Sheetfile" "sheets/%s.kicad_sch" (at %.2f %.2f 0) (effects (font (size 1.27 1.27)) (justify left top) (hide yes)))\n'
                 '  (instances (project "%s" (path "/%s" (page "%d")))))'
                 % (x, y, sheet_uuid, name, page.split(":")[0].split(" (")[0][:60], x, y - 0.6, name, x, y + 6.5, PROJECT, uid("root"), i + 2))
boxes.append('(text "PICdemo01 ' + TITLE + ', rev %s: %d parts on %d pages. Netlist style: nets join by name." (exclude_from_sim no) (at 20 28 0) '
             '(effects (font (size 2.5 2.5) (bold yes)) (justify left bottom)) (uuid "%s"))' % (REV, len(circuit.parts), len(order), uid("root", "title")))
root = os.path.join(HERE, PROJECT + ".kicad_sch")
with open(root, "w", encoding="utf-8", newline="\n") as f:
    f.write(sheet_file("A4", "PICdemo01 " + TITLE, boxes, {}, uid("root"), '(sheet_instances (path "/" (page "1")))\n'))

# --- KiCad's own netlist must say what circuit.py says ---
net_file = os.path.join(HERE, PROJECT + ".net")
subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net_file, root], check=True, capture_output=True)
tree = kisym.parse(open(net_file, encoding="utf-8").read())[0]
drawn = set()
for net in next(t for t in tree if isinstance(t, list) and t[0] == "nets")[1:]:
    nodes = frozenset((n[1][1].strip('"'), n[2][1].strip('"')) for n in net if isinstance(n, list) and n[0] == "node")
    if len(nodes) > 1:
        drawn.add(nodes)
meant = {}
for p in circuit.parts:
    for pin in p["resolved"]:
        if pin[6]:
            meant.setdefault(pin[6], set()).add((p["ref"], pin[1]))
meant = {frozenset(v) for v in meant.values()}
assert drawn == meant, "schematic and circuit.py differ in %d nets, e.g. %s" % (len(drawn ^ meant), sorted(sorted(s)[:4] for s in list(drawn ^ meant)[:4]))
os.remove(net_file)
print("OK: %s - %d parts, %d nets, %d pages; netlist equals circuit.py" % (root, len(circuit.parts), len(meant), len(order) + 1))
