"""One button to switch printing of parts on and off; its icon shows the state of the current selection.

Icons: green check = printed, red sign = not printed, plain cube = nothing picked or mixed.
"""
import os

import adsk.core

from ..apper import apper
from .. import config
from . import export_helpers
from .SetPrintFaceCommand import set_printable, targets

PARTS_INPUT_ID = 'print_toggle_parts_input_id'
PRINT_INPUT_ID = 'print_toggle_print_input_id'

PRINTED, EXCLUDED, NEUTRAL = 'printer_include', 'printer_exclude', 'printer_toggle'


def state(parts) -> str:
    """The icon folder for these parts."""
    if not parts:
        return NEUTRAL
    excluded = export_helpers.excluded_parts()
    flags = {export_helpers.part_key(part) in excluded for part in parts}
    if len(flags) > 1:
        return NEUTRAL
    return EXCLUDED if flags.pop() else PRINTED


def _selected_parts() -> list:
    selections = adsk.core.Application.get().userInterface.activeSelections
    if not selections.count or not apper.AppObjects().design:
        return []
    return targets([selections.item(i).entity for i in range(selections.count)])


def show_state(definition_id: str, parts=None):
    """Put the icon matching `parts` (default: the current selection) on the button."""
    definition = adsk.core.Application.get().userInterface.commandDefinitions.itemById(definition_id)
    if not definition:
        return
    icon = state(_selected_parts() if parts is None else parts)
    folder = os.path.join(config.app_path, 'commands', 'resources', icon)
    if os.path.normpath(definition.resourceFolder) != os.path.normpath(folder):
        definition.resourceFolder = folder


class _SelectionHandler(adsk.core.ActiveSelectionEventHandler):
    def __init__(self, definition_id: str):
        super().__init__()
        self.definition_id = definition_id

    def notify(self, args):
        try:
            show_state(self.definition_id)
        except Exception:
            pass  # fires on every click: a failure must not open a dialog each time


_handler = None


def watch_selection(definition_id: str):
    global _handler
    _handler = _SelectionHandler(definition_id)
    adsk.core.Application.get().userInterface.activeSelectionChanged.add(_handler)


def unwatch_selection():
    global _handler
    if _handler:
        adsk.core.Application.get().userInterface.activeSelectionChanged.remove(_handler)
        _handler = None


class PrintToggleCommand(apper.Fusion360CommandBase):
    """With parts selected that agree, one click switches them. Otherwise a small dialog asks."""

    CMD_ID = 'toggle_print_cmd_id'
    _preselected = None  # (parts, print them) for the click without dialog

    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        self._preselected = None
        parts = _selected_parts()
        current = state(parts)
        if current != NEUTRAL:  # no inputs: Fusion runs the command at once
            self._preselected = (parts, current == EXCLUDED)
            return
        selection = command.commandInputs.addSelectionInput(
            PARTS_INPUT_ID, 'Parts', 'Pick components in the browser or click the parts')
        for selection_filter in (adsk.core.SelectionCommandInput.Occurrences,
                                 adsk.core.SelectionCommandInput.SolidBodies,
                                 adsk.core.SelectionCommandInput.Faces):
            selection.addSelectionFilter(selection_filter)
        selection.setSelectionLimits(1, 0)
        command.commandInputs.addBoolValueInput(PRINT_INPUT_ID, 'Print these parts', True, '', False)

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        if self._preselected:
            parts, printable = self._preselected
        else:
            selection = adsk.core.SelectionCommandInput.cast(inputs.itemById(PARTS_INPUT_ID))
            parts = targets([selection.selection(i).entity for i in range(selection.selectionCount)])
            printable = adsk.core.BoolValueCommandInput.cast(inputs.itemById(PRINT_INPUT_ID)).value
        if not parts:
            adsk.core.Application.get().userInterface.messageBox(
                'Nothing to switch: linked components are only exported on request and cannot be excluded.')
            return
        set_printable(parts, printable)

    def on_destroy(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, reason, input_values):
        # The command empties the selection without Fusion reporting it, so the icon is set here.
        show_state(command.parentCommandDefinition.id)
