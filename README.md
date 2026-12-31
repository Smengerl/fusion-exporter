# Fusion 360 → GitHub Exporter and agentic print chain

[![3D Printing](https://img.shields.io/badge/3D_printing-STL-green)](#)
[![CAD](https://img.shields.io/badge/CAD-Autodesk_Fusion-green)](#)
[![License](https://img.shields.io/badge/license-CC%20BY--SA%204.0-blue)](http://creativecommons.org/licenses/by-sa/4.0/)

Auto GitHub Exporter turns your Autodesk Fusion 360 design into a ready-to-commit GitHub folder: one STL and one preview image per component, assembly previews and renderings of your named views.

With the [skills](skills/) in this repository an AI agent accompanies a part from the design in Fusion to the print on a Bambu Lab H2D, see [Agentic print chain](#agentic-print-chain).

## Table of Contents

- [Features](#features)
- [Installation](#installation)
- [Usage](#usage)
- [Command line](#command-line)
- [Agentic print chain](#agentic-print-chain)
- [Requirements](#requirements)
- [Compatibility](#compatibility)
- [Development](#development)
- [License](#license)
- [Authors](#authors)

This add-in automates exporting Fusion 360 designs (STL, PNG previews, etc.) and places the results into a folder layout ready to be published alongside project source on GitHub.

```text
print/
├── stl/   lower_part.stl, middle_part.stl, ...   (turned for printing)
├── png/   lower_part.png, middle_part.png, ...
├── zsb/   full.png            (assembly previews)
└── rendering/ front.png, ...  (one rendering per named view)
```

## Features

- Export parts and assemblies to common formats (STL and PNG previews)
- Place exported files into a consistent GitHub-friendly folder structure
- Integrates with the Fusion 360 GUI after installation
- Can be controlled from the [command line](#command-line), without the dialog

## Installation

Tests of the parts that do not need Fusion: `python3 tests/test_slicing.py` and `python3 tests/test_preflight.py` (needs `numpy`).

1. Clone the repository **with submodules**. The `apper` library is a git submodule; without it the add-in fails with `cannot import name 'apper'`.

   ```bash
   git clone --recursive https://github.com/Smengerl/fusion-exporter
   ```

   Already cloned without `--recursive`? Run:

   ```bash
   git submodule update --init --recursive
   ```

   Cloning directly into Fusion's AddIns directory is the easiest option:

   - macOS: `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/`

2. Start Fusion 360 and open the Add-Ins dialog. If you cloned somewhere else, add the folder manually via the green "+" next to "My Add-Ins".
3. Select **AutoExporter** and click **Run** to enable it.

## Usage

1. Open the design you want to export in Fusion 360.
2. Start the export via the buttons in the Add-Ins menu or the quick-access toolbar.
3. Choose **Export all parts to print** (everything not excluded from print, hidden or not) or **Export all visible**. You can change the selection in the dialog.
4. Adjust the options (see [Options](#options)), press OK and pick the output folder.

<img src="./images/toolbar_integration.png" alt="Toolbar buttons" width="600" />
The buttons to start the export in the quick access toolbar and the Add-In menu.

### Output

The exporter creates a repository-ready structure with exported binaries and preview images:

- A folder containing one `.stl` file per exported component that contains bodies, and one per exported body of the root component. Parts with a print bed face are turned for printing
- A folder with preview images for the same parts, shown as they lie on the print bed
- A folder with preview images for each assembly (component comprising of further components) including the full assembly of all components
- A folder with a rendered picture for each [named view](#renderings-of-named-views) of the design

**Set print bed face** and **Print on/off** are also in the quick access toolbar at the top of the window.

### Which parts are printed

Every part is printed unless you exclude it with **Print on/off**. Select components in the browser or parts in the view; the icon shows their state (green check: printed, red sign: not printed) and one click switches it. With nothing selected, or a mix of both, the button opens a dialog instead. An assembly stands for all parts in it. Excluded parts get no STL and no part picture from **Export all parts to print** and **Export all visible**; they still appear in assembly pictures, and you can still pick one by hand. They are collected in the selection set **Nicht drucken**. Setting a print bed face includes a part again. Save the design to keep the setting. Linked components (inserted from another design, such as library screws) are different: they always show up in the assembly pictures while they are visible, and are never exported as parts, so they can neither be excluded nor get a print bed face. To export one anyway, pick it by hand in the dialog or name it with `--part`.

### Print orientation

A part in assembly position is often in a poor position to print. Tell the exporter which face belongs on the print bed:

1. Start **Set print bed face** (Utilities > Add-Ins panel).
2. Click the planar face that should lie on the print bed, one per part (a component, or a body in the root component). Several parts can be marked at once.
3. Save the design. The mark is stored on the face.

The export then writes the STL of this part face down, standing at Z=0 and centred, and takes its picture from the front right top of the part lying like that. The model itself is not moved. Parts without a mark are exported in assembly position and listed as a warning. Mark a face again to change it, or use **Clear print bed face** and click any face of the part to remove the mark. If a marked face is rebuilt in the model, the mark can get lost.

The marked faces are also collected in the selection set **Druckbett** (browser folder Selection Sets). Click it to see them at any time.

While the export dialog is open, the bed faces are shown green. Parts without one are shown orange, and the dialog warns about them.

Bodies in the root component get one file each, named after the body, so give them meaningful names.

### Slicer settings and print notes

Some parts are printed differently from the rest of a project, and some things learned from a test print are not a slicer setting at all. **Slicer settings** (next to *Set print bed face*) stores both on a part, so they are saved with the design and travel with every copy and instance of the component.

Pick one or more parts (an assembly stands for all parts in it) and fill in what differs from the default:

- wall generator, wall loops, infill density, layer height, supports, thin walls, brim, filament
- **Other settings**: any other setting of Bambu Studio / OrcaSlicer as name and value
- **Reason for the settings**, and **Print notes**: free text of several lines, for example where no supports may be, which feature breaks easily, or in which order to remove supports

Where the picked parts differ, the field says so and stays as it is unless you change it. **Back to defaults** removes everything, notes included. Parts with stored data are listed in **Selection Sets > Druckvorgaben**. Linked components are refused. Save the design to keep the changes.

The data is one attribute per component (or root body), group `AutoExporter`, name `slicing`, every field optional:

```json
{
  "filament": "petg",
  "process": "prozess_020",
  "supports": "accepted",
  "thin_walls": "open",
  "settings": { "wall_generator": "arachne", "wall_loops": "3" },
  "reason": "lettering is thinner than one line",
  "notes": "No supports in the cable tie slots.\nKeep supports under the ceiling at the socket."
}
```

`supports` is `open` (default, not stored), `accepted` or `none`; `thin_walls` is `open` or `accepted`. Setting names are checked against [`commands/slicer_settings.txt`](commands/slicer_settings.txt). The exporter only stores and lists this data: applying it is up to whatever slices the files.

#### Parts list

The export can write the printed parts, with their quantity over the whole design, settings and notes, into a Markdown file (dialog: **Folders and names > Parts list**, command line: `--parts-list`). Only the text between these two lines is replaced; put them where the table belongs. A file that does not exist yet is created.

```
<!-- AutoExporter parts: start -->
<!-- AutoExporter parts: end -->
```

### Renderings of named views

Every named view of the design is rendered to `rendering/<view name>.png` with Fusion's local renderer. The standard views (top, front, right, home) do not count. A named view of Fusion only holds the camera, so the add-in also remembers what is visible in it.

1. Turn the model and hide what the picture should not show.
2. Start **Save render view** (Utilities > Add-Ins panel) and enter a name. The same name updates the view; with **Keep its camera** only the visibility changes.
3. Save the design.

The export applies the visibility of each view, renders it and restores what was visible before. A view made by hand in Fusion has no stored visibility and shows what is visible when the export starts. Parts added later are visible in all views. A view renamed in Fusion loses its stored visibility.

The picture is framed by the shorter side of its size, like a screenshot: a wider picture shows more left and right. Orthographic views are rendered with an almost parallel perspective camera. Rendering takes a few seconds per picture, more for large sizes, high quality and complex designs.

### Options

The export dialog has five chapters, all collapsed at first. Settings are saved automatically when an export is started.

**Components and bodies**

| Option | Description |
| --- | --- |
| Selection | Components and root bodies to export. Preselected: all parts to print, or the visible ones of them, depending on the command. |

<img src="./images/dialog_components.png" alt="Components chapter" width="380" />

**What to export**

| Option | Description |
| --- | --- |
| STL files | One `.stl` per part. |
| Component pictures | One PNG per part. |
| Assembly pictures | One PNG per component that only contains further components. |
| Include full assembly | One PNG of the whole assembly. It shows all visible components, linked ones such as screws included. |
| Turn to print orientation | On: STL files and part pictures show each part on its print bed face. Off: everything stays in assembly position. |

<img src="./images/dialog_what_to_export.png" alt="What to export chapter" width="380" />

**Pictures**

| Option | Description |
| --- | --- |
| Width / Height | Picture size in pixels (100 to 8000). |
| Visualization | *Current Fusion settings*, or a predefined mode with a preview picture: *Line drawing, visible edges*, *Shaded, visible edges*, *Shaded, hidden edges*, *Wireframe* (all with orthographic camera) and *Shaded, perspective*. |
| Zoom to fit for every picture | On: every picture is fitted on its own. Off: the full assembly is fitted once and all pictures use this zoom, so parts keep their relative scale. |
| Transparent background | PNGs with alpha channel. Line drawing and wireframe have no filled faces and are see-through as well; use *Shaded, visible edges* for filled shapes. |

<img src="./images/dialog_pictures.png" alt="Pictures chapter" width="380" />

**Renderings of named views**

| Option | Description |
| --- | --- |
| Render named views | On by default. No effect for a design without named views. |
| Width / Height | Picture size in pixels (108 to 4000), default 800 x 600. |
| Quality | 25 to 100; 75 (default) is *Final* in Fusion, 100 *Excellent*. |
| Transparent background | On by default. |

**Folders and names**

| Option | Description |
| --- | --- |
| STL folder, Component pictures folder, Assembly pictures folder | Sub folders below the export folder (defaults `/stl`, `/png`, `/zsb`), **Renderings folder** (`/rendering`). |
| Full assembly name | File name of the full assembly picture. |

<img src="./images/dialog_folders.png" alt="Folders and names chapter" width="380" />

After pressing OK you choose the export folder. The design grid and ground shadows cannot be controlled through Fusion's API, so they keep your current Fusion settings. After the export, visibility, visual style and camera are restored.

## Command line

`fusion_export.py` does the same without the dialog, for scripts and AI agents. It needs Python 3, no packages, and a running Fusion with the MCP server switched on (**Preferences > General > API > Fusion MCP Server**). It runs the code of this folder inside Fusion, so the add-in does not have to be started.

### Typical run

Open the design in Fusion, then, from the folder of this repository (or call the script with its full path; a relative `--out` refers to the folder you are in):

```bash
./fusion_export.py parts --faces 4                        # 1. which parts exist, which have no bed face?
./fusion_export.py mark lower_part --down=-z              # 2. outermost face pointing to model -Z lies on the bed
./fusion_export.py save                                   # 3. keep the marks (new version of the design)
./fusion_export.py export --out ~/my_project/print        # 4. STL files and pictures
```

### Commands

| Command | What it does |
| --- | --- |
| `parts [--faces N]` | Lists the parts with their print bed face, with `--faces` also the N largest planar faces of each (token, area in mm², normal). |
| `bom [--assembly NAME]` | Lists what the design, or one unit of an assembly, consists of, with quantities. Writes no file, see [Check a parts list](#check-a-parts-list). |
| `mark PART --down=DIR` | Marks the outermost planar face of the part that points to `+x`, `-x`, `+y`, `-y`, `+z` or `-z` of the design. Write it with `=`. |
| `mark --face TOKEN` | Marks exactly this face, with a token from `parts --faces`. For slanted faces. |
| `unmark PART` | Removes the mark. |
| `exclude PART...`, `include PART...` | Sets whether parts are printed. `parts` shows it as `print`. Take `--save`. |
| `slicing --part PART` | Shows the slicer settings and print notes of a part. With `--set KEY=VALUE` (`KEY=` removes it), `--filament`, `--process`, `--supports`, `--thin-walls`, `--reason`, `--notes` (`""` removes it) or `--clear` it changes them. Takes `--save`. |
| `save` | Saves the design. `mark` and `unmark` also take `--save`. |
| `views` | Lists the named views and what each one hides (`null`: nothing stored). |
| `view NAME [--hide X]... [--show X]...` | Defines or updates a named view: camera and visibility as on screen, `--hide`/`--show` applied on top. X is a component, occurrence path or root body. With `--keep` the stored camera and visibility stay and only `--hide`/`--show` change them. Takes `--save`. |
| `export --out DIR` | Exports all parts to print, also hidden ones. `--marked` takes only those with a bed face, `--visible` only visible ones, `--part NAME` (repeatable) exactly these, without assembly pictures and renderings. |

Part names are those listed by `parts`; they are also the file names. Linked components are not listed.

`export` prints the written files:

```json
{
  "selected": 1,
  "skipped": 0,
  "stl": ["/Users/me/my_project/print/stl/lower_part.stl"],
  "png": ["/Users/me/my_project/print/png/lower_part.png"],
  "zsb": ["/Users/me/my_project/print/zsb/full.png"],
  "turned": 1,
  "without_print_face": [],
  "rendering": ["/Users/me/my_project/print/rendering/front.png"],
  "views_without_visibility": [],
  "document": "my_design v3"
}
```

### Use with AI agents

An agent with a shell (for example Claude Code) calls the commands above. To choose a bed face it can look at the model through Fusion's own MCP server and then pass the direction or the face token to `mark`.

### Check a parts list

A hand-written parts list has prices, sources and notes that no model can supply. `bom` gives the quantities in the model to check it against:

```
./fusion_export.py --doc my_design bom --assembly enclosure_1x1
```

| Group | Contains |
| --- | --- |
| `printed` | parts to print. Unlike `export`, `bom` also leaves out names starting with `_`. A part with stored slicer settings or notes has them in `slicing`. |
| `hardware` | linked components, such as screws and nuts inserted from Fusion's library |
| `other` | everything else, such as modelled electronics, imported bearings or excluded parts |

`assemblies` names the top-level assemblies. Hidden components are counted too. Copies marked `(1)` or `(Mirror)` count as the same part; copies with their own name, such as `_lever_mirrored`, are listed under `other`. An assembly of STEP imports, such as a circuit board, is one part. Screws that are not modelled cannot be counted.

Parts in `other` with up to four bodies also have `sizes`: length, width and height of each body in mm, longest side first. Use them for rods and other parts that are cut to length. The sides are measured along the axes of the component, so a body that is modelled at an angle appears too large.

An AI agent can do the comparison: let it run `bom`, read your parts list and report where the quantities differ.

### Export options

The options of the dialog and their command line counterparts:

| Option | Default | Meaning |
| --- | --- | --- |
| `--marked`, `--visible`, `--part NAME` | all parts to print | only parts with a bed face, only visible ones, or exactly the named ones (also excluded ones) |
| `--no-stl`, `--no-png`, `--no-zsb`, `--no-full`, `--no-render` | all on | leave out STL files, part pictures, assembly pictures, full assembly picture, renderings |
| `--render-width`, `--render-height` | 800, 600 | size of the renderings (108 to 4000) |
| `--render-quality` | 75 | 25 to 100 |
| `--render-opaque` | off | renderings with background |
| `--no-orient` | off | ignore print bed faces: STL and pictures stay in assembly position |
| `--width`, `--height` | 800, 600 | picture size in pixels |
| `--visual` | `current` | `current`, `line_drawing`, `shaded_edges`, `shaded_hidden_edges`, `wireframe`, `shaded_perspective` |
| `--keep-scale` | off | one zoom level for all pictures |
| `--transparent` | off | pictures without background |
| `--stl-dir`, `--png-dir`, `--zsb-dir`, `--render-dir` | `/stl`, `/png`, `/zsb`, `/rendering` | sub folders of `--out` |
| `--full-name` | `full` | file name of the full assembly picture |
| `--parts-list FILE` | none | write the table of printed parts into this Markdown file, see [Parts list](#parts-list) |

`./fusion_export.py export --help` lists all options. The settings of the dialog are not used; the defaults are those of a fresh installation.

### Good to know

- Width and height must be 100 to 8000, and at least one kind of file has to be left switched on.
- A call that gets no answer within 60 minutes fails, but Fusion may still be working on it.
- It works on the **active** design. Add `--doc NAME` before the command (`./fusion_export.py --doc my_design export ...`) to fail instead of exporting the wrong one.
- Output is JSON. Exit code 0: done, 1: failed (message on stderr), 2: wrong arguments. Parts without a bed face are exported in assembly position, listed in `without_print_face` and named in a warning on stderr; the exit code stays 0. With `--no-orient` there is no warning.
- Marks are only kept once the design is saved (`--save` or `save`). This creates a new version.
- The MCP server has no login: every program on your computer can use it.
- Another server address can be set in `FUSION_MCP_URL`.

## Agentic print chain

Skills for Claude (Claude Code or Claude Desktop) that use the exporter, Bambu Studio and a printer connector. The add-in works without them.

| Use case | Result | Skills |
| --- | --- | --- |
| **Model and check:** change the design in Fusion, slice it, find supports, thin walls, mesh and slicer errors, fix them in Fusion | checked design | `fusion-modeling`, `print-optimization`, `bambu-printing` |
| **Prepare for printing:** store print orientation, slicer settings and print notes on the part | a design that carries all it needs for printing | `fusion-modeling` |
| **Document:** STL files, pictures and a parts list with print time, material and notes in your project repository | publishable folder | `bambu-printing` |
| **Print** with the settings from the design | print job on the printer | `bambu-printing` |

Example requests: "check whether the lid prints without supports", "make this part print faster and show me before and after", "export the design and update the parts list", "print two of the clips".

### What you need

| What | For |
| --- | --- |
| Autodesk Fusion with its MCP server switched on | read and change the design, export |
| Claude Code or Claude Desktop with a shell | run the skills and scripts |
| Bambu Studio | slicing |
| Python 3 with `numpy` and `pillow` | checking and slicing scripts |
| MCP server [bambu-printer-mcp](https://github.com/ceweldy/bambu-printer-mcp) registered as `bambu-printers` | AMS content, status, camera (printing only) |
| Bambu Connect | handover to the printer (printing only) |
| Computer use in Claude | dialogs and buttons of Bambu Connect; without it you click them yourself |
| `ffmpeg` | camera picture of the plate; without it you check the plate yourself |

Only macOS and the Bambu Lab H2D are tested. Print files are built for PETG at 0.20 mm on the right nozzle (AMS), optionally with PLA as support interface from the left one.

### Set it up

1. Clone this repository (see [Installation](#installation)) and link the three skills:

   ```bash
   mkdir -p ~/.claude/skills
   ```

   ```bash
   for s in fusion-modeling print-optimization bambu-printing; do ln -s "$PWD/skills/$s" ~/.claude/skills/$s; done
   ```

2. Install the Python packages:

   ```bash
   python3 -m pip install numpy pillow
   ```

3. Create the slicer profiles from your Bambu Studio:

   ```bash
   python3 skills/print-optimization/scripts/make_profiles.py
   ```

4. In Bambu Studio set up a project for the H2D with two filaments (1 = left nozzle, 2 = AMS) at 0.20 mm, save it as 3MF, then:

   ```bash
   python3 skills/bambu-printing/scripts/pipeline.py setup --template FILE.3mf
   ```

5. Add the text of [`skills/CLAUDE-snippet.md`](skills/CLAUDE-snippet.md) to your `CLAUDE.md` and fill in the placeholders.
6. Register the printer connector as described in its repository. Serial number and access code stay in its configuration, never in a project.

Profiles and template are written to `~/.config/print-chain/`. They are created on your machine because they come from Bambu Studio. In the folder of a design, `pipeline.py start` then tells what is still missing.

### What the agent asks before doing

On its own it reads, measures, slices, checks, exports into the project folder and proposes changes. It asks before it changes a shape, settings or orientation, saves the design or commits. Manual steps (start Fusion, save, lock a document, confirm the import in Bambu Connect, **Print** and **Send**) are offered as a question: *Claude does it now*, *I will do it myself*, *Not now*. Before a print you see the plate preview, the camera picture, material, nozzle, time and weight. A camera picture can miss a thin leftover part on the plate.

Passwords, permission prompts and physical work such as loading filament or clearing the plate are always yours.

### Limits and untested

- Supports cannot be blocked in single places; print notes are shown, not applied by a script.
- The checks judge G-code and shape, not a print. Strength is not calculated by any script.
- Untested: clicking **Print** and **Send** by the agent, the PLA support interface in this version of the scripts, applying optimisations in Fusion, collision check and simulation.

## Requirements

- Autodesk Fusion 360 (tested on versions current at development time)
- Python (included in Fusion 360's scripting environment)

## Compatibility

This add-in uses Fusion 360's Python API and should work on platforms where Fusion 360 runs (macOS and Windows). Behavior may vary between Fusion versions due to API changes.

## Development

To develop or extend the add-in:

1. Clone the repository (with `--recursive`) into your Fusion 360 AddIns folder.
2. Edit the Python scripts with your preferred editor.
3. Restart Fusion 360 or reload the add-in to apply changes.

Contributions are welcome.  
See `CONTRIBUTING.md` for details and follow the `CODE_OF_CONDUCT.md` when contributing.

## License

This project is licensed under the Creative Commons Attribution-ShareAlike 4.0 International License (CC BY-SA 4.0) — see `LICENSE.txt` for details or visit <http://creativecommons.org/licenses/by-sa/4.0/>

## Authors

- Simon Gerlach — <https://github.com/Smengerl>

---

If anything in this README is missing or unclear, please open an issue so we can improve the instructions.
