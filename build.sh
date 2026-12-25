#!/usr/bin/env bash
# Rebuild every generated file of the hardware package, in dependency order.
#   ./build.sh chip    chip layout, its checks, the link simulation and the digital twin (needs Nazca in .venv, KLayout, cargo)
#   ./build.sh board   board, carrier, bond list, fabrication files, drawings, 3D (needs KiCad 10, KLayout, FreeCAD)
#   ./build.sh linecard     line card: schematic, parts list, board rule check, fabrication files, drawings (needs KiCad 10); add ROUTE=1 to place and route it again (40 seconds)
#   ./build.sh controller   controller schematic and its check, firmware tests (needs KiCad 10, cargo); add ROUTE=1 to place and route the board (about 12 minutes), or EXPORT=1 to write the fabrication files from the board as it is
#   ./build.sh standin      stand-in front end board: limits, rule check, fabrication files, drawings (needs KiCad 10); add ROUTE=1 to place and route it again (20 seconds)
#   ./build.sh images       stacked-board renders, 3D chip view, block diagram, hero, social preview and the portrait video (needs KiCad, FreeCAD, Blender, ffmpeg; about 12 minutes)
#   ./build.sh fem          heat in chip and carrier, waveguide modes and bends, modulator capacitance (femwell, scikit-fem, gmsh in .venv; about 15 minutes)
#   ./build.sh fields       3D field check of the bond transition (needs openEMS, see pcb/bond_fieldcheck.py; about 10 minutes)
#   ./build.sh         chip and board
# Tool locations: override KICAD, KLAYOUT, FREECAD, BLENDER, PY.
set -euo pipefail
cd "$(dirname "$0")"
KICAD=${KICAD:-"/c/Program Files/KiCad/10.0/bin"}
KLAYOUT=${KLAYOUT:-"$APPDATA/KLayout/klayout_app.exe"}
FREECAD=${FREECAD:-"/c/Program Files/FreeCAD 1.1/bin/freecadcmd.exe"}
PY=${PY:-.venv/Scripts/python.exe}
BLENDER=${BLENDER:-"/c/Program Files/Blender Foundation/Blender 5.3/blender.exe"}
here=$(pwd -W 2>/dev/null || pwd)
cli() { (cd pcb && "$KICAD/kicad-cli" "$@" > /dev/null); }

if [ "${1:-chip}" = chip ]; then
  "$PY" inp_blocks.py | tail -1
  "$KLAYOUT" -b -r klayout_check.py -rd gds="$here/inp_blocks.gds" -rd png="$here/inp_blocks.png" \
      -rd lyp="$("$PY" -c "import nazca, os; print(os.path.dirname(nazca.__file__).replace(os.sep, '/'))")/demofab/demofab_klayout_colors.lyp" | tail -1
  "$PY" connector_sim.py | tail -1
  "$PY" link_sim.py | tail -1
  "$PY" twin.py | tail -1
fi
if [ "${1:-}" = fem ]; then
  "$PY" thermal_sim.py | tail -3
  "$PY" waveguide_sim.py | tail -4
  "$PY" electrode_sim.py | tail -3
fi
if [ "${1:-board}" = board ]; then
  "$KICAD/python" pcb/make_board.py | tail -1
  cli pcb drc --severity-all --exit-code-violations -o drc.rpt picdemo02.kicad_pcb
  "$KICAD/python" controller/fit_check.py | tail -1           # the headers still sit under the controller's sockets
  "$KLAYOUT" -b -r pcb/make_carrier.py | tail -1
  cli pcb export gerbers -o fab/ --use-drill-file-origin -l "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts" picdemo02.kicad_pcb
  cli pcb export drill -o fab/ --format excellon --excellon-separate-th --drill-origin plot --generate-map --map-format pdf picdemo02.kicad_pcb
  cli pcb export pos -o fab/picdemo02-pos.csv --format csv --units mm --use-drill-file-origin picdemo02.kicad_pcb
  "$PY" pcb/make_bom.py
  cli pcb export pdf -o drawings/fabrication.pdf -l "Edge.Cuts,Dwgs.User,F.Fab" --mode-single --black-and-white --include-border-title picdemo02.kicad_pcb
  cli pcb export pdf -o drawings/assembly.pdf -l "Edge.Cuts,F.SilkS,F.Fab,F.Mask" --mode-single --black-and-white --include-border-title --sketch-pads-on-fab-layers picdemo02.kicad_pcb
  cli pcb export step -o picdemo02.step --subst-models --force --drill-origin picdemo02.kicad_pcb
  cli pcb render --side top -w 1800 -h 2400 -o drawings/render_top.png picdemo02.kicad_pcb
  cli pcb render -o drawings/render_iso.png -w 1700 -h 1100 --rotate "-50,0,30" --perspective picdemo02.kicad_pcb
  "$PY" pcb/bond_diagram.py
  out=$("$FREECAD" pcb/assembly.py | tail -2); echo "$out"; echo "$out" | grep -q "OK: assembly.step"   # FreeCAD exits 0 when the script raises
fi
if [ "${1:-}" = controller ]; then
  "$KICAD/python" controller/circuit.py | tail -1
  "$KICAD/python" standin/limits.py | tail -1
  "$KICAD/python" controller/make_schematic.py | tail -1
  (cd controller && "$KICAD/kicad-cli" sch erc --severity-all --exit-code-violations -o erc.rpt controller.kicad_sch > /dev/null)
  (cd controller && "$KICAD/kicad-cli" sch export pdf -o drawings/schematic.pdf controller.kicad_sch > /dev/null)
  (cd controller && "$KICAD/kicad-cli" sch export bom --fields 'Reference,Value,Footprint,Part,${QUANTITY}' --labels 'Refs,Value,Footprint,Part,Qty' --group-by 'Value,Footprint' --ref-range-delimiter "" -o bom.csv controller.kicad_sch > /dev/null)
  (cd firmware && cargo test --quiet)
  "$PY" controller/spice_check.py > /dev/null          # ngspice from KiCad: current source and cooler set-point
  (cd firmware/board && cargo build --release --quiet && "$(rustc --print sysroot)/lib/rustlib/$(rustc -vV | sed -n "s/host: //p")/bin/rust-objcopy" -O ihex target/thumbv7em-none-eabihf/release/picdemo02-board ../picdemo02-controller.hex)
  if [ "${ROUTE:-}" = 1 ]; then      # minutes to an hour, a different board every run; if the rule check below fails, run it again; needs FREEROUTING_JAR and JAVA (25) or the copies in _dl/freerouting
    "$KICAD/python" controller/make_board.py | tail -1
    "$KICAD/python" controller/autoroute.py | tail -8
  fi
  "$KICAD/python" controller/check_supply.py | tail -1        # widths, temperature rise, vias, the current sources' taps, the cooler's sense pins
  "$KICAD/python" controller/fit_check.py | tail -1           # and the fit on the chip board
  if [ "${ROUTE:-}" = 1 ] || [ "${EXPORT:-}" = 1 ]; then       # EXPORT=1: after touchup.py was run by hand on the committed board
    (cd controller && "$KICAD/kicad-cli" pcb drc --severity-all --schematic-parity --exit-code-violations -o drc.rpt controller.kicad_pcb | tail -2)
    (cd controller && "$KICAD/kicad-cli" pcb render --side top -w 2000 -h 1950 -o drawings/render_top.png controller.kicad_pcb > /dev/null)
    (cd controller && "$KICAD/kicad-cli" pcb render --side bottom -w 2000 -h 1950 -o drawings/render_bottom.png controller.kicad_pcb > /dev/null)
    (cd controller && "$KICAD/kicad-cli" pcb export gerbers -o fab/ --use-drill-file-origin -l "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.SilkS,B.SilkS,Edge.Cuts" controller.kicad_pcb > /dev/null)
    (cd controller && "$KICAD/kicad-cli" pcb export drill -o fab/ --format excellon --excellon-separate-th --drill-origin plot --generate-map --map-format pdf controller.kicad_pcb > /dev/null)
    (cd controller && "$KICAD/kicad-cli" pcb export pos -o fab/controller-pos.csv --format csv --units mm --use-drill-file-origin controller.kicad_pcb > /dev/null)
    (cd controller && "$KICAD/kicad-cli" pcb export step -o controller.step --subst-models --force --drill-origin controller.kicad_pcb > /dev/null)
    (cd controller && "$KICAD/kicad-cli" pcb export pdf -o drawings/placement.pdf -l "Edge.Cuts,F.SilkS,F.Fab,B.Fab" --mode-single --black-and-white --include-border-title --scale 1.5 controller.kicad_pcb > /dev/null)
  fi
fi
if [ "${1:-}" = linecard ]; then
  lc() { (cd linecard && "$KICAD/kicad-cli" "$@" > /dev/null); }
  "$KICAD/python" linecard/circuit.py | tail -1
  "$KICAD/python" controller/make_schematic.py linecard | tail -1
  lc sch erc --severity-all --exit-code-violations -o erc.rpt linecard.kicad_sch
  lc sch export pdf -o drawings/schematic.pdf linecard.kicad_sch
  lc sch export bom --fields 'Reference,Value,Footprint,Part,${QUANTITY}' --labels 'Refs,Value,Footprint,Part,Qty' --group-by 'Value,Footprint' --ref-range-delimiter "" -o bom.csv linecard.kicad_sch
  if [ "${ROUTE:-}" = 1 ]; then      # needs FREEROUTING_JAR and JAVA or the copies in _dl/freerouting; a different routing every run
    "$KICAD/python" linecard/make_board.py | tail -1
    "$KICAD/python" linecard/make_board.py route | tail -3
  fi
  lc pcb drc --severity-all --all-track-errors --schematic-parity --exit-code-violations -o drc.rpt linecard.kicad_pcb
  "$KICAD/python" controller/check_supply.py linecard | tail -1   # its supply paths: every net in a supply class, by temperature rise
  lc pcb export gerbers -o fab/ --use-drill-file-origin -l "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.SilkS,B.SilkS,Edge.Cuts" linecard.kicad_pcb
  lc pcb export drill -o fab/ --format excellon --excellon-separate-th --drill-origin plot --generate-map --map-format pdf linecard.kicad_pcb
  lc pcb export pos -o fab/linecard-pos.csv --format csv --units mm --use-drill-file-origin linecard.kicad_pcb
  lc pcb export pdf -o drawings/fabrication.pdf -l "Edge.Cuts,Dwgs.User,F.Fab" --mode-single --black-and-white --include-border-title linecard.kicad_pcb
  lc pcb export pdf -o drawings/assembly.pdf -l "Edge.Cuts,F.SilkS,F.Fab,F.Mask" --mode-single --black-and-white --include-border-title --sketch-pads-on-fab-layers linecard.kicad_pcb
  lc pcb export step -o linecard.step --subst-models --force --drill-origin linecard.kicad_pcb
  lc pcb render --side top -w 2400 -h 1400 -o drawings/render_top.png linecard.kicad_pcb
  lc pcb render --side bottom -w 2400 -h 1400 -o drawings/render_bottom.png linecard.kicad_pcb
  echo "build OK: linecard"; exit 0
fi
if [ "${1:-}" = standin ]; then
  sb() { (cd standin && "$KICAD/kicad-cli" "$@" > /dev/null); }
  "$KICAD/python" standin/limits.py | tail -1
  if [ "${ROUTE:-}" = 1 ]; then      # needs FREEROUTING_JAR and JAVA or the copies in _dl/freerouting; a different routing every run
    "$KICAD/python" standin/make_board.py | tail -1
    "$KICAD/python" standin/make_board.py route | tail -3
  fi
  sb pcb drc --severity-all --all-track-errors --exit-code-violations -o drc.rpt standin.kicad_pcb
  "$KICAD/python" controller/check_supply.py standin | tail -1    # its supply paths: every net in a supply class, by temperature rise
  sb pcb export gerbers -o fab/ --use-drill-file-origin -l "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Mask,B.Mask,F.Paste,F.SilkS,B.SilkS,Edge.Cuts" standin.kicad_pcb
  sb pcb export drill -o fab/ --format excellon --excellon-separate-th --drill-origin plot --generate-map --map-format pdf standin.kicad_pcb
  sb pcb export pos -o fab/standin-pos.csv --format csv --units mm --use-drill-file-origin standin.kicad_pcb
  sb pcb export pdf -o drawings/fabrication.pdf -l "Edge.Cuts,Dwgs.User,F.Fab" --mode-single --black-and-white --include-border-title standin.kicad_pcb
  sb pcb export pdf -o drawings/assembly.pdf -l "Edge.Cuts,F.SilkS,F.Fab,F.Mask" --mode-single --black-and-white --include-border-title --sketch-pads-on-fab-layers standin.kicad_pcb
  sb pcb export step -o standin.step --subst-models --force --drill-origin standin.kicad_pcb
  sb pcb render --side top -w 1700 -h 2400 -o drawings/render_top.png standin.kicad_pcb
  sb pcb render --side bottom -w 1700 -h 2400 -o drawings/render_bottom.png standin.kicad_pcb
  echo "build OK: standin"; exit 0
fi
if [ "${1:-}" = images ]; then
  mkdir -p images/_build
  for b in pcb/picdemo02 controller/controller linecard/linecard; do
    "$KICAD/kicad-cli" pcb export glb -f --drill-origin --subst-models --include-tracks --include-pads --include-zones \
      --include-silkscreen --include-soldermask -o "images/_build/$(basename $b).glb" $b.kicad_pcb > /dev/null
  done
  "$FREECAD" images/export_parts.py | grep "OK:"            # FreeCAD exits 0 when the script raises
  for m in assembled exploded detail ports network; do
    "$BLENDER" -b --factory-startup -P images/render_stack.py -- images/stack_$m.png $m 1920 1200 128 | grep "OK:"
  done
  "$BLENDER" -b --factory-startup -P images/render_stack.py -- images/_build/stack_cooler.png cooler 1920 1200 128 | grep "OK:"
  "$PY" images/stack_post.py images/_build/stack_cooler.png images/_build/stack_cooler_labels.json images/stack_cooler.png
  "$KLAYOUT" -b -r images/export_chip.py -rd gds="$here/inp_blocks.gds" -rd dest="$here/images/_build/chip_layers.json" > /dev/null
  "$BLENDER" -b --factory-startup -P images/render_chip.py -- "$here/images/_build/chip" still 1920 1080 | grep "OK:"
  "$PY" images/chip_post.py images/_build/chip.png images/_build/chip_labels.json images/chip_3d.png
  mkdir -p images/_build/chipframes
  "$BLENDER" -b --factory-startup -P images/render_chip.py -- "$here/images/_build/chipframes/f" frames 1080 720 96 | grep "OK:"
  "$PY" images/make_video.py
  "$PY" images/make_figures.py
fi
if [ "${1:-}" = fields ]; then
  "$PY" pcb/bond_fieldcheck.py | grep ohm
fi
echo "build OK: ${1:-chip and board}"
