"""Dialog for the slicer settings and print notes of parts (see slicing.py for the format)."""
import adsk.core
import adsk.fusion

from ..apper import apper
from . import export_helpers
from . import slicing
from .SetPrintFaceCommand import set_slicing, targets

PARTS_ID = 'slicing_parts_input_id'
INFO_ID = 'slicing_info_input_id'
TABLE_ID = 'slicing_table_input_id'
ADD_ID = 'slicing_add_input_id'
RESET_ID = 'slicing_reset_input_id'
ROW_NAME, ROW_VALUE = 'slicing_name_', 'slicing_value_'

DEFAULT = '(default)'
# key in slicing.flat(): label, offered values
DROPDOWNS = {
    'set:wall_generator': ('Wall generator', ('classic', 'arachne')),
    'supports': ('Supports', ('accepted', 'none')),
    'thin_walls': ('Thin walls', ('accepted',)),
    'set:brim_type': ('Brim', ('auto_brim', 'outer_only', 'inner_only', 'outer_and_inner', 'no_brim')),
}
TEXTS = {
    'set:wall_loops': 'Wall loops',
    'set:sparse_infill_density': 'Infill density (e.g. 25%)',
    'set:layer_height': 'Layer height (mm)',
    'filament': 'Filament',
    'reason': 'Reason for the settings',
}
NOTES = 'notes'


def _linked(entities) -> bool:
    design = apper.AppObjects().design
    for entity in entities:
        occurrence = adsk.fusion.Occurrence.cast(entity)
        if not occurrence:
            face = adsk.fusion.BRepFace.cast(entity)
            body = face.body if face else adsk.fusion.BRepBody.cast(entity)
            occurrence = body.assemblyContext if body else None
        if occurrence and export_helpers.is_linked(occurrence):
            return True
    return False


class SlicingCommand(apper.Fusion360CommandBase):
    CMD_ID = 'slicing_cmd_id'

    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        inputs = command.commandInputs
        command.setDialogInitialSize(460, 700)
        self._shown, self._rows, self._keys = {}, 0, None

        selection = inputs.addSelectionInput(PARTS_ID, 'Parts', 'Pick components in the browser or click the parts')
        for selection_filter in (adsk.core.SelectionCommandInput.Occurrences,
                                 adsk.core.SelectionCommandInput.SolidBodies,
                                 adsk.core.SelectionCommandInput.Faces):
            selection.addSelectionFilter(selection_filter)
        selection.setSelectionLimits(1, 0)
        inputs.addTextBoxCommandInput(INFO_ID, '', '', 2, True).isFullWidth = True

        for key, (label, _) in DROPDOWNS.items():
            inputs.addDropDownCommandInput(key, label, adsk.core.DropDownStyles.TextListDropDownStyle)
        for key, label in TEXTS.items():
            inputs.addStringValueInput(key, label, '')

        table = inputs.addTableCommandInput(TABLE_ID, 'Other settings', 2, '1:1')
        table.maximumVisibleRows = 6
        table.addToolbarCommandInput(inputs.addBoolValueInput(ADD_ID, 'Add setting', False, '', False))

        inputs.addTextBoxCommandInput(NOTES, 'Print notes', '', 8, False)
        inputs.addBoolValueInput(RESET_ID, 'Back to defaults', True, '', False).tooltip = (
            'Remove everything stored on the picked parts, notes included.')

        active = adsk.core.Application.get().userInterface.activeSelections
        entities = [active.item(i).entity for i in range(active.count)]
        self._show(inputs, self._parts(entities))

    @staticmethod
    def _parts(entities):
        return targets(list(entities)) if entities else []

    def _picked(self, inputs):
        selection = adsk.core.SelectionCommandInput.cast(inputs.itemById(PARTS_ID))
        return [selection.selection(i).entity for i in range(selection.selectionCount)]

    def _add_row(self, inputs, name='', value=''):
        table = adsk.core.TableCommandInput.cast(inputs.itemById(TABLE_ID))
        self._rows += 1
        cells = table.commandInputs
        row = table.rowCount
        table.addCommandInput(cells.addStringValueInput(f'{ROW_NAME}{self._rows}', 'Name', name), row, 0)
        table.addCommandInput(cells.addStringValueInput(f'{ROW_VALUE}{self._rows}', 'Value', value), row, 1)

    def _show(self, inputs, parts):
        """Fill the fields with what these parts have in common."""
        keys = sorted(export_helpers.part_key(part) for part in parts)
        if keys == self._keys:  # same parts, e.g. a second face: keep what was typed
            return
        self._keys = keys
        stored = export_helpers.all_slicing()
        shown = slicing.common([stored.get(key, {}) for key in keys]) if keys else {}
        self._shown = shown

        for key, (_, values) in DROPDOWNS.items():
            items = adsk.core.DropDownCommandInput.cast(inputs.itemById(key)).listItems
            items.clear()
            current = shown.get(key) or DEFAULT
            options = [DEFAULT, *values]
            if current not in options:  # "(differs)", or a value set on the command line
                options.append(current)
            for option in options:
                items.add(option, option == current)
        for key in TEXTS:
            adsk.core.StringValueCommandInput.cast(inputs.itemById(key)).value = shown.get(key, '')
        adsk.core.TextBoxCommandInput.cast(inputs.itemById(NOTES)).text = shown.get(NOTES, '')

        table = adsk.core.TableCommandInput.cast(inputs.itemById(TABLE_ID))
        table.clear()
        for key in sorted(shown):
            if key.startswith('set:') and key not in DROPDOWNS and key not in TEXTS:
                self._add_row(inputs, key[4:], shown[key])

        differs = sorted(key.replace('set:', '') for key, value in shown.items() if value == slicing.DIFFERS)
        info = adsk.core.TextBoxCommandInput.cast(inputs.itemById(INFO_ID))
        info.text = f'The parts differ in: {", ".join(differs)}. Untouched fields stay as they are.' if differs else ''
        info.isVisible = bool(differs)

    def _entered(self, inputs) -> dict:
        entered = {}
        for key in DROPDOWNS:
            item = adsk.core.DropDownCommandInput.cast(inputs.itemById(key)).selectedItem
            entered[key] = '' if not item or item.name == DEFAULT else item.name
        for key in TEXTS:
            entered[key] = adsk.core.StringValueCommandInput.cast(inputs.itemById(key)).value
        entered[NOTES] = adsk.core.TextBoxCommandInput.cast(inputs.itemById(NOTES)).text
        table = adsk.core.TableCommandInput.cast(inputs.itemById(TABLE_ID))
        for row in range(table.rowCount):
            name = adsk.core.StringValueCommandInput.cast(table.getInputAtPosition(row, 0)).value.strip()
            if name:
                entered[f'set:{name}'] = adsk.core.StringValueCommandInput.cast(table.getInputAtPosition(row, 1)).value
        return entered

    def on_input_changed(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs,
                         changed_input: adsk.core.CommandInput, input_values: dict):
        inputs = command.commandInputs  # `inputs` is the table's collection for changes inside it
        if changed_input.id == PARTS_ID:
            self._show(inputs, self._parts(self._picked(inputs)))
        elif changed_input.id == ADD_ID:
            self._add_row(inputs)

    def validate_inputs(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs,
                        args: adsk.core.ValidateInputsEventArgs, input_values: dict) -> bool:
        table = adsk.core.TableCommandInput.cast(command.commandInputs.itemById(TABLE_ID))
        valid = True
        for row in range(table.rowCount):
            cell = adsk.core.StringValueCommandInput.cast(table.getInputAtPosition(row, 0))
            name = cell.value.strip()
            cell.isValueError = bool(name) and name not in slicing.SETTING_NAMES
            valid = valid and not cell.isValueError
        return valid

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        inputs = command.commandInputs
        ui = adsk.core.Application.get().userInterface
        entities = self._picked(inputs)
        if _linked(entities):
            ui.messageBox('Nothing changed: linked components cannot carry slicer settings.')
            return
        parts = self._parts(entities)
        reset = adsk.core.BoolValueCommandInput.cast(inputs.itemById(RESET_ID)).value
        changes = {} if reset else slicing.edits(self._shown, self._entered(inputs))
        if not (reset or changes):
            return
        try:
            set_slicing(parts, changes, clear=reset)
        except ValueError as e:
            ui.messageBox(f'Nothing changed: {e}')
            return
        ui.messageBox(f'{"Removed from" if reset else "Stored on"} {len(parts)} part(s).\n\nSave the design to keep it.')
