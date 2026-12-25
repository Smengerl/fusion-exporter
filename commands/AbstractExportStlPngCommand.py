import adsk.core
from pathlib import Path
import html
from typing import cast
from abc import ABC, abstractmethod

from ..apper import apper
from . import export_helpers
from . import print_highlight
from . import visualization
from .. import app_context
from .. import config

# Input IDs
COMPONENTS_NAME_INPUT_ID = 'components_input_id'
EXPORT_PNG_INPUT_ID = 'export_png_files_input_id'
PNG_SUB_PATH_INPUT_ID = 'png_sub_path_input_id'
EXPORT_ZSB_INPUT_ID = 'export_zsb_filest_input_id'
ZSB_SUB_PATH_INPUT_ID = 'zsb_sub_path_input_id'
EXPORT_FULL_ZSB_INPUT_ID = 'export_full_zsb_input_id'
EXPORT_FULL_ZSB_NAME_INPUT_ID = 'export_full_zsb_name_input_id'
ROOT_COMPONENT_NAME_INPUT_ID = 'root_component_name_input_id'
EXPORT_STL_INPUT_ID = 'export_stl_filest_input_id'
STL_SUB_PATH_INPUT_ID = 'stl_sub_path_input_id'
IMAGE_WIDTH_INPUT_ID = 'image_width_input_id'
IMAGE_HEIGHT_INPUT_ID = 'image_height_input_id'
INCLUDE_REFERENCED_COMPONENTS_INPUT_ID = 'transparency_input_id'
INCLUDE_FLAGGED_COMPONENTS_INPUT_ID = 'include_flagged_components_input_id'
VISUALIZATION_INPUT_ID = 'visualization_input_id'
VISUALIZATION_PREVIEW_INPUT_ID = 'visualization_preview_input_id'
ZOOM_TO_FIT_INPUT_ID = 'zoom_to_fit_input_id'
TRANSPARENT_INPUT_ID = 'transparent_background_input_id'
COMPONENTS_GROUP_ID = 'components_group_id'
WHAT_GROUP_ID = 'what_group_id'
PICTURES_GROUP_ID = 'pictures_group_id'
FOLDERS_GROUP_ID = 'folders_group_id'
PRINT_WARNING_INPUT_ID = 'print_warning_input_id'
FOLDER_GROUP_INPUT_IDS = (STL_SUB_PATH_INPUT_ID, PNG_SUB_PATH_INPUT_ID, ZSB_SUB_PATH_INPUT_ID,
                          ROOT_COMPONENT_NAME_INPUT_ID, EXPORT_FULL_ZSB_NAME_INPUT_ID)


def _read_inputs(inputs: adsk.core.CommandInputs, values: dict) -> dict:
    """Collect the values of all inputs, including those nested in groups.

    apper's input_values only contains top-level inputs, so everything inside a group would be missing.
    """
    for i in range(inputs.count):
        item = inputs.item(i)
        if item.objectType == adsk.core.GroupCommandInput.classType():
            _read_inputs(cast(adsk.core.GroupCommandInput, item).children, values)
        elif item.objectType == adsk.core.DropDownCommandInput.classType():
            selected = cast(adsk.core.DropDownCommandInput, item).selectedItem
            values[item.id] = selected.name if selected else None
        elif item.objectType == adsk.core.SelectionCommandInput.classType():
            sel = cast(adsk.core.SelectionCommandInput, item)
            values[item.id] = [sel.selection(n).entity for n in range(sel.selectionCount)]
        elif hasattr(item, 'value'):
            values[item.id] = item.value  # type: ignore[attr-defined]
    return values


def _find_input(inputs: adsk.core.CommandInputs, input_id: str):
    """itemById that also looks inside groups."""
    for i in range(inputs.count):
        item = inputs.item(i)
        if item.id == input_id:
            return item
        if item.objectType == adsk.core.GroupCommandInput.classType():
            found = _find_input(cast(adsk.core.GroupCommandInput, item).children, input_id)
            if found:
                return found
    return None


def _expand_group(inputs: adsk.core.CommandInputs, group_id: str):
    """Open a group so that the reason for a disabled OK button is visible."""
    group = _find_input(inputs, group_id)
    if group:
        cast(adsk.core.GroupCommandInput, group).isExpanded = True


def _sub_path_pref(pref: dict, key: str, default: str) -> str:
    """Stored sub folder. Older versions stored the full path, keep only the last folder name then."""
    value = pref.get(key, default) or default
    old_full_path_roots = (str(Path.home()), '/Users/', '/Volumes/', '/home/')
    if value.startswith(old_full_path_roots) or (len(value) > 1 and value[1] == ':'):  # also Windows drive
        return '/' + Path(value).name
    return value


def _root_has_bodies() -> bool:
    """A design without components can still be exported: the root component holds the bodies."""
    return apper.AppObjects().root_comp.bRepBodies.count > 0


def _print_parts(values: dict):
    """The parts the STL export would write, or nothing if STL export is off."""
    if not values.get(EXPORT_STL_INPUT_ID, config.EXPORT_STL_DEFAULT_VALUE):
        return []
    return export_helpers.print_parts(
        values.get(COMPONENTS_NAME_INPUT_ID) or [],
        bool(values.get(INCLUDE_REFERENCED_COMPONENTS_INPUT_ID)),
        bool(values.get(INCLUDE_FLAGGED_COMPONENTS_INPUT_ID)))


def _update_print_warning(inputs: adsk.core.CommandInputs):
    box = cast(adsk.core.TextBoxCommandInput, _find_input(inputs, PRINT_WARNING_INPUT_ID))
    if not box:
        return
    missing = [name for name, face, _ in _print_parts(_read_inputs(inputs, {})) if not face]
    box.isVisible = bool(missing)
    if missing:
        names = html.escape(', '.join(missing))
        box.formattedText = (f'<b>Warning: no print orientation set for {len(missing)} part(s)</b> (orange). '
                             f'They are exported as they are: {names}')


class AbstractExportStlPngCommand(ABC, apper.Fusion360CommandBase):
    """UI command: collect inputs and delegate export work to export_helpers."""


    @abstractmethod
    def selectComponents(self, selection_input: adsk.core.SelectionCommandInput):
        pass



    def on_preview(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values):
        print_highlight.draw(_print_parts(_read_inputs(inputs, {})))

    # Inputs of the confirmed dialog. The export itself runs in on_destroy, i.e. after the dialog has closed.
    _pending_values = None

    def on_destroy(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, reason, input_values):
        values, self._pending_values = self._pending_values, None
        if values is None or reason != adsk.core.CommandTerminationReason.CompletedTerminationReason:
            return
        self._run_export(values)

    def on_input_changed(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs,
                         changed_input: adsk.core.CommandInput, input_values: dict):
        _update_print_warning(inputs)
        if changed_input.id == VISUALIZATION_INPUT_ID:
            values = _read_inputs(inputs, {})
            mode = visualization.mode_from_label(values.get(VISUALIZATION_INPUT_ID))
            preview = cast(adsk.core.ImageCommandInput, _find_input(inputs, VISUALIZATION_PREVIEW_INPUT_ID))
            if preview:
                preview.imageFile = visualization.preview_image(mode)

    def validate_inputs(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs,
                        args: adsk.core.ValidateInputsEventArgs, input_values: dict) -> bool:
        values = _read_inputs(inputs, {})

        def check_text(input_id: str, enabled: bool = True) -> bool:
            """Mark an empty text input as error. Returns True if the input is valid."""
            text_input = cast(adsk.core.StringValueCommandInput, _find_input(inputs, input_id))
            value = values.get(input_id)
            valid = not enabled or (value is not None and len(value.strip()) > 0)
            if text_input:
                text_input.isValueError = not valid
            if not valid and input_id in FOLDER_GROUP_INPUT_IDS:
                _expand_group(inputs, FOLDERS_GROUP_ID)
            return valid

        is_stl = values.get(EXPORT_STL_INPUT_ID, config.EXPORT_STL_DEFAULT_VALUE)
        is_png = values.get(EXPORT_PNG_INPUT_ID, config.EXPORT_PNG_DEFAULT_VALUE)
        is_zsb = values.get(EXPORT_ZSB_INPUT_ID, config.EXPORT_ZSB_DEFAULT_VALUE)
        is_full_zsb = values.get(EXPORT_FULL_ZSB_INPUT_ID, config.EXPORT_FULL_ZSB_DEFAULT_VALUE)

        if not (is_stl or is_png or is_zsb):
            _expand_group(inputs, WHAT_GROUP_ID)
            return False

        valid = check_text(STL_SUB_PATH_INPUT_ID, is_stl)
        valid = check_text(PNG_SUB_PATH_INPUT_ID, is_png) and valid
        valid = check_text(ZSB_SUB_PATH_INPUT_ID, is_zsb or is_full_zsb) and valid
        valid = check_text(EXPORT_FULL_ZSB_NAME_INPUT_ID, is_full_zsb) and valid
        valid = check_text(ROOT_COMPONENT_NAME_INPUT_ID) and valid

        if values.get(IMAGE_WIDTH_INPUT_ID) is None or values.get(IMAGE_HEIGHT_INPUT_ID) is None:
            return False

        sels = values.get(COMPONENTS_NAME_INPUT_ID)
        if not sels and not _root_has_bodies():
            _expand_group(inputs, COMPONENTS_GROUP_ID)
            return False

        return valid

    def on_execute(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs, args, input_values: dict):
        # Only remember the settings here: Fusion keeps the dialog open until this handler returns.
        self._pending_values = _read_inputs(inputs, {})

    def _run_export(self, values: dict):
        ao = apper.AppObjects()

        folder_dlg = ao.ui.createFolderDialog()
        folder_dlg.title = 'Choose Export Folder'
        folder_dlg.initialDirectory = str(Path.home())
        result = folder_dlg.showDialog()
        if result != adsk.core.DialogResults.DialogOK:
            return

        base = Path(folder_dlg.folder)
        err = export_helpers.check_folder_validity(base)
        if err:
            ao.ui.messageBox(f'Invalid base folder: {base} - {err}')  # type: ignore
            return

        export_png = values.get(EXPORT_PNG_INPUT_ID, config.EXPORT_PNG_DEFAULT_VALUE)
        png_sub = values.get(PNG_SUB_PATH_INPUT_ID, config.PNG_SUB_PATH_DEFAULT_VALUE)
        png_path = (base / png_sub.lstrip('/')) if export_png else base
        if export_png:
            err = export_helpers.check_folder_validity(png_path)
            if err:
                ao.ui.messageBox(f'Invalid PNG folder: {png_path} - {err}')  # type: ignore
                return

        export_zsb = values.get(EXPORT_ZSB_INPUT_ID, config.EXPORT_ZSB_DEFAULT_VALUE)
        full_zsb_export = values.get(EXPORT_FULL_ZSB_INPUT_ID, config.EXPORT_FULL_ZSB_DEFAULT_VALUE)
        full_zsb_name = values.get(EXPORT_FULL_ZSB_NAME_INPUT_ID, config.EXPORT_FULL_ZSB_NAME_DEFAULT_VALUE)
        zsb_sub = values.get(ZSB_SUB_PATH_INPUT_ID, config.ZSB_SUB_PATH_DEFAULT_VALUE)
        zsb_path = (base / zsb_sub.lstrip('/')) if (export_zsb or full_zsb_export) else base
        if export_zsb or full_zsb_export:
            err = export_helpers.check_folder_validity(zsb_path)
            if err:
                ao.ui.messageBox(f'Invalid ZSB folder: {zsb_path} - {err}')  # type: ignore
                return

        export_stl = values.get(EXPORT_STL_INPUT_ID, config.EXPORT_STL_DEFAULT_VALUE)
        stl_sub = values.get(STL_SUB_PATH_INPUT_ID, config.STL_SUB_PATH_DEFAULT_VALUE)
        stl_path = (base / stl_sub.lstrip('/')) if export_stl else base
        if export_stl:
            err = export_helpers.check_folder_validity(stl_path)
            if err:
                ao.ui.messageBox(f'Invalid STL folder: {stl_path} -  {err}')  # type: ignore
                return

        width = values.get(IMAGE_WIDTH_INPUT_ID, config.IMAGE_WIDTH_DEFAULT_VALUE)
        height = values.get(IMAGE_HEIGHT_INPUT_ID, config.IMAGE_HEIGHT_DEFAULT_VALUE)
        if width is None or height is None:
            ao.ui.messageBox('Image size not specified')  # type: ignore
            return

        components = values.get(COMPONENTS_NAME_INPUT_ID) or []
        if not components and not _root_has_bodies():
            ao.ui.messageBox('No components selected')  # type: ignore
            return

        try:
            w = int(width)
            h = int(height)
        except Exception:
            ao.ui.messageBox('Invalid image size values')  # type: ignore
            return

        include_referenced_components = bool(values.get(INCLUDE_REFERENCED_COMPONENTS_INPUT_ID, config.INCLUDE_REFERENCED_COMPONENTS_DEFAULT_VALUE))
        include_flagged_components = bool(values.get(INCLUDE_FLAGGED_COMPONENTS_INPUT_ID, config.INCLUDE_FLAGGED_COMPONENTS_DEFAULT_VALUE))
        root_name = values.get(ROOT_COMPONENT_NAME_INPUT_ID, config.ROOT_COMPONENT_NAME_DEFAULT_VALUE)
        mode = visualization.mode_from_label(values.get(VISUALIZATION_INPUT_ID))
        zoom_to_fit = bool(values.get(ZOOM_TO_FIT_INPUT_ID, config.ZOOM_TO_FIT_DEFAULT_VALUE))
        transparent = bool(values.get(TRANSPARENT_INPUT_ID, config.TRANSPARENT_BACKGROUND_DEFAULT_VALUE))

        # Save preferences for next time (sub folders, not full paths)
        pref = app_context.get_preferences()
        pref[config.EXPORT_STL_KEY] = export_stl
        pref[config.STL_SUB_PATH_KEY] = stl_sub
        pref[config.EXPORT_ZSB_KEY] = export_zsb
        pref[config.ZSB_SUB_PATH_KEY] = zsb_sub
        pref[config.EXPORT_FULL_ZSB_KEY] = full_zsb_export
        pref[config.EXPORT_FULL_ZSB_NAME_KEY] = full_zsb_name
        pref[config.EXPORT_PNG_KEY] = export_png
        pref[config.PNG_SUB_PATH_KEY] = png_sub
        pref[config.INCLUDE_REFERENCED_COMPONENTS_KEY] = include_referenced_components
        pref[config.INCLUDE_FLAGGED_COMPONENTS_KEY] = include_flagged_components
        pref[config.IMAGE_WIDTH_KEY] = w
        pref[config.IMAGE_HEIGHT_KEY] = h
        pref[config.ROOT_COMPONENT_NAME_KEY] = root_name
        pref[config.VISUALIZATION_MODE_KEY] = mode
        pref[config.ZOOM_TO_FIT_KEY] = zoom_to_fit
        pref[config.TRANSPARENT_BACKGROUND_KEY] = transparent

        # Delegate actual export logic to helper module
        export_helpers.export_components(
            components,
            include_referenced_components, include_flagged_components,
            root_name,
            export_stl, stl_path,
            export_zsb, zsb_path,
            full_zsb_export, full_zsb_name,
            export_png, png_path,
            w, h,
            mode, zoom_to_fit, transparent)


    def on_create(self, command: adsk.core.Command, inputs: adsk.core.CommandInputs):
        pref: dict = app_context.get_preferences()
        inputs = command.commandInputs

        # Wide enough to show the labels of the left column completely; height fits the collapsed chapters.
        command.setDialogInitialSize(440, 420)

        # --- Print orientation warning (hidden while every part has a bed face) -------------------
        inputs.addTextBoxCommandInput(PRINT_WARNING_INPUT_ID, '', '', 4, True).isFullWidth = True

        # --- Components -------------------------------------------------------------------------
        comp_group = inputs.addGroupCommandInput(COMPONENTS_GROUP_ID, 'Components')
        sel = comp_group.children.addSelectionInput(COMPONENTS_NAME_INPUT_ID, 'Components', 'Select components to export')
        if sel:
            sel.addSelectionFilter(adsk.core.SelectionCommandInput.Occurrences)
            sel.setSelectionLimits(0 if _root_has_bodies() else 1, 0)
            self.selectComponents(sel)
        ref_box = comp_group.children.addBoolValueInput(INCLUDE_REFERENCED_COMPONENTS_INPUT_ID, 'Referenced components', True, '', pref[config.INCLUDE_REFERENCED_COMPONENTS_KEY])
        ref_box.tooltip = 'Include screws and other referenced components'
        flag_box = comp_group.children.addBoolValueInput(INCLUDE_FLAGGED_COMPONENTS_INPUT_ID, 'Components starting with "_"', True, '', pref[config.INCLUDE_FLAGGED_COMPONENTS_KEY])
        flag_box.tooltip = 'Include components whose name starts with "_"'

        # --- What to export ---------------------------------------------------------------------
        what_group = inputs.addGroupCommandInput(WHAT_GROUP_ID, 'What to export')
        what_group.children.addBoolValueInput(EXPORT_STL_INPUT_ID, 'STL files', True, '', pref[config.EXPORT_STL_KEY])
        what_group.children.addBoolValueInput(EXPORT_PNG_INPUT_ID, 'Component pictures', True, '', pref[config.EXPORT_PNG_KEY])
        zsb_box = what_group.children.addBoolValueInput(EXPORT_ZSB_INPUT_ID, 'Assembly pictures', True, '', pref[config.EXPORT_ZSB_KEY])
        zsb_box.tooltip = 'Pictures of components that contain further components'
        what_group.children.addBoolValueInput(EXPORT_FULL_ZSB_INPUT_ID, 'Include full assembly', True, '', pref[config.EXPORT_FULL_ZSB_KEY])

        # --- Pictures ---------------------------------------------------------------------------
        pic_group = inputs.addGroupCommandInput(PICTURES_GROUP_ID, 'Pictures')
        pic_group.children.addIntegerSpinnerCommandInput(IMAGE_WIDTH_INPUT_ID, 'Width', 100, config.IMAGE_MAX_SIZE, 1, pref[config.IMAGE_WIDTH_KEY])
        pic_group.children.addIntegerSpinnerCommandInput(IMAGE_HEIGHT_INPUT_ID, 'Height', 100, config.IMAGE_MAX_SIZE, 1, pref[config.IMAGE_HEIGHT_KEY])

        mode = visualization.normalize_mode(pref.get(config.VISUALIZATION_MODE_KEY))
        dropdown = pic_group.children.addDropDownCommandInput(
            VISUALIZATION_INPUT_ID, 'Visualization', adsk.core.DropDownStyles.TextListDropDownStyle)
        dropdown.tooltip = ('Look of the exported pictures. The design grid and ground shadows '
                            'cannot be controlled by add-ins and keep your Fusion settings.')
        for key, label in visualization.MODE_LABELS.items():
            dropdown.listItems.add(label, key == mode)
        pic_group.children.addImageCommandInput(VISUALIZATION_PREVIEW_INPUT_ID, '', visualization.preview_image(mode))

        zoom_box = pic_group.children.addBoolValueInput(ZOOM_TO_FIT_INPUT_ID, 'Zoom to fit for every picture', True, '', pref[config.ZOOM_TO_FIT_KEY])
        zoom_box.tooltip = ('Off: the whole assembly is fitted once and all pictures use this zoom, '
                            'so parts keep their relative scale.')

        transparent_box = pic_group.children.addBoolValueInput(TRANSPARENT_INPUT_ID, 'Transparent background', True, '', pref[config.TRANSPARENT_BACKGROUND_KEY])
        transparent_box.tooltip = ('Export the pictures without background (PNG with alpha channel). '
                                   'Line drawing and wireframe have no filled faces; use "Shaded, visible edges" for filled shapes.')

        # All chapters start collapsed. Fusion grows/shrinks the dialog with the open groups
        # and adds a scroll bar when it does not fit on the screen.
        for group in (comp_group, what_group, pic_group):
            group.isExpanded = False

        # --- Folders and names (collapsed) ------------------------------------------------------
        adv_group = inputs.addGroupCommandInput(FOLDERS_GROUP_ID, 'Folders and names')
        adv_group.isExpanded = False
        adv_group.children.addStringValueInput(STL_SUB_PATH_INPUT_ID, 'STL folder', _sub_path_pref(pref, config.STL_SUB_PATH_KEY, config.STL_SUB_PATH_DEFAULT_VALUE))
        adv_group.children.addStringValueInput(PNG_SUB_PATH_INPUT_ID, 'Component pictures folder', _sub_path_pref(pref, config.PNG_SUB_PATH_KEY, config.PNG_SUB_PATH_DEFAULT_VALUE))
        adv_group.children.addStringValueInput(ZSB_SUB_PATH_INPUT_ID, 'Assembly pictures folder', _sub_path_pref(pref, config.ZSB_SUB_PATH_KEY, config.ZSB_SUB_PATH_DEFAULT_VALUE))
        adv_group.children.addStringValueInput(ROOT_COMPONENT_NAME_INPUT_ID, 'Root component name', pref[config.ROOT_COMPONENT_NAME_KEY])
        adv_group.children.addStringValueInput(EXPORT_FULL_ZSB_NAME_INPUT_ID, 'Full assembly name', pref[config.EXPORT_FULL_ZSB_NAME_KEY])

        _update_print_warning(command.commandInputs)
