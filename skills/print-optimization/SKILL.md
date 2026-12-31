---
name: print-optimization
description: Check and improve existing Fusion designs for 3D printing on the Bambu H2D - print time, material, supports, print orientation, thin walls, strength, assembly - with measurements before and after. Use whenever the user wants a design or printed part optimised, stronger, lighter, faster or cheaper to print, without supports or easier to assemble, asks what could be better, or wants variants compared, also without the word "optimise". Not for plain slicing and printing (`bambu-printing`).
---

# Optimising Fusion designs for printing

Answer the user in their language. Basic idea: measure, one change, measure again. Without starting values nobody can say
whether a change helped, and many obvious ideas save almost nothing.

**Once per machine:** `python3 scripts/make_profiles.py` writes the slicer profiles from the installed Bambu Studio into
`~/.config/print-chain/profiles`.

Load the `fusion-modeling` skill before the first Fusion call; its rules (small steps, checkpoints, never save unasked)
apply here unchanged. Slicing for the real print and the print question are done by `bambu-printing`.

*Status: `measure.py` and `check.py` are tested on known faults from several designs, steps 1 to 3 on one mount.
**Untested:** applying changes in Fusion, the collision check and the Fusion simulation.*

## 1. Clarify the goals

First look whether the project already records requirements (print settings, ranking, rejected ideas) in its README,
`CLAUDE.md` or change log. Do not propose rejected ideas again.

What is still missing, ask in **one** round:

- **Ranking** of the goals. Suggestion: few part types > easy printing > low cost > strength > easy assembly.
- **Load cases:** where which force acts, where the part is held, static, impact or permanent, how warm it gets. Without
  a load case there is no statement about strength.
- **Off limits:** faces, dimensions and interfaces that must stay (fits, visible faces, bought parts, printed counterparts).
- Material, if not PETG.

## 2. Measure the starting values

If the project has a `print-pipeline.json`, use `bambu-printing/scripts/pipeline.py check` first: it applies the settings of
the project and the part and names support locations and thin spots. `measure.py` and `check.py` are for variants,
orientations and hole pairs; pass settings with `--set`.

Export the STL in print orientation with `fusion_export.py` (see `fusion-modeling`), then:

```bash
python3 scripts/measure.py PART.stl ... --out before.json
```

| Option | Purpose |
|---|---|
| `--orientations` | compare all six print orientations |
| `--fil petg\|pla\|tpu` | material |
| `--set sparse_infill_density=10%` | change a slicer setting (repeatable); enter project settings here |
| `--compare before.json` | difference to earlier values |
| `--wall 1.2` | limit for thin walls in mm |
| `--no-slice` | geometry only |

Reading the values:

- `minutes`, `grams`: slicer estimate with 0.20 mm standard, 2 walls, 15 % infill and automatic supports, profile
  "PETG HF". Good for comparisons, not as an absolute print time.
- `support_g` above 0: the slicer supports something. `overhang_mm2` is the area from about 45 degrees, also where the
  slicer bridges it without support. If they disagree, look at the spot.
- `wall_1percent_mm` says more than `wall_min_mm`: the minimum often hits a knife edge. `wall_min_at` is in the
  coordinates of the turned STL (middle of the bed = 0/0), not of the design.
- The wall measurement is a sample. "Nothing found" is no proof.

### Look for typical faults

```bash
python3 scripts/check.py PART_A.stl PART_B.stl ... --paths --images FOLDER
```

Pass all parts of an assembly together, otherwise the hole pairs cannot be compared. Without `--paths` it takes seconds,
with it every part is sliced.

| Message | Meaning |
|---|---|
| `Mesh` | open edges or several bodies: export or design broken |
| `Lie` | part is tilted, so exported as installed |
| `WALL` | wall between hole and neighbouring contour under two lines |
| `NARROW SPOT` | short narrower piece in the hole, the screw catches; can be an intended sacrificial layer |
| `Pair ... CHECK` | same hole pattern, almost the same diameter: wrong if the screw should grip in one of the parts |
| `Paths` | the slicer does not print wall or lettering here; also says whether Arachne does and whether a hole is affected. Look at the picture |

The H2D standard profile uses the "Classic" wall generator and drops walls under one line. "Arachne" usually prints them,
but as a single thin line. `--paths` therefore checks every finding with both:

| Finding | Proposal |
|---|---|
| lettering, decoration, nothing loaded; printed with Arachne | setting only: "Wall generator: Arachne" for this part, noted on the part |
| at a screw hole or load-bearing | change the shape, at least two lines (0.84 mm); Arachne at most as a stopgap |
| not printed with Arachne either | change the shape or drop it |

Never just write "is not printed", always say with which wall generator. Before recommending, check with
`measure.py --set wall_generator=arachne --compare before.json` what it costs in time and weight.

Limits: only round holes closed all around along the three axes are found.

Then read [references/findings.md](references/findings.md): faults no script sees (screw engagement, air behind screw
faces, missing variants) and experience values on what brings how much.

### Ease of assembly (in Fusion)

- **Collision:** `design.createInterferenceInput(...)` and `analyzeInterference`, only with explicitly named parts and
  after comparing bounding boxes (crash risk, see `fusion-modeling`).
- **Clearance:** measure at every joint. Starting value for printed on printed 0.2 to 0.3 mm per side, until the user's own
  prints show otherwise.
- **Screws:** head seat, air between the parts, engagement, rest to the bottom of the hole (see `findings.md`, section 1),
  at least 1 mm material around hole and countersink.
- **Parts list:** hold `fusion_export.py bom` against the list in the README.
- **Order and access:** go through every assembly step. Does the screwdriver reach the head straight? Does one part hide the
  next? Can parts be swapped or mounted the wrong way round? No script measures that, so mark it as an estimate.

### Strength

Start with the simplest means that answers the question:

1. **Hand calculation** for beams, tabs, hooks and screw bosses (bending, tension, shear). Show formula, assumptions and
   numbers. Take the strength from the filament data sheet and name the source. For tension across layers use the Z value.
2. **Simulation** if the shape is too involved. State below.
3. **Load test** on the printed part if people or expensive equipment hang on it. It does not replace a calculation.

Always say: the usual calculation assumes solid material, equally strong in all directions. Infill and layer adhesion make
the real part weaker. The numbers compare variants, they prove nothing.

## 3. Make proposals

First check orientation and slicer settings: they change nothing in the design and often bring most. Then the shape.

| Finding | Usual remedy |
|---|---|
| overhang needs supports | other orientation, 45 degree chamfer instead of a rounding downwards, 45 degree slope under the ledge |
| horizontal hole | teardrop shape |
| countersink or step above the bed | sacrificial layer or conical countersink |
| load across the layers | turn the part, lead a screw through the layers, split the part |
| breaking at an inner edge | radius, rib |
| too weak | first more walls, then ribs, infill last |
| long print time | reduce height, hollow solid regions, drop needless roundings |
| thin wall | multiple of the line width (0.42 mm), load-bearing from 1.2 mm |
| many parts | combine equal parts, make left and right symmetrical |

The limits are starting values for the 0.4 mm nozzle. Dimensions the user has printed and confirmed take precedence.

Result as a table, sorted by the user's ranking:

| # | Part, spot | Finding (measured) | Change | Expected effect | Drawback | Recommendation |
|---|---|---|---|---|---|---|

For walls that are too thin first calculate how much the present outline allows, and look at all sides of the hole.

Below about 5 % saving per part write "not worth it", unless supports disappear. Name conflicts of goals openly. Then let
the user choose and change nothing before.

## 4. Apply and measure again

Per chosen point: one change by the rules of `fusion-modeling`, export, `measure.py --compare before.json` and
`check.py --paths`, check the fit to neighbouring parts, checkpoint. If a change does not bring what was expected, say so
and propose taking it back.

## 5. Wrap up

- Table before/after per part and as a sum over the quantities.
- What is only calculated or estimated and which test print would settle it. Propose a small test piece.
- What was done **and what was rejected, with the reason**, into the project's change log.
- New kind of fault or new experience value: propose adding it to `references/findings.md`. If a test print confirms a
  dimension (core hole, clearance), enter it there and replace the starting value.

## Simulation: state of 2026-12

- Fusion has a module `adsk.sim` (preview). `Study.solve()` computes linear static studies only.
- The documentation shows no function that returns stress, deformation or safety factor as a number, only `showResults()`.
- **Untested:** whether a personal licence may solve at all. Query `solveCost()` first and start nothing that costs tokens.
- Alternative: FreeCAD with CalculiX (free, local, returns numbers, reads STEP). Not set up.
