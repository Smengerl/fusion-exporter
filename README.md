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
4. Follow the prompts to pick export targets and an output folder.

<img src="./images/toolbar_integration.png" height="200" />
The buttons to start the export in the quick access toolbar and the Add-In menu.

### Output

The exporter creates a repository-ready structure with exported binaries and preview images:

- A folder containing one `.stl` file per exported component that contains bodies
- A folder with preview images for each component that contain bodies
- A folder with preview images for each assembly (component comprising of further components) including the full assembly of all components

### Options

After starting an export you can adjust options such as:

- Skip components whose name starts with `_` (useful for clones or mirrored parts)
- Exclude referenced components (for example screws) from export
- Set image dimensions for preview exports
- Define a name for the root if this contains bodies to export
- Choose the **visualization** of the pictures: your current Fusion settings, or a predefined mode (line drawing with visible edges only, shaded with visible edges, wireframe, shaded with perspective camera). Modes other than "current" use an orthographic camera, except the perspective one.
- Switch **Zoom to fit for every picture** off to fit the whole assembly once and render all pictures at that zoom, so parts keep their relative scale.
- The full assembly picture and the fixed zoom only use components that take part in the export: hidden components, referenced components and `_` components are left out unless you include them.
- Tick **Transparent background** to export the pictures without background (PNG with alpha channel). Line drawing and wireframe have no filled faces, so they are see-through as well; use "Shaded, visible edges" for filled shapes.
- Folders and file names are in the collapsed group "Folders and names".

The design grid and ground shadows cannot be controlled through Fusion's API, so they keep your current Fusion settings. After the export, visibility, visual style and camera are restored.

All these settings are saved automatically when an export is started.

Screenshot of the configuration dialog:

<img src="./images/exporter_options.png" height="500" />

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
