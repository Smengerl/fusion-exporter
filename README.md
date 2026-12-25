# Fusion 360 → GitHub Exporter

[![3D Printing](https://img.shields.io/badge/3D_printing-STL-green)](#)
[![CAD](https://img.shields.io/badge/CAD-Autodesk_Fusion-green)](#)
[![License](https://img.shields.io/badge/license-CC%20BY--SA%204.0-blue)](http://creativecommons.org/licenses/by-sa/4.0/)

Auto GitHub Exporter turns your Autodesk Fusion 360 design into a ready-to-commit GitHub folder: one STL and one preview image per component, plus assembly previews.

## Table of Contents

- [Features](#features)
- [Installation](#installation)
- [Usage](#usage)
- [Requirements](#requirements)
- [Compatibility](#compatibility)
- [Development](#development)
- [License](#license)
- [Authors](#authors)

This add-in automates exporting Fusion 360 designs (STL, PNG previews, etc.) and places the results into a folder layout ready to be published alongside project source on GitHub.

```text
print/
├── stl/   lower_part.stl, middle_part.stl, ...
├── png/   lower_part.png, middle_part.png, ...
└── zsb/   full.png            (assembly previews)
```

## Features

- Export parts and assemblies to common formats (STL and PNG previews)
- Place exported files into a consistent GitHub-friendly folder structure
- Integrates with the Fusion 360 GUI after installation

## Installation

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
2. Start the export via the buttons in the Add-Ins menu or the quick-access toolbar).
3. Choose whether to export all components or only the currently visible components. You can adjust the selection in the following steps.
4. Adjust the options (see [Options](#options)), press OK and pick the output folder.

<img src="./images/toolbar_integration.png" height="200" />
The buttons to start the export in the quick access toolbar and the Add-In menu.

### Output

The exporter creates a repository-ready structure with exported binaries and preview images:

- A folder containing one `.stl` file per exported component that contains bodies
- A folder with preview images for each component that contain bodies
- A folder with preview images for each assembly (component comprising of further components) including the full assembly of all components
- Optionally a folder `stl_print` with turned copies of the STL files, see [Print orientation](#print-orientation)

### Print orientation

STL files are exported in assembly position, which is often a poor position to print in.

1. Start **Set print bed face** (Utilities > Add-Ins panel).
2. Click the planar face that should lie on the print bed, one per part (a component, or a body in the root component). Several parts can be marked at once.
3. Save the design. The mark is stored on the face.

Each export then also writes a turned copy (face down, standing at Z=0, centred) to `<STL folder>_print`, next to the STL folder. The model itself is not moved. Parts without a mark (components, or bodies in the root component) get no copy and are listed as a warning after the export. Mark a face again to change it, or use **Clear print bed face** and click any face of the part to remove the mark. If a marked face is rebuilt in the model, the mark can get lost.

The marked faces are also collected in the selection set **Druckbett** (browser folder Selection Sets). Click it to see them at any time.

While the export dialog is open, the bed faces are shown green. Parts without one are shown orange, and the dialog warns about them.

Bodies in the root component get one copy each, named after the body, so give them meaningful names.

### Options

The export dialog has four chapters, all collapsed at first. Settings are saved automatically when an export is started.

**Components**

| Option | Description |
| --- | --- |
| Components | The components to export. Preselected: all components ("Export all") or the visible top-level ones ("Export visible"). |
| Referenced components | Also export referenced components, for example screws. Off by default. |
| Components starting with `_` | Also export components whose name starts with `_` (useful for clones or mirrored parts). Off by default. |

<img src="./images/dialog_components.png" alt="Components chapter" width="380" />

**What to export**

| Option | Description |
| --- | --- |
| STL files | One `.stl` per component that contains bodies. |
| Component pictures | One PNG per component that contains bodies. |
| Assembly pictures | One PNG per component that only contains further components. |
| Include full assembly | One PNG of the whole assembly. It only shows components that take part in the export: hidden, referenced and `_` components are left out unless you include them. |

<img src="./images/dialog_what_to_export.png" alt="What to export chapter" width="380" />

**Pictures**

| Option | Description |
| --- | --- |
| Width / Height | Picture size in pixels (100 to 8000). |
| Visualization | *Current Fusion settings*, or a predefined mode with a preview picture: *Line drawing, visible edges*, *Shaded, visible edges*, *Wireframe* (all with orthographic camera) and *Shaded, perspective*. |
| Zoom to fit for every picture | On: every picture is fitted on its own. Off: the full assembly is fitted once and all pictures use this zoom, so parts keep their relative scale. |
| Transparent background | PNGs with alpha channel. Line drawing and wireframe have no filled faces and are see-through as well; use *Shaded, visible edges* for filled shapes. |

<img src="./images/dialog_pictures.png" alt="Pictures chapter" width="380" />

**Folders and names**

| Option | Description |
| --- | --- |
| STL folder, Component pictures folder, Assembly pictures folder | Sub folders below the export folder (defaults `/stl`, `/png`, `/zsb`). |
| Root component name | File name used if the root component itself contains bodies. |
| Full assembly name | File name of the full assembly picture. |

<img src="./images/dialog_folders.png" alt="Folders and names chapter" width="380" />

After pressing OK you choose the export folder. The design grid and ground shadows cannot be controlled through Fusion's API, so they keep your current Fusion settings. After the export, visibility, visual style and camera are restored.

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

- Simon Gerlach — <https://github.com/Smenger>

---

If anything in this README is missing or unclear, please open an issue so we can improve the instructions.
