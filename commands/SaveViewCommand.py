import html

import adsk.core

from ..apper import apper
from . import named_views

NAME_INPUT_ID = 'view_name_input_id'
KEEP_CAMERA_INPUT_ID = 'view_keep_camera_input_id'
INFO_INPUT_ID = 'view_info_input_id'


class SaveViewCommand(apper.Fusion360CommandBase):
    """Define or update a named view for the renderings, including what is visible in it."""

    CMD_ID = 'save_view_cmd_id'

    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        inputs = command.commandInputs
        inputs.addStringValueInput(NAME_INPUT_ID, 'View name', '')
        keep = inputs.addBoolValueInput(KEEP_CAMERA_INPUT_ID, 'Keep its camera', True, '', False)
        keep.tooltip = 'For an existing view: only store what is visible now, leave the camera as it is.'
        names = ', '.join(view.name for view in named_views.all_views()) or 'none yet'
        inputs.addTextBoxCommandInput(
            INFO_INPUT_ID, '', 'Turn the model and hide what the picture should not show, then save. '
            f'Existing views: {html.escape(names)}', 4, True).isFullWidth = True

    def validate_inputs(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs,
                        args: adsk.core.ValidateInputsEventArgs, input_values: dict) -> bool:
        return bool(inputs.itemById(NAME_INPUT_ID).value.strip())

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        name = inputs.itemById(NAME_INPUT_ID).value.strip()
        ui = apper.AppObjects().ui
        existing = [view for view in named_views.all_views() if view.name == name]
        if existing and inputs.itemById(KEEP_CAMERA_INPUT_ID).value:
            camera = existing[0].camera
            named_views.save_view(name)
            named_views.set_camera(existing[0], camera)
        else:
            named_views.save_view(name)
        ui.messageBox(f'View "{name}" saved.\\n\\nSave the design to keep it.')
