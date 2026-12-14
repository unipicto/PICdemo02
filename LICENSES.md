# Which licence covers which files

Copyright (c) 2026 UniPicto. Three licences, one per kind of file, as open-hardware
guidance recommends (code, hardware design, documentation):

| Files | Licence | Text |
|---|---|---|
| Program code: `*.py`, `build.sh`, the firmware (`firmware/`, Rust) | MIT | `LICENSE` |
| Hardware design sources and outputs: chip and carrier layouts (`*.gds`), KiCad projects, schematics and boards (`*.kicad_*`), fabrication files (`*/fab/`), 3D models (`*.step`, `*.FCStd`, `*.f3d`), bills of materials and bond, finger and pad lists (`*.csv` under `pcb/` and `controller/`, `pads.csv`) | CERN-OHL-P-2.0 | `LICENSE-hardware.txt` |
| Documents, drawings (`*/drawings/*.pdf`), images, figures and results (`*.md`, `*.png`, `results/`) | CC BY 4.0 | https://creativecommons.org/licenses/by/4.0/ |

Hardware notice (CERN-OHL-P-2.0, section 3): the source of this design is
https://github.com/unipicto/PICdemo02. Keep this notice and the licence text with
any copy or product made from the design. The design is provided as is, without
warranty; it has not been fabricated or tested.

The layout script imports Nazca Design and its demo PDK "demofab", which are
distributed separately under AGPL-3.0 and are not included here. `femwell`, used by
`waveguide_sim.py`, is GPL-3.0 and is likewise installed separately, not included.
