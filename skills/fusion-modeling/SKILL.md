---
name: fusion-modeling
description: Rules and experience for working on designs in Autodesk Fusion through the Fusion MCP server. Load before the first Fusion call whenever the user wants a design looked at, checked, changed or built.
---

# Working in Fusion through the MCP server

Answer the user in their language. `A=scripts/fusion_call.py` below is the script next to this file.

## Working style (defaults; the user's CLAUDE.md may change them)

- **Small steps:** one command to Fusion per work step.
- **Keep the view on the work:** Fusion always shows the part being worked on, so the user can follow.
- **Checkpoints:** plan intermediate steps and continue only after the user confirms.
- **Extend original sketches** instead of adding new or helper sketches.
- **Change the original extrusion.** "Offset face" only as an exception.
- **Change at the source:** change identical parts where later copies inherit from.
- **Create sketches in the component that changes**, not in the root or another component.
- **No repetition:** model once and use further instances of the same component; use patterns or copies for bodies and sketches.
- **Mass changes on one item first** (for example one of 16 screws): change, check, checkpoint, then the rest.
- **Name the parts to change explicitly** instead of collecting them in loops or by name pattern. Loops easily change too much and overload Fusion.
- **After every change to holes or countersinks** check whether screws and joints still fit (head seat, length, tip, joint state). That belongs to the checkpoint.

## Manual steps: check, context, ask

For every step below: first check automatically whether the state looks right, show what is needed to judge it, then ask
one multiple-choice question: **Claude does it now** / **I will do it myself** / **Not now**. A yes counts for this step
and this file only. A standing or scheduled instruction is never a yes.

| Step | Check before | Show |
|---|---|---|
| Start or restart Fusion | process and port; open and unsaved documents | what would be lost |
| Save the design | timeline has no errors; changes match what was agreed | list of changes, picture of the changed spot |
| Lock or unlock a document | current state; number of editable documents | that number |

Always the user: passwords, unlocking the screen, permission prompts, physical work.

## Starting and restarting Fusion

**Before the first call check that Fusion runs and answers:**

```bash
pgrep -x "Autodesk Fusion"            # process id, empty = not running
lsof -nP -iTCP:27182 -sTCP:LISTEN     # empty = the MCP server is not ready (yet)
```

The server is switched on under **Preferences > General > API > Fusion MCP Server**.

### Fusion is not running

1. Ask as above.
2. On yes: `open -b com.autodesk.fusion360`. Do not use the program path, it changes with every update.
3. Check the port every 10 s for at most 3 min, then run a small read-only query. If the port stays closed, look at a
   screenshot of Fusion (sign-in, update, recovery) and tell the user what it says. Signing in is theirs.
4. Open the wanted design and check its name. Right after the start only an untitled document is open.

### Fusion stops responding

Signs: two timeouts in a row, "Server unavailable" or "Remote end closed connection" for more than a minute although the
process runs. A user interface that still draws does not mean the MCP server answers. Single drops right after opening
a design are normal.

1. **Rule out harmless causes first:** locked screen, open dialog (screenshot), your own export or script still running.
2. **Collect what can be lost:** open documents (tabs in the screenshot), last saved state from the change log. Without an
   answer from Fusion it is often impossible to tell whether a document is unsaved. Say exactly that.
3. **Ask**, naming the open documents and that unsaved work is lost: *Quit and restart* / *I will save and restart
   myself* / *Keep waiting*. Recommend quitting only if nothing unsaved and no document of the user is open.
4. **On yes quit in stages**, by the process id read before, not by name:

   ```bash
   osascript -e 'with timeout of 20 seconds' -e 'tell application id "com.autodesk.fusion360" to quit' -e 'end timeout'
   kill PID       # only if the process is still there after 30 s
   kill -9 PID    # last stage, after another 15 s
   ```

   If Fusion asks whether to save while quitting: click nothing, kill nothing, ask the user.
5. Start as above. Do not accept or discard recovery dialogs and "~recovered" documents yourself, show them to the user.
6. Before going on, check read-only: version, write protection, timeline and the last changed dimensions against the
   change log. Note the restart there.
7. If Fusion hangs at the same spot again: no further restart, clarify the cause with the user.

Quitting leaves a report in `CER` that looks like a crash (`_poll`, `_curl_…`).

## Several sessions in Fusion

Fusion stands only one session at a time. Reserve it before the first call and release it afterwards:

```bash
python3 $A --status                              # reservation, last handover, disk space
python3 $A --reserve MODEL --minutes 30          # repeat to extend
python3 $A --release "MODEL v8 saved, open: …, unsaved: …"
```

- While a session holds a reservation the tool refuses all others, also read-only calls, and shows its address for
  `SendMessage`. Without a reservation there is no protection.
- **The exporter and screen control do not check the reservation:** look at `--status` yourself first. While an export
  runs (`pgrep -f fusion_export.py`) send nothing, even if Fusion reports idle.
- Messages arrive late. Status and log count, not the text of an old message.
- When handing over also send a message: what is open, what is unsaved, whether Fusion is free.
- Do not change, save or close other people's designs, including linked standard parts shown as modified.

## Send scripts only through `fusion_call.py`

```bash
python3 $A script.py ro      # read-only; without "ro" it may change things. The script needs def run(_context: str)
python3 $A --status          # process, port, screen lock, running call, lock
python3 $A --resume          # remove the lock, only after checking the design
```

The tool prevents the known crashes and says after a timeout what is going on. Do not bypass it with
`fusion_mcp_execute`, except for screenshots.

| Exit | Meaning | Then |
|---|---|---|
| 0 | done, also if it took longer than the timeout | continue |
| 1 | script error, Fusion rolled it back | fix the script |
| 2 | still running (output grows or Fusion computes), new calls are refused | wait, `--status` |
| 3 | crashed, with the spot from Fusion's own report | offer a restart, repeat nothing before the cause is clear |
| 4 | hangs: process alive, no output and no load | "Fusion stops responding" |
| 5 | not sent, the reason is printed | fix the reason |

**Locked screen:** macOS then throttles Fusion to priority 4 (`ps -o pri= -p PID`); scripts and exports stall for minutes
although nothing hangs. `fusion_call.py` lifts that during a call. For an export run by hand, send `caffeinate -u -t 2`
every few seconds while the priority is below 20.

After 3 and 4 the tool refuses further calls so that a chain of commands does not run blindly. Log of all calls:
`~/.cache/fusion-aufruf/protokoll.txt`. Long scripts should print something per step, that is how the tool sees they live.

**Memory:** `--status` shows free disk space and swapped memory. Below 5 GB free the tool refuses modifying calls: ask the
user to free space; with much swapping a restart of the Mac, but only after saving.

**Known triggers** (from Fusion's crash reports in `~/Library/Application Support/Autodesk/CER`):

- **Setting a joint value** (`rotationValue`, `slideValue`) when the joint cannot resolve its parts (`occurrenceOne` is
  `None` or raises `InternalValidationError`) crashes in `MoveJointsRequest::moveJoint`. The tool refuses direct setting;
  `set_joint(joint, value)` checks first and allows one joint per call. Move unresolvable joints with the mouse only.
- No crash but blocking for minutes: collision tests with `TemporaryBRepManager` over many parts in one call. Put a time
  guard in the **innermost** loop, few named parts per call, leave out screw threads and bearings.
- A hang of 37 minutes, presumably from **reading `description` or `partNumber` of many components**: Fusion seems to ask
  the cloud per component. Leave them out of loops.
- **A window opened by a script** (`messageBox` and the like) waits for a click and hangs. It is refused.

New crash: read the report, add the trigger here and as a rule in `FORBIDDEN` in the tool.

## Exporting STL files and pictures

Use `fusion_export.py` of this repository (see "Command line" in its README), not the dialog and not your own export
scripts. A project's own export rules in its `CLAUDE.md` take precedence.

- The exporter pictures parts from the **current view**: set the camera first. Compare new STL files with the old ones.
- **Archive (`f3z`) and video dialogs** only with a free screen and a saved document. While one is open, documents cannot
  be locked or unlocked and scripts cannot close it. After every export check by screenshot that no dialog is open.
- After exporting printed parts run the check of the `bambu-printing` skill (supports, thin spots, slicer errors).

## Changing many elements

1. Try it on **one** element of the type first, so errors do not show up halfway.
2. In complex designs roll the timeline back to **right behind the affected features** and change there. Rolling is
   allowed but sparingly: bundle changes at the same spot, move forward only as far as needed, announce it.
3. Work in **small batches** (at most 2 elements per call), one call after another. After a timeout check read-only first.
4. Keep a **change log**: every element (component, joint or feature) with old and new value, so it can be changed again
   or taken back.

## Long calls

- Rolling back and forward takes minutes in large designs. Start such calls in the background and do other work meanwhile.
- While a call runs you cannot offer anything. **Announce before** every modifying call what it does and when to stop it
  (rule of thumb: 30 s without a visible reaction in Fusion).
- After the **first** timeout send no further modifying call: check read-only, report, let the user decide.

## At every checkpoint

1. **Check yourself:** measure (all similar spots), compare the volume change with the calculation, compare the position
   of all parts before and after, check the timeline for errors, for printed parts prove "no supports" in the slicer
   instead of assuming it (a round arch still got them, 45° did not), set the view on the changed spot and look at it.
2. **Recommend:** the result of your check and whether it fits.
3. **The user looks in Fusion** and confirms by a multiple-choice question, your recommendation first.

## Before a change

- If `f.profile` of an extrusion is set anew, set `participantBodies` again afterwards: Fusion otherwise also cuts other
  bodies, even in other components.
- Bundle several sketch dimensions with `sketch.isComputeDeferred = True` (85 s without, 14 s with).
- First `assert` in the script that the design is as expected: document, timeline count, name of the feature at the
  insertion point, new feature not there yet.
- **Take dimensions of bought parts from the source** (board file, data sheet) and check openings, bosses and screws
  against them directly. A placeholder body in the design proves nothing.
- Check the timeline marker and unsaved changes.
- Find the sketch and features that drive the dimension and propose the way of changing it to the user.
- Never save unless the user says so.
- Before hiding parts remember their visibility and restore it.

## Write protection and the limit of 10 editable documents

Fusion for personal use allows at most 10 editable documents.

- **Before a change** check `dataFile.isReadOnly`. To unlock:
  `userInterface.commandDefinitions.itemById('ActiveDocumentActivateCommand').execute()`.
- **When done** lock it again (`ActiveDocumentDeactivateCommand`), also after aborting. Clarify unsaved changes first.
- Both commands run asynchronously on the active document: wait 15–45 s, check `isReadOnly`, only then close.
- Number of editable documents: `app.data.personalUseLimits.editableFileCount`.
- With many designs work one after another: unlock, change, save, lock, close.

## Keep calls small

Timeouts and a frozen Fusion always came from scripts that were too large.

- **One dimension per call.** Every change recomputes the whole timeline. Measure and set the camera in a call of its own.
- **Never walk the faces of all features or components** (has frozen Fusion). Search by sketches, parameter names or point
  probes at few places.
- After a timeout first read the parameter values only. A screenshot right after may be stale.
- After a crash or restart: check the state ("~recovered" document, timeline) and ask the user to save.

## Finding dimensions and features

- Listing sketches with matching circle diameters is cheap and leads quickly to the original sketch.
- Which feature hollows a spot: roll the timeline forward and test `pointContainment` at each step. Skip no index.
- Feature profiles and `extentOne` can only be read with the timeline rolled back. Then `moveToEnd()`.
- `sketchDimensions` can have `parameter == None`, `allParameters` contains non-numeric values. Handle both.
- A changed distance can move the reference line instead of the target line: never predict, measure.
- After every change measure **all** similar spots. Mirrored spots can come from another feature.

## Replacing parts and joints

- `Occurrence.replace(file, True)` replaces **every** instance in the design. Count all instances with `allOccurrences`
  first and name the number.
- The timeline error check must include joints **in groups** (`joint.healthState`, `errorOrWarningMessage`).
- Move joints by script only with `set_joint`, on a saved and locked design, then close without saving. Loose parts do not
  return when turned back; reopen before further measurements.
- Add new joints at the end of the timeline as as-built joints (`asBuiltJoints`): nothing moves and they stay
  resolvable. Compare all positions before and after.
- A part that does not move despite a joint, or the counterpart wandering: check grounding (`isGroundToParent`, also for
  bearings and springs in the same rigid group). `isGrounded` alone does not show it.
- After releasing a grounding, older position captures can suddenly act. Compare all positions at once.
- Couple motions with `rootComponent.motionLinks.createInput(joint1, joint2)`; bring joints of subassemblies into the root
  context with `createForAssemblyContext` first.

## Taking changes back

Name the features one by one before deleting. Never delete by name pattern what came from different requests.

## Change log, IDs and resuming

- **Keep a change log in the project folder**, extended after every step: time, change, components and features, timeline
  range, saved yes/no.
- **Store IDs with it** (JSON next to the log): `dataFile.id`, per component `id` and `entityToken`, per instance
  `fullPathName`, token and centre, parameters. Find them later with `design.findEntityByToken`. Do not compare tokens as
  text; linked standard parts share the component `id`.
- Read reference values of an old design **once** and store them.
- Put script helpers in a file (`--before helpers.py`) and keep it with the log.

## Avoiding crashes and long runs

- Before any loop over faces or edges: named bodies only, look at `faces.count` first.
- Overlaps: compare bounding boxes first, compute booleans only if they overlap.
- Neither read nor set `component.partNumber` and `component.description`. `component.name` is fine.
- Two timeouts in a row: send nothing more and offer a restart.
- Save at every confirmed checkpoint; **query nothing right afterwards** until the upload is done.
- `addExistingComponent` does not take over the position: set `transform2`, `snapshots.add()`, only then a rigid group.
- Sketches: offset start points slightly, set horizontal and vertical explicitly, `assert isFullyConstrained`.

## Experience with the MCP server

- Narrow queries to the affected parts. Walking all faces of all components takes very long.
- **Never walk `body.faces` of grid, mesh or lattice parts** (tens of thousands of faces; has crashed Fusion even
  read-only). Check `faces.count`; `boundingBox` is enough for dimensions.
- A call that timed out may still have run: check read-only before repeating.
- Pure queries with `ro`. A failed script is rolled back. Do not catch exceptions.
- API units are cm (× 10 = mm).
- Occurrences can be without bodies: check the count before `bRepBodies.item(0)`.
- One extrusion over faces with different normals fills only one side correctly: one feature per direction.
- "Offset face" fails easily at fillets and chamfers.
- Put new cuts **right behind the features of the part**. At the end of the timeline, behind the assembly, they fail with
  "no target body".
- Set appearance on the body (`body.appearance`); `Material.appearance` cannot be set.
- `isModified` stays `True` after a rolled back script: check timeline and volume instead.
