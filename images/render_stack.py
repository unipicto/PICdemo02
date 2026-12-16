"""Render the assembly (chip board, controller, line card, and the blocks pcb/assembly.py adds) with Blender.

    blender -b --factory-startup -P images/render_stack.py -- <out.png> [assembled|exploded|detail|ports|network|cooler] [width] [height] [samples]

Inputs come from images/_build/ (see build.sh images): the three boards as KiCad GLB exports with drill-origin
coordinates, and the added blocks as STL in mm from images/export_parts.py. Controller and line card sit as in
pcb/assembly.py. "exploded" lifts the controller a further LIFT mm so the chip board shows; "detail" looks at the
chip, cooler and the start of the fibre connector with the controller hidden; "ports" looks from the east at the
fibre adaptor and the module cage; "network" looks from the west at the Ethernet jack, the USB sockets and the
supply jack. "cooler" shows what the notch hides: pedestal, cooler, carrier and chip alone on the base plate, each
lifted off the one below (STACK); it also writes <out>_labels.json for images/stack_post.py.
"""
import json
import math
import os
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "_build")
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(args[0]) if args else os.path.join(HERE, "stack.png")
MODE = args[1] if len(args) > 1 else "assembled"
W, H = (int(args[2]), int(args[3])) if len(args) > 3 else (1920, 1200)
SAMPLES = int(args[4]) if len(args) > 4 else 128
CTL = (-100.0, -35.0, 7.09)                          # pcb/assembly.py: CTL_SHIFT and z_ctl
CARD = (159.0, -20.0, 0.0)                           # pcb/assembly.py: LC_AT; the card is turned half round
LIFT = 34.0 if MODE == "exploded" else 0.0
MM = 0.001
CLOSE = MODE in ("detail", "cooler")                 # no controller, no line card
# "cooler": part, lift in mm, label and the side the label stands on (1 east, -1 west); sizes from pcb/assembly.py
STACK = {"pedestal": (0.0, "pedestal with a boss,\non the base plate", 1),
         "cooler_hot_plate": (1.6, "hot plate 8.5 x 4.1 mm\nwith the two terminal pads", 1), "cooler_pads": (1.6, None, 1),
         "cooler_pellets": (2.7, "84 pellets (42 couples)", 1),
         "cooler_cold_plate": (3.8, "cold plate 7.3 x 4.1 mm", 1),
         "carrier_AlN": (5.2, "carrier 8.2 x 4.2 mm,\naluminium nitride", 1),
         "chip_InP": (6.6, "chip 6.65 x 2.6 mm", 1), "receive_amplifier_die": (6.6, "receive\namplifier die", -1)}
CENTRE = Vector((0.048, 0.015, 0.0))                 # middle of the base plate

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def import_glb(name, offset, turn=0.0):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(BUILD, name + ".glb"))
    new = set(bpy.data.objects) - before
    root = bpy.data.objects.new(name, None)
    scene.collection.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
    root.location = Vector(offset) * MM
    root.rotation_euler = (0, 0, math.radians(turn))
    return root


def material(name, color, metallic=0.0, rough=0.5, transmission=0.0, ior=1.45):
    m = bpy.data.materials.new(name)
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = rough
    b.inputs["Transmission Weight"].default_value = transmission
    b.inputs["IOR"].default_value = ior
    return m


def mesh(name, verts, faces, mat, parent=None):
    """An object from points in mm."""
    bm = bmesh.new()
    vs = [bm.verts.new((x * MM, y * MM, z * MM)) for x, y, z in verts]
    for f in faces:
        bm.faces.new([vs[i] for i in f])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    o.parent = parent
    o.data.materials.append(mat)
    return o


def stadium(name, root, x0, x1, yc, zc, width, height, mat):
    """A USB-C shell: stadium profile in y-z, extruded along x (mm, in the board's drill-origin frame)."""
    r, pts = height / 2, []
    for k in range(13):
        a = math.pi / 2 + math.pi * k / 12
        pts.append((yc - width / 2 + r + r * math.cos(a), zc + r * math.sin(a)))
    for k in range(13):
        a = -math.pi / 2 + math.pi * k / 12
        pts.append((yc + width / 2 - r + r * math.cos(a), zc + r * math.sin(a)))
    n = len(pts)
    verts = [(x0, y, z) for y, z in pts] + [(x1, y, z) for y, z in pts]
    faces = [list(range(n)), list(range(n, 2 * n))] + [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)]
    return mesh(name, verts, faces, mat, root)


def opening(name, x, y0, y1, z0, z1, mat):
    """A dark port opening: a thin plate just proud of a face that looks along x (pictorial, not in the 3D model)."""
    d = 0.06
    v = [(x + sx * d, y, z) for sx in (-1, 1) for y, z in ((y0, z0), (y1, z0), (y1, z1), (y0, z1))]
    return mesh(name, v, [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat)


import_glb("picdemo02", (0, 0, 0))
steel = material("steel", (0.78, 0.79, 0.81), metallic=0.75, rough=0.34)
slot = material("slot", (0.01, 0.01, 0.012), rough=0.6)
if not CLOSE:
    ctl = import_glb("controller", (CTL[0], CTL[1], CTL[2] + LIFT))
    # shortcut: KiCad's library has no 3D model for the USB-C footprint J2 / J5 (HRO TYPE-C-31-M-12); a plain
    # 8.94 x 3.26 mm shell stands in at each footprint, the opening at the board edge. Replace if a model turns up.
    for y in (47.95, 71.95):                         # controller/controller.kicad_pcb J2, J5, drill-origin frame
        stadium("usb_c_shell", ctl, -0.6, 6.75, y, 1.6 + 1.63, 8.94, 3.26, steel)
        stadium("usb_c_slot", ctl, -0.65, -0.55, y, 1.6 + 1.63, 8.34, 2.56, slot)
    import_glb("linecard", CARD, 180.0)

# solder mask reads better a little glossier than KiCad's export material
for m in bpy.data.materials:
    b = m.node_tree.nodes.get("Principled BSDF") if m.use_nodes else None
    if b and b.inputs["Metallic"].default_value < 0.5:
        b.inputs["Roughness"].default_value = min(b.inputs["Roughness"].default_value, 0.45)

brass = material("brass", (0.75, 0.62, 0.36), metallic=1.0, rough=0.3)
PARTS = {   # name prefix: material; the longer prefix first where one starts another
    "chip_InP": material("InP", (0.08, 0.09, 0.11), metallic=0.6, rough=0.18),
    "receive_amplifier_die": material("die", (0.20, 0.21, 0.24), metallic=0.5, rough=0.25),
    "carrier_AlN": material("AlN", (0.78, 0.76, 0.72), rough=0.55),
    "cooler_pellets": material("pellets", (0.42, 0.43, 0.46), metallic=1.0, rough=0.42),
    "cooler_pads": material("gold", (0.83, 0.62, 0.25), metallic=0.35, rough=0.45),          # mostly matt: a gold mirror shows the teal lights as green
    "cooler": material("cooler", (0.92, 0.92, 0.90), rough=0.6),               # its two ceramic plates
    "lens_ferrule": material("glass", (0.85, 0.93, 1.0), rough=0.03, transmission=1.0, ior=1.5),
    "fibre_lens_plate": material("glass2", (0.85, 0.93, 1.0), rough=0.03, transmission=1.0, ior=1.5),
    "ribbon_ferrule": material("ferrule", (0.16, 0.16, 0.17), rough=0.4),
    "plug_boot": material("boot", (0.02, 0.02, 0.022), rough=0.7),
    "connector_plug": material("plug", (0.03, 0.26, 0.10), rough=0.4),          # green: the usual colour of angled single-mode
    "bulkhead_adaptor": material("adaptor", (0.02, 0.17, 0.07), rough=0.45),
    "connector_bracket": material("bracket", (0.46, 0.48, 0.50), metallic=1.0, rough=0.45),
    "base_plate": material("aluminium", (0.10, 0.11, 0.12), metallic=1.0, rough=0.55),
    "pedestal": material("copper", (0.80, 0.48, 0.32), metallic=1.0, rough=0.3),
    "controller_post": brass,
    "linecard_post": brass,
    "board_spacer": material("nylon", (0.88, 0.87, 0.82), rough=0.65),
    "spacer": brass,
    "module_cage": material("cage", (0.50, 0.51, 0.53), metallic=1.0, rough=0.34),
    "pluggable_module": material("module", (0.24, 0.25, 0.27), metallic=1.0, rough=0.5),
    "ethernet_module_board": material("module_board", (0.05, 0.22, 0.13), rough=0.45),
    "ethernet_module_header": material("header", (0.02, 0.02, 0.022), rough=0.6),
    "ethernet_jack": material("shield", (0.48, 0.49, 0.51), metallic=1.0, rough=0.38),
}
box = {}
for f in sorted(os.listdir(os.path.join(BUILD, "parts"))):
    name = f[:-4]
    bpy.ops.wm.stl_import(filepath=os.path.join(BUILD, "parts", f), global_scale=MM)
    o = bpy.context.selected_objects[0]
    o.name = name
    co = [o.matrix_basis @ v.co for v in o.data.vertices]      # the import scales the object, not its points
    box[name] = [f(c[k] for c in co) / MM for f in (min, max) for k in range(3)]     # x0, y0, z0, x1, y1, z1 in mm
    if name == "ribbon":
        bpy.data.objects.remove(o)                   # the block is the space the bow takes; the ribbon itself is drawn below
        continue
    o.data.materials.append(next(m for k, m in PARTS.items() if name.startswith(k)))
    on_ctl = name.startswith("ethernet_")            # plugged into the controller: it moves and hides with it
    if on_ctl:
        o.location.z += LIFT * MM
    if CLOSE and (on_ctl or name.startswith(("board_spacer", "controller_post", "linecard_post", "module_cage", "pluggable_module"))) or name.startswith("board_spacer") and LIFT:
        o.hide_render = True                         # they sit between the boards; in the exploded view they float

# The fibre ribbon: one cosine wave between ferrule and boot, as pcb/assembly.py works it out.
x0, y0, z0, x1, y1, z1 = box["ribbon"]
T, N = 0.4, 48
pts = [(x0 + (x1 - x0) * k / N, z0 + (z1 - z0 - T) * (1 - math.cos(2 * math.pi * k / N)) / 2) for k in range(N + 1)]
verts = [(x, y, z + dz) for x, z in pts for y in (y0, y1) for dz in (0.0, T)]
faces = [q for k in range(N) for q in ((4 * k, 4 * k + 2, 4 * k + 6, 4 * k + 4), (4 * k + 1, 4 * k + 3, 4 * k + 7, 4 * k + 5),
                                       (4 * k, 4 * k + 1, 4 * k + 5, 4 * k + 4), (4 * k + 2, 4 * k + 3, 4 * k + 7, 4 * k + 6))]
mesh("ribbon", verts, faces, material("ribbon", (0.86, 0.80, 0.42), rough=0.35))
# Port openings, pictorial: the fibre adaptor, the module's two fibre ports, the Ethernet jack.
b = box["bulkhead_adaptor"]
opening("adaptor_port", b[3], (b[1] + b[4]) / 2 - 5.2, (b[1] + b[4]) / 2 + 5.2, (b[2] + b[5]) / 2 - 2.0, (b[2] + b[5]) / 2 + 2.0, slot)
if not CLOSE:
    b = box["pluggable_module"]
    for side in (-1, 1):
        yc = (b[1] + b[4]) / 2 + side * 3.1
        opening("module_port", b[3], yc - 2.4, yc + 2.4, b[2] + 1.6, b[5] - 1.6, slot)
    b = box["ethernet_jack"]
    opening("jack_port", b[0], (b[1] + b[4]) / 2 - 5.9, (b[1] + b[4]) / 2 + 5.9, b[2] + LIFT + 2.2, b[2] + LIFT + 10.4, slot)

if MODE == "cooler":                                 # the stack alone on the plate, pulled apart
    for o in bpy.data.objects:
        if o.type == "MESH" and o.name not in STACK and o.name != "base_plate":
            o.hide_render = True
    for name, (lift, text, side) in STACK.items():
        bpy.data.objects[name].location.z += lift * MM

# A dark bench: a floor that mirrors a little, a nearly black room, a warm key light and two cool, coloured rims.
bpy.ops.mesh.primitive_plane_add(size=6.0, location=(CENTRE.x, CENTRE.y, -0.0081))
bpy.context.object.data.materials.append(material("floor", (0.012, 0.014, 0.018), rough=0.5))
world = bpy.data.worlds.new("studio")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.006, 0.010, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0

VIEWS = {   # target (m), azimuth and elevation (degrees), distance (m), focal length (mm), f-stop, light scale
    "assembled": ((0.044, 0.008, 0.004), -34, 33, 0.74, 70, 11, 1.0),
    "exploded": ((0.044, 0.008, 0.018), -34, 29, 0.80, 70, 11, 1.0),
    "detail": ((0.0345, 0.030, 0.0018), -60, 36, 0.105, 70, 32, 1.0),
    "ports": ((0.170, -0.012, 0.006), -68, 17, 0.36, 70, 16, 1.0),
    "network": ((-0.096, 0.012, 0.018), 68, 20, 0.40, 70, 16, 1.0),
    "cooler": ((0.0345, 0.030, 0.0030), -42, 30, 0.13, 140, 128, 0.7),
}
target, az, el, dist, lens, fstop, gain = VIEWS[MODE]
target, az, el = Vector(target), math.radians(az), math.radians(el)


def light(name, energy, size, loc, color=(1, 1, 1)):
    d = bpy.data.lights.new(name, "AREA")
    d.energy, d.size, d.color = energy * gain, size, color
    o = bpy.data.objects.new(name, d)
    scene.collection.objects.link(o)
    o.location = CENTRE + Vector(loc)
    o.rotation_euler = (CENTRE - o.location).to_track_quat("-Z", "Y").to_euler()


light("key", 9, 0.35, (0.30, -0.36, 0.42), (1.0, 0.95, 0.88))
light("fill", 2, 0.7, (-0.50, -0.20, 0.28), (0.80, 0.88, 1.0))
light("rim_teal", 4.5, 0.30, (-0.16, 0.56, 0.24), (0.25, 0.95, 0.85))
light("rim_blue", 3.5, 0.30, (0.52, 0.30, 0.16), (0.35, 0.55, 1.0))

cam_d = bpy.data.cameras.new("cam")
cam_d.lens = lens
cam_d.clip_start = 0.001                              # the default 0.1 m cuts the close-up
cam_d.dof.use_dof = True
cam_d.dof.aperture_fstop = fstop
cam = bpy.data.objects.new("cam", cam_d)
scene.collection.objects.link(cam)
cam.location = target + dist * Vector((math.sin(az) * math.cos(el) * -1, -math.cos(az) * math.cos(el), math.sin(el)))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
cam_d.dof.focus_distance = (target - cam.location).length
scene.camera = cam

scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = W, H
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.render.filepath = OUT
if MODE == "cooler":                                 # where each label's leader starts: the middle of the part's end face, in pixels
    bpy.context.view_layer.update()
    labels = []
    for name, (lift, text, side) in STACK.items():
        if text:
            x0, y0, z0, x1, y1, z1 = box[name]
            u, v, _ = world_to_camera_view(scene, cam, Vector(((x1 if side > 0 else x0), (y0 + y1) / 2, (z0 + z1) / 2 + lift)) * MM)
            labels.append({"text": text, "side": side, "x": u * W, "y": (1 - v) * H})
    with open(OUT[:-4] + "_labels.json", "w") as f:
        json.dump({"labels": labels}, f)
bpy.ops.render.render(write_still=True)
print("OK:", OUT)
