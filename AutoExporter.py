import adsk.core
import traceback

import os

from . import app_context

try:
    from . import config
    from .apper import apper
    
    # ************Samples**************
    # Basic Fusion 360 Command Base samples
    from .commands.ExportVisibleStlPngCommand import ExportVisibleStlPngCommand
    from .commands.ExportMarkedStlPngCommand import ExportMarkedStlPngCommand
    from .commands.SetPrintFaceCommand import SetPrintFaceCommand, ClearPrintFaceCommand
    from .commands.SetPrintFaceCommand import ExcludeFromPrintCommand, IncludeInPrintCommand

    # Various Application event samples
    from .commands.ExportDocumentSavedEvents import ExportDocumentSavedEvent

    # Create our addin definition object
    my_addin: apper.FusionApp = apper.FusionApp(config.app_name, config.company_name, config.DEBUG)
    my_addin.root_path = config.app_path



    my_addin.add_command(
        'Export all parts to print',
        ExportMarkedStlPngCommand,
        {
            'cmd_description': 'Export every part that is not excluded from print, turned for printing',
            'workspace': 'FusionSolidEnvironment', # Add to solid modeling environment
            'toolbar_tab_id': 'ToolsTab', # Add to default tools tab
            'toolbar_panel_id': 'SolidScriptsAddinsPanel', # Add to Add in section in tools tab
            'cmd_resources': 'cards', # Path to icon resources
            'command_promoted': True, # Promoted means it shows directly on the toolbar
            'cmd_id': ExportMarkedStlPngCommand.CMD_ID,
            'debug': config.DEBUG,
        }
    )
    my_addin.add_command(
        'Export all visible',
        ExportVisibleStlPngCommand,
        {
            'cmd_description': 'Export all visible components and bodies as STL and PNGs',
            'workspace': 'FusionSolidEnvironment', # Add to solid modeling environment
            'toolbar_tab_id': 'ToolsTab', # Add to default tools tab
            'toolbar_panel_id': 'SolidScriptsAddinsPanel', # Add to Add in section in tools tab
            'cmd_resources': 'visibility', # Path to icon resources
            'command_promoted': True, # Promoted means it shows directly on the toolbar
            'cmd_id': ExportVisibleStlPngCommand.CMD_ID,
            'debug': config.DEBUG,
        }
    )
    # The quick access toolbar needs its own entry: apper cannot promote a control there.
    my_addin.add_command(
        'Export all visible',
        ExportVisibleStlPngCommand,
        {
            'cmd_description': 'Export all visible components and bodies as STL and PNGs',
            'workspace': 'FusionSolidEnvironment',
            'cmd_resources': 'visibility',
            'command_in_qat_bar': True,
            'cmd_id': ExportVisibleStlPngCommand.CMD_ID,
            'debug': config.DEBUG,
        }
    )

    my_addin.add_command(
        'Set print bed face',
        SetPrintFaceCommand,
        {
            'cmd_description': 'Pick the faces that lie on the print bed. The export adds a turned STL for them.',
            'workspace': 'FusionSolidEnvironment',
            'toolbar_tab_id': 'ToolsTab',
            'toolbar_panel_id': 'SolidScriptsAddinsPanel',
            'cmd_resources': 'bedface',
            'command_promoted': True,
            'cmd_id': SetPrintFaceCommand.CMD_ID,
            'debug': config.DEBUG,
        }
    )

    my_addin.add_command(
        'Clear print bed face',
        ClearPrintFaceCommand,
        {
            'cmd_description': 'Remove the print bed face of the picked parts.',
            'workspace': 'FusionSolidEnvironment',
            'toolbar_tab_id': 'ToolsTab',
            'toolbar_panel_id': 'SolidScriptsAddinsPanel',
            'cmd_resources': 'visibility',
            'command_promoted': True,
            'cmd_id': ClearPrintFaceCommand.CMD_ID,
            'debug': config.DEBUG,
        }
    )

    for name, command_class, icon, description in (
            ('Do not print', ExcludeFromPrintCommand, 'print_exclude', 'Exclude the picked parts from the print export.'),
            ('Print again', IncludeInPrintCommand, 'print_include', 'Include the picked parts in the print export again.')):
        my_addin.add_command(
            name,
            command_class,
            {
                'cmd_description': description,
                'workspace': 'FusionSolidEnvironment',
                'toolbar_tab_id': 'ToolsTab',
                'toolbar_panel_id': 'SolidScriptsAddinsPanel',
                'cmd_resources': icon,
                'command_promoted': True,
                'cmd_id': command_class.CMD_ID,
                'debug': config.DEBUG,
            }
        )

    # The same three in the quick access toolbar, so they are one click away in every tab.
    for name, command_class, icon, description in (
            ('Set print bed face', SetPrintFaceCommand, 'bedface', 'Pick the faces that lie on the print bed.'),
            ('Do not print', ExcludeFromPrintCommand, 'print_exclude', 'Exclude the picked parts from the print export.'),
            ('Print again', IncludeInPrintCommand, 'print_include', 'Include the picked parts in the print export again.')):
        my_addin.add_command(
            name,
            command_class,
            {
                'cmd_description': description,
                'workspace': 'FusionSolidEnvironment',
                'cmd_resources': icon,
                'command_in_qat_bar': True,
                'cmd_id': command_class.CMD_ID,
                'debug': config.DEBUG,
            }
        )

    app = adsk.core.Application.cast(adsk.core.Application.get())
    ui = app.userInterface

    my_addin.add_document_event("auto_exporter_save_event", app.documentSaved, ExportDocumentSavedEvent)
    app_context.set_app(my_addin)



except:
    app = adsk.core.Application.get()
    ui = app.userInterface
    if ui:
        ui.messageBox('Initialization Failed: {}'.format(traceback.format_exc()))


def run(context):
    try:
        my_addin = app_context.get_app()
        pref: dict = my_addin.get_group_preferences(config.GROUP_PREFERENCES)

        if not config.EXPORT_STL_KEY in pref:
            pref[config.EXPORT_STL_KEY] = config.EXPORT_STL_DEFAULT_VALUE
        if not config.STL_SUB_PATH_KEY in pref:
            pref[config.STL_SUB_PATH_KEY] = config.STL_SUB_PATH_DEFAULT_VALUE
        if not config.EXPORT_ZSB_KEY in pref:
            pref[config.EXPORT_ZSB_KEY] = config.EXPORT_ZSB_DEFAULT_VALUE
        if not config.ZSB_SUB_PATH_KEY in pref:
            pref[config.ZSB_SUB_PATH_KEY] = config.ZSB_SUB_PATH_DEFAULT_VALUE
        if not config.EXPORT_FULL_ZSB_KEY in pref:
            pref[config.EXPORT_FULL_ZSB_KEY] = config.EXPORT_FULL_ZSB_DEFAULT_VALUE
        if not config.EXPORT_FULL_ZSB_NAME_KEY in pref:
            pref[config.EXPORT_FULL_ZSB_NAME_KEY] = config.EXPORT_FULL_ZSB_NAME_DEFAULT_VALUE
        if not config.EXPORT_PNG_KEY in pref:
            pref[config.EXPORT_PNG_KEY] = config.EXPORT_PNG_DEFAULT_VALUE
        if not config.PNG_SUB_PATH_KEY in pref:
            pref[config.PNG_SUB_PATH_KEY] = config.PNG_SUB_PATH_DEFAULT_VALUE
        if not config.IMAGE_WIDTH_KEY in pref:
            pref[config.IMAGE_WIDTH_KEY] = config.IMAGE_WIDTH_DEFAULT_VALUE
        if not config.IMAGE_HEIGHT_KEY in pref:
            pref[config.IMAGE_HEIGHT_KEY] = config.IMAGE_HEIGHT_DEFAULT_VALUE
        if not config.INCLUDE_REFERENCED_COMPONENTS_KEY in pref:
            pref[config.INCLUDE_REFERENCED_COMPONENTS_KEY] = config.INCLUDE_REFERENCED_COMPONENTS_DEFAULT_VALUE
        if not config.VISUALIZATION_MODE_KEY in pref:
            pref[config.VISUALIZATION_MODE_KEY] = config.VISUALIZATION_MODE_DEFAULT_VALUE
        if not config.ZOOM_TO_FIT_KEY in pref:
            pref[config.ZOOM_TO_FIT_KEY] = config.ZOOM_TO_FIT_DEFAULT_VALUE

        if not config.TRANSPARENT_BACKGROUND_KEY in pref:
            pref[config.TRANSPARENT_BACKGROUND_KEY] = config.TRANSPARENT_BACKGROUND_DEFAULT_VALUE

        if not config.ORIENT_KEY in pref:
            pref[config.ORIENT_KEY] = config.ORIENT_DEFAULT_VALUE

        app_context.set_preferences(pref)
    
        my_addin.run_app()
    except Exception:
        app = adsk.core.Application.get()
        ui = app.userInterface
        if ui:
            ui.messageBox('Error starting application: {}'.format(traceback.format_exc()))





def stop(context):
    try:
        my_addin = app_context.get_app()
        pref: dict = app_context.get_preferences()

        my_addin.stop_app()
        my_addin.save_preferences(config.GROUP_PREFERENCES, pref, False)
    except Exception:
        app = adsk.core.Application.get()
        ui = app.userInterface
        if ui:
            ui.messageBox('Error stopping add-in: {}'.format(traceback.format_exc()))
    app_context.set_app(None)
