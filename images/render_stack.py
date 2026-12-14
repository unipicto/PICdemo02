"""Render the stacked boards (chip board, controller, and the blocks pcb/assembly.py adds) with Blender.

    blender -b --factory-startup -P images/render_stack.py -- <out.png> [assembled|exploded|detail] [width] [height] [samples]

Inputs come from images/_build/ (see build.sh images): the two boards as KiCad GLB exports with drill-origin
coordinates, and the added blocks as STL in mm from images/export_parts.py. The controller moves as in
pcb/assembly.py; "exploded" lifts it a further LIFT mm so the chip board shows; "detail" looks at the chip,
cooler and fibre ferrule with the controller hidden.
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "_build")
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = os.path.abspath(args[0]) if args else os.path.join(HERE, "stack.png")
MODE = args[1] if len(args) > 1 else "assembled"
W, H = (int(args[2]), int(args[3])) if len(args) > 3 else (1920, 1200)
SAMPLES = int(args[4]) if len(args) > 4 else 128
CTL = (-100.0, -35.0, 7.09)                          # pcb/assembly.py: CTL_SHIFT and z_ctl
LIFT = 34.0 if MODE == "exploded" else 0.0
MM = 0.001

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def import_glb(name, offset):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(BUILD, name + ".glb"))
    new = set(bpy.data.objects) - before
    root = bpy.data.objects.new(name, None)
    scene.collection.objects.link(root)
    for o in new:
        if o.parent is None:
            o.parent = root
    root.location = Vector(offset) * MM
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


import_glb("picdemo02", (0, 0, 0))

def stadium(name, root, x0, x1, yc, zc, width, height, mat):
    """A USB-C shell: stadium profile in y-z, extruded along x (mm, in the board's drill-origin frame)."""
    r, pts = height / 2, []
    for k in range(13):
        a = math.pi / 2 + math.pi * k / 12
        pts.append((yc - width / 2 + r + r * math.cos(a), zc + r * math.sin(a)))
    for k in range(13):
        a = -math.pi / 2 + math.pi * k / 12
        pts.append((yc + width / 2 - r + r * math.cos(a), zc + r * math.sin(a)))
    bm = bmesh.new()
    face = bm.faces.new([bm.verts.new((x0 * MM, y * MM, z * MM)) for y, z in pts])
    ext = bmesh.ops.extrude_face_region(bm, geom=[face])
    bmesh.ops.translate(bm, vec=((x1 - x0) * MM, 0, 0), verts=[v for v in ext["geom"] if isinstance(v, bmesh.types.BMVert)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    o.parent = root
    o.data.materials.append(mat)


if MODE != "detail":
    ctl = import_glb("controller", (CTL[0], CTL[1], CTL[2] + LIFT))
    # shortcut: KiCad's library has no 3D model for the USB-C footprint J2 / J5 (HRO TYPE-C-31-M-12); a plain
    # 8.94 x 3.26 mm shell stands in at each footprint, the opening at the board edge. Replace if a model turns up.
    steel = material("steel", (0.78, 0.79, 0.81), metallic=0.75, rough=0.34)
    slot = material("slot", (0.01, 0.01, 0.012), rough=0.6)
    for y in (47.95, 71.95):                         # controller/controller.kicad_pcb J2, J5, drill-origin frame
        stadium("usb_c_shell", ctl, -0.6, 6.75, y, 1.6 + 1.63, 8.94, 3.26, steel)
        stadium("usb_c_slot", ctl, -0.65, -0.55, y, 1.6 + 1.63, 8.34, 2.56, slot)

# solder mask reads better a little glossier than KiCad's export material
for m in bpy.data.materials:
    b = m.node_tree.nodes.get("Principled BSDF") if m.use_nodes else None
    if b and b.inputs["Metallic"].default_value < 0.5:
        b.inputs["Roughness"].default_value = min(b.inputs["Roughness"].default_value, 0.45)

PARTS = {   # name prefix: material
    "chip_InP": material("InP", (0.08, 0.09, 0.11), metallic=0.6, rough=0.18),
    "receive_amplifier_die": material("die", (0.20, 0.21, 0.24), metallic=0.5, rough=0.25),
    "carrier_AlN": material("AlN", (0.78, 0.76, 0.72), rough=0.55),
    "cooler": material("cooler", (0.92, 0.92, 0.90), rough=0.6),
    "lens_ferrule": material("glass", (0.85, 0.93, 1.0), rough=0.03, transmission=1.0, ior=1.5),
    "base_plate": material("aluminium", (0.10, 0.11, 0.12), metallic=1.0, rough=0.38),
    "pedestal": material("copper", (0.80, 0.48, 0.32), metallic=1.0, rough=0.3),
    "controller_post": material("posts", (0.75, 0.62, 0.36), metallic=1.0, rough=0.3),
    "board_spacer": material("nylon", (0.88, 0.87, 0.82), rough=0.65),
    "spacer": material("spacers", (0.75, 0.62, 0.36), metallic=1.0, rough=0.3),
}
for f in sorted(os.listdir(os.path.join(BUILD, "parts"))):
    name = f[:-4]
    bpy.ops.wm.stl_import(filepath=os.path.join(BUILD, "parts", f), global_scale=MM)
    o = bpy.context.selected_objects[0]
    o.name = name
    o.data.materials.append(next(m for k, m in PARTS.items() if name.startswith(k)))
    if name.startswith(("board_spacer", "controller_post")) and MODE == "detail" or name.startswith("board_spacer") and LIFT:
        o.hide_render = True                         # they sit between the boards; in the exploded view they float

# floor, a soft studio world and three area lights
bpy.ops.mesh.primitive_plane_add(size=4.0, location=(-0.033, 0.03, -0.0081))
floor = bpy.context.object
floor.data.materials.append(material("floor", (0.055, 0.06, 0.07), rough=0.85))
world = bpy.data.worlds.new("studio")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.012, 0.014, 0.018, 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0


def light(name, energy, size, loc, color=(1, 1, 1)):
    d = bpy.data.lights.new(name, "AREA")
    d.energy, d.size, d.color = energy, size, color
    o = bpy.data.objects.new(name, d)
    scene.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = (Vector((-0.033, 0.03, 0.0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()


light("key", 7, 0.25, (0.20, -0.25, 0.30), (1.0, 0.96, 0.9))
light("fill", 2, 0.5, (-0.35, -0.15, 0.20), (0.85, 0.9, 1.0))
light("rim", 6, 0.2, (-0.10, 0.40, 0.18), (0.9, 0.95, 1.0))

target = Vector((0.0305, 0.030, 0.0018)) if MODE == "detail" else Vector((-0.030, 0.030, 0.012 if LIFT else 0.004))
cam_d = bpy.data.cameras.new("cam")
cam_d.lens = 70
cam_d.clip_start = 0.001                              # the default 0.1 m cuts the close-up
cam_d.dof.use_dof = True
cam_d.dof.aperture_fstop = 32 if MODE == "detail" else 11
cam = bpy.data.objects.new("cam", cam_d)
scene.collection.objects.link(cam)
az, el, dist = (math.radians(-62), math.radians(38), 0.085) if MODE == "detail" else (math.radians(-38), math.radians(30 if LIFT else 34), 0.52)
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
bpy.ops.render.render(write_still=True)
print("OK:", OUT)
