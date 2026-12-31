# Check catalogue from real cases

What actually went wrong in real designs, how to recognise it and what helped. Go through it while measuring and use the
experience values when proposing changes. State per case: **fixed** = changed in the design or print files, **open** =
found, not changed, **rejected** = checked, not worth it. None of it is proven by a test print.

## 1. Screws

Per connection read five heights from the design: head seat, underside of the clamped part, start of the thread (boss,
core hole, nut), screw tip, bottom of the hole. From them:

- **Engagement** = tip minus thread start. Do not estimate it from the screw length.
- **Air** between clamped part and boss. Must be 0, otherwise something bends.
- **Rest** between tip and bottom of the hole. Must be positive, otherwise the screw bottoms out.

| Case | Finding | Outcome |
|---|---|---|
| Display screws M3x5 | 2.6 mm air between board and boss, only 0.8 mm engagement | fixed: M3x8 |
| Side part at a corner, M3x5 | 2 mm engagement, wall only 2 mm thick: a longer screw does not help | fixed: nut pockets, M3x6 |
| Corner cover | 1 mm air behind the screw face, the cover bends when tightened | fixed: wall 2 to 2.8 mm |
| Corner cover | heads stick out and take the impact | fixed: countersinks |
| Panel | clearance hole 2.4 mm narrower than core hole 2.53 mm | fixed: core hole 1.8 mm for ST2.2; `check.py` finds it (Pair) |
| Display stand | screw cuts into both parts and therefore does not pull them together | fixed: 3.4 mm clearance hole in the clamped part |
| Several devices | screw too long: hole only 3 mm deep for M3x5; two screws 0.9 mm into a diffuser; motor thread only 4.5 mm deep | fixed: deeper hole, corrected position, shorter screws |
| Saddle mount | clearance 3.6 mm narrows to 3.0 mm in the last 0.2 mm | open; `check.py` finds it (NARROW SPOT) |
| Several READMEs | screw length wrong or count missing | fixed: measured from the design, confirmed by the owner |

M3 core hole straight into plastic: designs used 2.53, 2.93 and 3.0 mm; 2.53 and 2.7 mm are untested by print. Report
2.9 mm and more as "may hold badly", not as an error. 2.93 mm usually means the hole was modelled in Fusion as an M3.5
thread instead of M3: change the thread of the hole, not the diameter.

After every change to a hole, wall or countersink check all five heights again, also at mirrored and copied spots.

## 2. Thin walls

- `check.py` reports hole walls under two lines (0.84 mm); `--paths` shows whether anything is printed there at all.
- A wall has two sides: always look at **all** neighbouring contours of the hole. On a mount the issue named only the wall
  towards the pocket, the one towards the rail was just as thin, so "move the hole outwards" would not have helped.
- Before proposing, calculate what the present outline allows at all. Only then talk about a bulge or a smaller screw.
- **Classic or Arachne:** on signs with raised lettering Classic drops the lettering almost completely, Arachne prints it,
  for at most 1 min and 0.03 g. The answer was a note in the README, no design change. On a mount Arachne also printed
  the hole walls, but only as one line; there the shape was changed.
- Thin can be intended: diffusers (0.3 to 0.4 mm, light), magnet pockets.
- Strengthen a wall at a screw hole without changing the rest: an own feature around the hole (0.75 to 1.25 mm) or a
  collar if a larger rounding does not work (5.6 mm).
- Hole close to the edge: open it to the edge instead of leaving 0.2 mm of wall.

## 3. Print files

| Case | How to recognise |
|---|---|
| One STL contained the whole device (35 bodies) | `check.py`: separate bodies with sizes |
| A part had two bodies in the design, the export delivered only one | compare STL volume with the design; combine bodies |
| STL not closed and without a source in the design | `check.py`: open edges; compare file names with `fusion_export.py parts` |
| Variants were missing in the current design | compare file names with `parts`; older design version |
| Four parts exported tilted, as installed | `check.py`: Lie. `measure.py --orientations` turns in 90 degree steps only and does **not** find it |
| Parts list and design differ | `fusion_export.py bom` against the parts list |

## 4. Fit with bought parts

Bought parts in a design are often placeholders. Word an overlap or tight fit as a question, not as an error.

- A display gap of 1.0 was enlarged to 1.18 mm.
- Overlapping "ears" turned out to be hidden old bodies: before reporting an overlap check that both bodies are visible
  and part of the device.
- A calculated clearance does not mean it rattles: a rail groove with 0.4 mm clearance holds firmly. Ask before changing.
- Connectors need room: two drafts were void because the plugs were missing.
- An ESP32 with soldered pin headers needs about 8.5 mm height; in 7.5 and 7.9 mm it fits only without.
- Model bought parts as simple bodies and test for collision. That showed a frame rod running through a mains socket.
  Overlaps at screw threads are intended.
- Assign openings in a case to their components and have the user confirm before changing them.

## 5. What brings how much (H2D slicer, 0.20 mm for comparison)

| Measure | Effect | Verdict |
|---|---|---|
| Correct the print orientation | up to -58 % time per part (45 to 19 min) | check first |
| Small parts on one plate | -6 to -65 % time | almost always |
| 0.28 mm layer height | -11 to -22 % time, rougher surface | hidden parts |
| Window in a thin plate | -19 g, -17 min (2 mm plate) | worth it, the plate prints solid |
| 10 % instead of 15 % infill | usually 0 to -2 % material, at most -12 % | rarely |
| Pockets in thick walls | 45 cm3 less in the design gave only -3.5 g and **+6 min** | rejected |
| Shorten core holes | nothing | rejected |
| 3 instead of 2 walls | at most +7 % time, +18 % material; strength never measured | load-bearing parts |

CAD volume says little about consumption: the inside is almost all air anyway, every pocket adds outer walls. Always
slice before naming a saving.

## 6. Supports and combining parts

- Splitting a part can save supports: one insert 145 g / 5:36 in one piece, 107 g / 2:27 split. The owner still chose one
  piece (few parts first). Offer both.
- Damper and foot in one part needed supports and more time: rejected.
- Exact mirror images cannot be made one part by turning.
- The slicer does not warn reliably about overhanging discs: look at `overhang_mm2`.

## 7. Mistakes while checking

- A slicer finding holds only for the settings used. "The wall is not printed" was true only with Classic.
- Look at the picture (`--images`) before a finding becomes a statement. Several early "findings" were evaluation bugs.
- Bambu Studio turns parts while arranging. Comparing paths with the design needs `--allow-rotations=0`.
- A suspicious number: measure again in a second, simple way.
- If the timeline is not at its end, all later screws and parts are missing in the evaluation.
- Finer or coarser tessellation changes an STL by up to 0.04 mm and 0.1 % volume. That is no change of the part.
