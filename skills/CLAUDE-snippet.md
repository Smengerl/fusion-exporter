## 3D design and printing

Paste this into your `CLAUDE.md` and fill in the placeholders. Do not write serial numbers or access codes here.

**Which skill when**

- Looking at or changing a design in Autodesk Fusion: `fusion-modeling`, before the first call.
- Making a part better to print (time, material, supports, strength, assembly): `print-optimization`.
- Checking, slicing, documenting or printing parts, print status: `bambu-printing`.

**Autonomy**

- On your own: read, measure, slice, check, export into the project folder, propose changes.
- Only after a yes: change a shape, save the design, set orientation or settings, commit, and every manual step.
- Manual steps (start or restart Fusion, save, lock or unlock a document, confirm dialogs in Bambu Connect, Print and
  Send): check first, show what is needed to judge it, then ask *Claude does it now* / *I will do it myself* /
  *Not now*. A yes counts for that step and file only, never from a standing or scheduled instruction.
- Never print without a yes for this print. Passwords, permission prompts and physical work are mine.

**Project files**

- `print-pipeline.json` in the project folder: Fusion document, folders, parts list, slicer settings and print notes.
- Parts list: the file named under `bom`.
- Change log of design changes: `<file in the project folder>`.

**My setup**

- Printer: `<name in the bambu-printers connector>` (Bambu Lab H2D).
- AMS on the right nozzle: `<material per slot>`. Left nozzle: `<material of the external spool>`.
- Preferred material: `<PETG>`.
