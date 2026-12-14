# Onboard optical connector: material and concept data

Only the facts that bear on the onboard / co-packaged connector and its micro-lens
array. The figures come from one resin supplier's public datasheet, brochures and
press releases for a high-index, high-temperature polyetherimide-class thermoplastic.
Supplier and trade names are left out on purpose; "DS" below means that datasheet,
"PR" the supplier's press material.

## Connector concept

| Fact | Source |
|---|---|
| Expanded-beam coupling: a free-form lens array on each side of the connector interface turns the fibre-array modes into wider free-space beams. | PR |
| Purpose: bridge the size gap between small chip waveguide modes and larger single-mode fibre modes. | PR |
| Benefit: looser sideways alignment at the interface and less sensitivity to dust. | PR |
| The arrays are micro-moulded from the high-index thermoplastic and used with established fibre connector technology; a mountable lens array with MPO connector pins was shown. | PR |
| A variant with total internal reflection turns the beam 90 degrees, for VCSEL or photodiode to chip coupling in a standard MT ferrule connector. Not used here: this chip is edge-coupled. | PR |
| Target use: co-packaged optics, where the optics sit close to the switch ASIC. | PR |

## From the chip to a standard cable

How this design brings the five ports to connectors a partner can plug into. Computed in `connector_sim.py`
(port map, loss) and `pcb/assembly.py` (fit); nothing here is built.

| Piece | What it is | Where |
|---|---|---|
| Chip-side lens array | 0.2 mm thick, glued to the facet | on the cooled carrier, in the board's notch |
| Gap | 0.5 mm of air; the two halves do not touch | |
| Fibre-side lens plate | 0.69 mm thick, on the face of the ferrule | 0.35 mm east of the board edge |
| Ribbon ferrule | standard 12-fibre ferrule, 250 µm pitch; the ports take positions 4 to 8; guide pins point away from the chip | held to the base plate (holder not drawn) |
| Ribbon | 83 mm over an 80 mm distance: held in line at both ends, it bows up 10 mm with a bend radius of 33 mm at the tightest points (ordinary single-mode ribbon: 30 mm) | free |
| Plug and bulkhead adaptor | angled multi-fibre push-on, single-mode | on a bracket on the base plate, 146 mm east of the chip board |
| Breakout cable | 12 single-fibre connectors; fibre n on leg n if straight-through | outside |

- **Force path.** A cable pushed into the adaptor loads the bracket and the base plate. The ribbon has slack
  and carries no push to the ferrule, the lens plate or the cooled carrier.
- **Legs.** 4 and 5: alignment loop (light sent into 4 comes back on 5). 6: transmitter 1. 7: receiver.
  8: transmitter 2. This holds if ferrule position 1 (the south end) is fibre 1 of the plug and the breakout
  cable is straight-through; a reversed (key-up to key-up) cable gives 13 minus these numbers.
- **Not settled.** How the ferrule with its lens plate is held and aligned to the chip-side array (the
  sideways tolerance of the mated pair is 19 µm for 1 dB, from `connector_sim.py`); the sizes of plug,
  adaptor and bracket, which are recalled from catalogue parts; whether the ferrule face must be angled to
  match the lens plate.

## Lens material: high-index polyetherimide-class thermoplastic

| Property | Value | Source |
|---|---|---|
| Refractive index, Sellmeier (valid 0.5 to 1.7 um) | B = 0.56262, 0.56145, 0.56329; C = 0.03324, 0.03264, 0.03307 | DS |
| Refractive index, table (resin series) | 1.665 at 589 nm, 1.639 at 850 nm, 1.627 at 1310 nm | DS |
| External transmission at 1 mm, uncoated | 87 % at 850 nm, 88 % at 1310 nm | DS |
| Transmission with anti-reflection coating on both sides | over 95 % | DS |
| dn/dT (23 to 140 C, at 1270 nm) | -10 x 10^-5 per C | DS |
| Thermal expansion (-40 to 150 C) | 5 x 10^-5 per C | DS |
| Glass transition temperature | 280 C (Vicat 279 C, HDT 269 C) | PR, DS |
| Abbe number | 18 | DS |

**The two index figures disagree.** The Sellmeier constants give 1.649 at 1310 nm, the
table gives 1.627. The simulation uses the Sellmeier constants, because they are given
for the specific grade and the table for the whole series. 

## Assembly and reliability

| Fact | Source |
|---|---|
| Survives lead-free reflow soldering: 260 C peak (JEDEC), 245 to 260 C per J-STD-020A. | DS |
| The lens array can be aligned to fibre and chip with optically transparent adhesive before reflow. | PR |
| Adhesives: the supplier lists dual-cure translucent, transparent and opaque optical adhesives as tested on FR-4 and ceramics. | DS |
| Alternative to epoxy: nano-silver sintering paste to fix the array to the board . | PR |
| After three reflow passes: no blistering, signal loss at most 0.4 dB (5 parts). | DS |
| After 1000 h hydro ageing: no haze, signal loss at most 1 dB. | DS |
| Micro-moulding yields millimetre-size parts in volumes of millions, with no grinding or polishing. | PR |

## Not in the brief (assumed in `connector_sim.py`)

Port pitch, lens shape and thickness, mode sizes of chip and fibre, operating
wavelength, the gap between the two arrays, and the chip's own thermal expansion.
