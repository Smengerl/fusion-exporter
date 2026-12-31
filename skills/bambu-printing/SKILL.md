---
name: bambu-printing
description: Take a Fusion design to a print on a Bambu Lab H2D - export, check the parts in the slicer, build the print file, hand it to Bambu Connect and start the print. Use whenever the user wants to check printability, slice, know print time or material, prepare a parts list with them, print a part, or asks about the print status. Improving a design is `print-optimization`.
---

# From the design to the print (Fusion, Bambu Studio, H2D)

Answer the user in their language. `S` below is the `scripts` folder next to this file.

**Tested setup:** macOS, Bambu Lab H2D with 0.4 mm nozzles, AMS with PETG on the **right** nozzle, 0.20 mm. The left
nozzle has an external spool. Other printers are not supported, the print file builder handles PETG at 0.20 mm only.
Printing an STL produced in Fusion through these scripts has been done less often than slicing and handover: check the
printer after the start.

**Once per machine:**

1. `python3 ../print-optimization/scripts/make_profiles.py` (from this folder): slicer profiles from Bambu Studio.
2. In Bambu Studio create a project for the H2D with the two filaments (1 = left nozzle, 2 = AMS), 0.20 mm, and save it.
   Then `python3 S/pipeline.py setup --template FILE.3mf`. Slicing uses the settings of this project.

## The chain

Call `pipeline.py` in the project folder of the design.

| When | Command | Then |
|---|---|---|
| first use in a session | `python3 S/pipeline.py start` | fix every `MISSING` first, the way is shown. Check yourself that the `bambu-printers` tools can be loaded |
| project has no `print-pipeline.json` | `python3 S/pipeline.py setup` shows a proposal | clarify open points in **one** question, then `--write` |
| after every export | `python3 S/pipeline.py check [PART...]` | settle the findings (below) |
| decision on a part | `python3 S/pipeline.py part NAME --set wall_generator=arachne --reason "…"` or `--supports accepted\|none` | check this part again |

**To clarify when setting up:** Fusion document, folders for STL and pictures, place of the parts list, filament, process
profile and settings for all parts (walls, infill). Take what the project's README or `CLAUDE.md` already says instead of
asking. The file belongs into the project's repository.

```json
{
  "fusion": { "document": "my_design" },
  "folders": { "out": "print", "stl": "stl", "png": "png" },
  "bom": "README.md",
  "slicing": { "filament": "petg", "process": "process_020", "settings": { "wall_loops": "3" } },
  "parts": { "lid": { "notes": "no supports inside the pocket" } }
}
```

**Settings per part** override the project's. They are stored on the component in Fusion (dialog *Slicer settings* or
`fusion_export.py slicing --part NAME`); `parts` in the project file only where there is no Fusion design. **Before every
check and slice:** `fusion_export.py bom > bom.json` and give `--from-bom bom.json` to `check` **and** `slice_plate.py`,
the values from Fusion win. If Fusion cannot be reached, say that settings and print notes from the design are missing and
ask.

**Print notes** (free text on the part) are printed by `check` and `slice_plate.py` as `PRINT NOTE`. No script applies
them. For every note:

1. Apply what is possible as a setting of that part (`part NAME --set …`, `--interface`) and say what was changed.
2. Name what is not possible and ask. Example "no supports here": there are no support blockers, `bridge_no_support` and
   `enable_support` act on the whole part.
3. Before the print question show all notes of the parts on the plate, marked applied / not applied. Skip none silently.

If a print teaches something about **printing** a part, offer to write it on the part
(`slicing --part NAME --notes "…"`; read first, `--notes` replaces the text). Changes of shape belong into an issue.

**Parts list:** `fusion_export.py export … --parts-list FILE` writes settings and notes per part between its markers.
`pipeline.py check --table` adds filament, differing settings, print time, weight and supports; take the rows into the
project's parts list whenever something changed.

### What to tell the user

`check` ends with 0 (fine), 1 (decision needed) or 2 (error). Always take time, weight and supports from this run.

1. **Supports (`QUESTION`):** describe the place in words, name the amount, then ask: *accept*, *change the shape* (with
   the proposal and what it costs) or *override a setting for this part* if the tool found one that works. Store the
   answer with `part`, otherwise the question comes back.
2. **Too thin, not printed:** `QUESTION` means Arachne prints it as one thin line: enough for lettering and decoration,
   strengthen load-bearing walls. `ERROR` means Arachne does not print it either: change the shape. First see whether the
   spot is intended at all.
3. **`ERROR` from slicer, mesh or build volume:** do not go on, name the message and fix it at the source.
4. `NOTE`: mention briefly, no decision needed.

Bundle findings and order them by importance.

**Limits:** the verdict comes from G-code and shape, not from a print. Settings that support less can give ugly undersides.
`check` slices with "PETG HF", the print file with the filament of the template: take time and weight for the print
question from `slice_plate.py`.

## Manual steps: check, context, ask

For each step below: first check automatically, show what is needed to judge it, then ask one multiple-choice question:
**Claude does it now** / **I will do it myself** / **Not now**. A failed check is reported and the question is not asked
until it is fixed. Name in the question what could not be checked. A yes counts for this step and this file only; a
changed part needs a new one. A standing or scheduled instruction is never a yes.

| Step | Check before | Show |
|---|---|---|
| Export the Bambu Studio template project (setup) | printer, nozzle and filament selected | the selected profiles |
| Confirm the import dialog in Bambu Connect | file name, printer, time and weight match the sliced file | the same values |
| **Print** and **Send** in Bambu Connect | "Before a print" below | preview pictures and values |

Fusion's steps (start, save, lock) are in `fusion-modeling`. **Always the user:** passwords including unlocking the screen,
permission prompts, loading filament, clearing the plate and other physical work.

## Procedure

1. **Clarify the request.** Dimensions, tolerances, material, use. Ask before designing if unclear.
2. **Design** with `fusion-modeling`.
3. **Export** with `fusion_export.py` of this repository into the folders of `print-pipeline.json`. The file name appears
   later as print name: descriptive, no spaces.
4. **Check** with `pipeline.py check` until there is no open `QUESTION` and no `ERROR`.
5. **Build the print file.** First `get_printer_filaments` to see what the AMS holds (`tray_info_idx` of the slot):

   ```bash
   python3 S/slice_plate.py --from-bom bom.json --name NAME --spool GFG99 PART "PART2*4"
   ```

   One or several parts, with a count or as the path of an STL. The script arranges them on one plate, puts them on the
   right nozzle and checks the finished file: nozzle, settings per part, print area, distance. Go on only at `ok`.
   Result: `~/3d-prints/NAME.3mf` (`--out` for another folder).

   **PLA interface:** `--interface PART,PART` (or `all`) prints the contact layer of the supports from PLA on the left
   nozzle, without air gap and on a grid instead of tree supports. Useful for large supported ceilings. Ask first that PLA
   is loaded on the left: `get_printer_filaments` does not show the external spool. Bambu Connect must then show PETG at
   the right **and** PLA at the left nozzle. A prime tower takes some room; `--no-tower` drops it, since each nozzle has one
   material only. Do not support small bridges (cable tie slots): the supports hardly come out even with PLA.
6. **Hand over** to Bambu Connect:

   ```bash
   python3 S/handover.py FILE.3mf
   ```

   It starts Bambu Connect if needed and stops if the screen is locked. Exit 0 means "sent", not "arrived". With computer
   use, look at the window of Bambu Connect: compare name, printer, time and weight of the dialog *Import file* with the
   last line of `handover.py`, ask as above, confirm with *Import Gcode 3MF*, look again and only then report "handed
   over". Without computer use say exactly that and let the user confirm the dialog and do the following steps.
7. **Print**, below.

### Before a print

All of these first, each with its result:

- `check` has no open question and no error for the parts on the plate.
- `python3 S/preflight.py FILE.3mf --out FOLDER` ends with 0 (nozzle, print area) and gives the two plate pictures;
  `slice_plate.py` ended with `ok` for this very file (settings per part, distance).
- The AMS filament matches (`get_printer_filaments`).
- The printer is idle without HMS messages (`get_printer_status`).
- Camera picture (`camera_snapshot` with `bambu_model: "h2d"` and a `save_path`) shows an empty plate. It needs `ffmpeg`;
  give its path as `ffmpeg_path` if it is not found.

Then send `plate_1.png`, `top_1.png` and the camera picture to the user, **before** the question, with parts and counts,
material and AMS slot, nozzle, time, weight, printer and unresolved print notes. Say that the plate check is a picture
only and can miss a thin leftover part; printing onto it can damage the printer. Without a camera picture say so, ask the
user to look at the plate, and do not click *Send* without their answer.

**Claude does it now:** only after a yes to this question, for this file. In Bambu Connect click **Print**, verify printer,
nozzle and AMS slot in the next view, click **Send**. Never from a standing or scheduled instruction. If anything in the
window differs from what was asked about, stop and ask again.

After the start read the status (progress, remaining time) and the assignment: `mapping` in the status names the AMS slot
per filament, `[65535, 0]` means filament 2 from slot A1. If the wrong material is there, tell the user at once.

## Experience with printer and tools

- Do not start a print with the connector's `print_3mf` over LAN: the H2D rejects unsigned commands (HMS
  `0500_0500_0001_0007`) although the tool reports success. Go through Bambu Connect, and after any command to the printer
  check status and HMS instead of trusting the answer.
- The connector's `slice_stl` puts everything on the left nozzle and knows no settings per part: use `slice_plate.py`.
- Bambu Connect loses a file if it is only started by the handover link; `handover.py` starts it first.
- Bambu Studio ignores supports while arranging and then fails with "gcode path conflicts"; `slice_plate.py` arranges itself.
- `list_printer_files` does not show uploaded files on the H2D.
- The status and camera answers are far too long to read and get saved to a file: take only the needed fields
  (`status`, `raw.hms`, `raw.print_error`, `print`) from it, and look at the picture at `save_path`.
- The status answer contains the serial number. Never repeat serial number, access code or certificates in answers or
  write them into files of a project. They live in the connector's configuration only.
- The laser of the H2D cannot be controlled.
