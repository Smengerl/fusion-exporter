from . import export_helpers
from .AbstractExportStlPngCommand import AbstractExportStlPngCommand


class ExportMarkedStlPngCommand(AbstractExportStlPngCommand):
    """Export everything that has a print bed face, visible or not."""

    CMD_ID = 'export_marked_stl_png_cmd_id'

    def preselection(self, include_referenced_components: bool) -> list:
        return export_helpers.marked_entities(include_referenced_components)
