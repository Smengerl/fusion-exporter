import json

import adsk.core
import adsk.fusion

from ..apper import apper
from . import export_helpers
from . import slicing

FACES_INPUT_ID = 'print_faces_input_id'
SELECTION_SET_NAME = 'Druckbett'
NO_PRINT_SET_NAME = 'Nicht drucken'
SLICING_SET_NAME = 'Druckvorgaben'


def part(face):
    """A component is one part; bodies in the root component are one part each."""
    body = face.body
    component = body.parentComponent
    root = apper.AppObjects().design.rootComponent
    return body.entityToken if component == root else export_helpers.component_key(component)


def picked_faces(inputs):
    """One face per part, the last pick wins."""
    selection = adsk.core.SelectionCommandInput.cast(inputs.itemById(FACES_INPUT_ID))
    faces = {}
    for i in range(selection.selectionCount):
        face = adsk.fusion.BRepFace.cast(selection.selection(i).entity)
        face = face.nativeObject or face
        faces[part(face)] = face
    return faces


def remove_marks(parts) -> int:
    """Delete the marks of these parts (and marks whose face no longer exists)."""
    design = apper.AppObjects().design
    removed = 0
    for attribute in design.findAttributes(export_helpers.PRINT_FACE_GROUP, export_helpers.PRINT_FACE_NAME):
        old = adsk.fusion.BRepFace.cast(attribute.parent)
        if not old or part(old) in parts:
            removed += bool(old)
            attribute.deleteMe()
    return removed


def update_selection_set():
    """Keep the browser entry 'Selection Sets > Druckbett' equal to the marked faces."""
    design = apper.AppObjects().design
    root = design.rootComponent
    faces = []
    for attribute in design.findAttributes(export_helpers.PRINT_FACE_GROUP, export_helpers.PRINT_FACE_NAME):
        face = adsk.fusion.BRepFace.cast(attribute.parent)  # None if the face no longer exists
        if not face:
            continue
        component = face.body.parentComponent
        if component != root:  # selection sets want faces in the context of the root component
            occurrences = root.allOccurrencesByComponent(component)
            if not occurrences.count:
                continue
            face = face.createForAssemblyContext(occurrences.item(0))
        faces.append(face)

    old = design.selectionSets.itemByName(SELECTION_SET_NAME)
    if old:
        old.deleteMe()
    if faces:
        design.selectionSets.add(faces, SELECTION_SET_NAME)


def _update_part_set(set_name, keys):
    """Keep the browser entry 'Selection Sets > set_name' equal to the bodies of these parts."""
    design = apper.AppObjects().design
    root = design.rootComponent
    bodies = [body for body in root.bRepBodies if export_helpers.part_key(body) in keys]
    seen = set()
    for occ in root.allOccurrences:
        key = export_helpers.part_key(occ.component)
        if key not in seen and key in keys:
            seen.add(key)
            bodies += list(occ.bRepBodies)
    old = design.selectionSets.itemByName(set_name)
    if old:
        old.deleteMe()
    if bodies:
        design.selectionSets.add(bodies, set_name)


def update_no_print_set():
    _update_part_set(NO_PRINT_SET_NAME, export_helpers.excluded_parts())


def set_slicing(parts, changes, clear: bool = False) -> list:
    """Apply `changes` (see slicing.change) to each part, given as root bodies or components.

    With `clear` the stored data is dropped first. Returns what each part has afterwards.
    """
    group, name = export_helpers.PRINT_FACE_GROUP, export_helpers.SLICING_NAME
    planned = []
    for target in parts:  # check everything before the first write
        attribute = target.attributes.itemByName(group, name)
        old = slicing.load(attribute.value) if attribute and not clear else {}
        planned.append((target, attribute, slicing.change(old, changes)))
    for target, attribute, data in planned:
        if data:
            target.attributes.add(group, name, json.dumps(data, ensure_ascii=False))  # add() also replaces
        elif attribute:
            attribute.deleteMe()
    _update_part_set(SLICING_SET_NAME, set(export_helpers.all_slicing()))
    return [data for _, _, data in planned]


def set_printable(targets, printable: bool):
    """Include or exclude parts, given as root bodies or components."""
    for target in targets:
        attribute = target.attributes.itemByName(export_helpers.PRINT_FACE_GROUP, export_helpers.NO_PRINT_NAME)
        if printable and attribute:
            attribute.deleteMe()
        elif not printable and not attribute:
            target.attributes.add(export_helpers.PRINT_FACE_GROUP, export_helpers.NO_PRINT_NAME, '1')
    update_no_print_set()


def owner(face):
    """What the print attributes of a face's part belong to: the root body or the component."""
    body = face.body
    component = body.parentComponent
    return body if component == apper.AppObjects().design.rootComponent else component


def targets(entities) -> list:
    """The parts behind picked faces, bodies or components. An assembly stands for all parts in it.

    Linked components are left out: Fusion's findAttributes() does not return what is set on them.
    """
    root = apper.AppObjects().design.rootComponent
    linked = {export_helpers.component_key(occ.component) for occ in root.allOccurrences if occ.isReferencedComponent}
    found = {}

    def add(target):
        found[export_helpers.part_key(target)] = target

    for entity in entities:
        face = adsk.fusion.BRepFace.cast(entity)
        body = face.body if face else adsk.fusion.BRepBody.cast(entity)
        if body:
            body = body.nativeObject or body
            add(body if body.parentComponent == root else body.parentComponent)
            continue
        occurrence = adsk.fusion.Occurrence.cast(entity)
        if not occurrence:
            continue
        pending = [occurrence]
        while pending:
            current = pending.pop()
            if export_helpers.is_exportable_component(current):
                add(current.component)
            pending += list(current.childOccurrences)
    return [target for key, target in found.items() if key[0] == 'body' or key[1] not in linked]


def linked_names(faces) -> str:
    """The linked components among these faces. findAttributes() does not return marks set on them."""
    design = apper.AppObjects().design
    return ', '.join(sorted({face.body.parentComponent.name for face in faces.values()
                             if face.body.parentComponent.parentDesign != design}))


def set_marks(faces):
    """Mark these faces (keyed by part), replacing earlier marks of the same parts.

    A part with a bed face is meant to be printed, so it is included again.
    """
    remove_marks(faces)
    set_printable([owner(face) for face in faces.values()], True)
    for face in faces.values():
        face.attributes.add(export_helpers.PRINT_FACE_GROUP, export_helpers.PRINT_FACE_NAME, '1')
    update_selection_set()


def part_names(faces) -> str:
    root = apper.AppObjects().design.rootComponent
    return ', '.join(
        face.body.name if face.body.parentComponent.id == root.id else face.body.parentComponent.name
        for face in faces.values())


class SetPrintFaceCommand(apper.Fusion360CommandBase):
    """Remember for each picked face that its part (component, or body in the root) is printed face down."""

    CMD_ID = 'set_print_face_cmd_id'

    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        selection = command.commandInputs.addSelectionInput(
            FACES_INPUT_ID, 'Bed faces', 'Select one planar face per part')
        selection.addSelectionFilter(adsk.core.SelectionCommandInput.PlanarFaces)
        selection.setSelectionLimits(1, 0)

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        faces = picked_faces(inputs)
        linked = linked_names(faces)
        if linked:
            apper.AppObjects().ui.messageBox(f'Nothing marked: linked components cannot be marked: {linked}')
            return
        set_marks(faces)
        apper.AppObjects().ui.messageBox(
            f'Print bed face set for: {part_names(faces)}\n\nSave the design to keep it.')


class ClearPrintFaceCommand(apper.Fusion360CommandBase):
    """Forget the print bed face of each picked part."""

    CMD_ID = 'clear_print_face_cmd_id'

    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        selection = command.commandInputs.addSelectionInput(
            FACES_INPUT_ID, 'Parts', 'Click any face of each part')
        selection.addSelectionFilter(adsk.core.SelectionCommandInput.Faces)
        selection.setSelectionLimits(1, 0)

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        faces = picked_faces(inputs)
        removed = remove_marks(faces)
        update_selection_set()
        apper.AppObjects().ui.messageBox(
            f'{removed} print bed mark(s) removed from: {part_names(faces)}\n\nSave the design to keep it.')
