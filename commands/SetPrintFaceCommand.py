import adsk.core
import adsk.fusion

from ..apper import apper
from . import export_helpers

FACES_INPUT_ID = 'print_faces_input_id'
SELECTION_SET_NAME = 'Druckbett'
NO_PRINT_SET_NAME = 'Nicht drucken'


def part(face):
    """A component is one part; bodies in the root component are one part each."""
    body = face.body
    component = body.parentComponent
    root = apper.AppObjects().design.rootComponent
    return body.entityToken if component.id == root.id else component.id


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
        if component.id != root.id:  # selection sets want faces in the context of the root component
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


def update_no_print_set():
    """Keep the browser entry 'Selection Sets > Nicht drucken' equal to the excluded parts."""
    design = apper.AppObjects().design
    root = design.rootComponent
    excluded = export_helpers.excluded_parts()
    bodies = [body for body in root.bRepBodies if export_helpers.part_key(body) in excluded]
    seen = set()
    for occ in root.allOccurrences:
        if occ.component.id not in seen and export_helpers.part_key(occ.component) in excluded:
            seen.add(occ.component.id)
            bodies += list(occ.bRepBodies)
    old = design.selectionSets.itemByName(NO_PRINT_SET_NAME)
    if old:
        old.deleteMe()
    if bodies:
        design.selectionSets.add(bodies, NO_PRINT_SET_NAME)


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
    return body if component.id == apper.AppObjects().design.rootComponent.id else component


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


class _PrintableCommand(apper.Fusion360CommandBase):
    PRINTABLE: bool
    MESSAGE: str

    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        selection = command.commandInputs.addSelectionInput(
            FACES_INPUT_ID, 'Parts', 'Click any face of each part')
        selection.addSelectionFilter(adsk.core.SelectionCommandInput.Faces)
        selection.setSelectionLimits(1, 0)

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        faces = picked_faces(inputs)
        set_printable([owner(face) for face in faces.values()], self.PRINTABLE)
        apper.AppObjects().ui.messageBox(
            f'{self.MESSAGE}: {part_names(faces)}\n\nSave the design to keep it.')


class ExcludeFromPrintCommand(_PrintableCommand):
    CMD_ID = 'exclude_from_print_cmd_id'
    PRINTABLE = False
    MESSAGE = 'Not printed'


class IncludeInPrintCommand(_PrintableCommand):
    CMD_ID = 'include_in_print_cmd_id'
    PRINTABLE = True
    MESSAGE = 'Printed again'
