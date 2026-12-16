"""Write the blocks pcb/assembly.py adds (chip, carrier, cooler, fibre connector, port envelopes) as meshes for images/render_stack.py.

Run with FreeCAD's command-line Python:  "<FreeCAD>/bin/freecadcmd" images/export_parts.py
  -> images/_build/parts/<name>.stl, in the assembly's mm coordinates.
"""
import os

import FreeCAD
import Mesh

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "_build", "parts")
os.makedirs(OUT, exist_ok=True)
doc = FreeCAD.openDocument(os.path.join(HERE, "..", "pcb", "assembly.FCStd"))
names = ("carrier_AlN", "cooler", "chip_InP", "receive_amplifier_die", "lens_ferrule", "base_plate", "pedestal",
         "spacer", "board_spacer", "controller_post", "fibre_lens_plate", "ribbon_ferrule", "ribbon", "plug_boot", "connector_plug",
         "bulkhead_adaptor", "connector_bracket", "linecard_post", "module_cage", "pluggable_module", "ethernet_")
for f in os.listdir(OUT):                                # a part renamed or dropped must not stay in the picture
    os.remove(os.path.join(OUT, f))
parts = [o for o in doc.Objects if o.TypeId == "Part::Feature" and o.Name.rstrip("0123456789").startswith(names) and not o.InList]
for o in parts:
    Mesh.export([o], os.path.join(OUT, o.Name + ".stl"))
assert len(parts) == 37, [o.Name for o in parts]             # the USB-C shells are drawn rounded by render_stack.py
print("OK: %d parts" % len(parts))
