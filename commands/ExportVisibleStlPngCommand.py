from . import export_helpers
from .AbstractExportStlPngCommand import AbstractExportStlPngCommand


class ExportVisibleStlPngCommand(AbstractExportStlPngCommand):
    """Export everything that is visible."""

    CMD_ID = 'export_stl_png_cmd_id'

    def preselection(self, include_referenced_components: bool) -> list:
        return export_helpers.visible_entities(include_referenced_components)
