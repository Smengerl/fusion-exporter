"""Visualization modes for picture export and view state handling."""
import os
from typing import Optional

import adsk.core
import adsk.fusion

from .. import config
from .print_orientation import rotation_to_down

# Mode keys (stored in the preferences)
MODE_CURRENT = 'current'
MODE_LINE_DRAWING = 'line_drawing'
MODE_SHADED_EDGES = 'shaded_edges'
MODE_SHADED_HIDDEN = 'shaded_hidden_edges'
MODE_WIREFRAME = 'wireframe'
MODE_SHADED_PERSPECTIVE = 'shaded_perspective'

# key -> dropdown label. Order = order in the dropdown.
MODE_LABELS = {
    MODE_CURRENT: 'Current Fusion settings',
    MODE_LINE_DRAWING: 'Line drawing, visible edges',
    MODE_SHADED_EDGES: 'Shaded, visible edges',
    MODE_SHADED_HIDDEN: 'Shaded, hidden edges',
    MODE_WIREFRAME: 'Wireframe',
    MODE_SHADED_PERSPECTIVE: 'Shaded, perspective',
}

DEFAULT_MODE = MODE_CURRENT

# Keys stored by earlier versions
LEGACY_MODES = {'line_hidden': MODE_LINE_DRAWING}

_IMAGE_DIR = os.path.join(config.app_path, 'commands', 'resources', 'visualization')


def normalize_mode(mode: Optional[str]) -> str:
    mode = LEGACY_MODES.get(mode, mode)
    return mode if mode in MODE_LABELS else DEFAULT_MODE


def mode_from_label(label: Optional[str]) -> str:
    for key, text in MODE_LABELS.items():
        if text == label:
            return key
    return DEFAULT_MODE


def preview_image(mode: str) -> str:
    return os.path.join(_IMAGE_DIR, f'{mode}.png')


def _style_and_camera(mode: str):
    """Return (visual style, camera type) of a mode. None = keep what Fusion currently uses.

    Note: Fusion's API offers no switch for the design grid and ground shadows, so
    these are not touched. Wireframe styles do not render shadows anyway.
    """
    vs = adsk.core.VisualStyles
    ct = adsk.core.CameraTypes
    return {
        MODE_LINE_DRAWING: (vs.WireframeWithVisibleEdgesOnlyVisualStyle, ct.OrthographicCameraType),
        MODE_SHADED_EDGES: (vs.ShadedWithVisibleEdgesOnlyVisualStyle, ct.OrthographicCameraType),
        MODE_SHADED_HIDDEN: (vs.ShadedWithHiddenEdgesVisualStyle, ct.OrthographicCameraType),
        MODE_WIREFRAME: (vs.WireframeVisualStyle, ct.OrthographicCameraType),
        MODE_SHADED_PERSPECTIVE: (vs.ShadedVisualStyle, ct.PerspectiveCameraType),
    }.get(mode, (None, None))


class ViewSettings:
    """How pictures are rendered: visualization mode and zoom behaviour."""

    def __init__(self, mode: str, zoom_to_fit_each: bool, transparent_background: bool = False):
        self.mode = mode
        self.zoom_to_fit_each = zoom_to_fit_each
        self.transparent_background = transparent_background
        self._locked_camera: Optional[adsk.core.Camera] = None
        self._ground = []  # ground effects switched off for the current picture
        self._preset = None

    def _configure(self, viewport: adsk.core.Viewport):
        style, camera_type = _style_and_camera(self.mode)
        if style is not None:
            viewport.visualStyle = style
        # viewport.camera returns a copy -> must be assigned back to take effect
        cam = viewport.camera
        cam.isSmoothTransition = False
        cam.viewOrientation = adsk.core.ViewOrientations.IsoTopRightViewOrientation  # type: ignore[assignment]
        if camera_type is not None:
            cam.cameraType = camera_type  # type: ignore[assignment]
        viewport.camera = cam

    def save_image(self, viewport: adsk.core.Viewport, file_name: str, width: int, height: int):
        """Render the viewport to a PNG file."""
        options = adsk.core.SaveImageFileOptions.create(file_name)
        options.width = width
        options.height = height
        options.isBackgroundTransparent = self.transparent_background
        viewport.saveAsImageFileWithOptions(options)
        self._show_ground()

    def lock_scale(self, viewport: adsk.core.Viewport):
        """Fit once on what is currently visible and reuse this camera for all pictures."""
        self._configure(viewport)
        viewport.fit()
        self._locked_camera = viewport.camera

    def apply(self, viewport: adsk.core.Viewport, bed_normal=None):
        """Prepare the viewport for the next picture (visibility must already be set).

        With bed_normal (outward normal of the print bed face) the part is shown as it lies on the bed.
        """
        if self._locked_camera is not None:
            viewport.camera = self._locked_camera
        else:
            self._configure(viewport)
            viewport.fit()
        if bed_normal:
            self._hide_ground()
            self._look_as_printed(viewport, bed_normal)

    def _hide_ground(self):
        """Ground shadow and plane stay with the model, so they are wrong behind a turned view.

        Fusion only allows to change them in the custom graphics preset.
        """
        preferences = adsk.core.Application.get().preferences.graphicsPreferences
        self._preset = preferences.graphicsPreset
        preferences.graphicsPreset = adsk.core.GraphicsPresets.CustomGraphicsPreset
        effects = preferences.canvasEffects
        names = ('isGroundShadowEnabled', 'isGroundPlaneEnabled', 'isGroundReflectionEnabled')
        self._ground = [(name, getattr(effects, name)) for name in names]
        for name in names:
            setattr(effects, name, False)

    def _show_ground(self):
        if self._preset is None:
            return
        preferences = adsk.core.Application.get().preferences.graphicsPreferences
        for name, value in self._ground:
            setattr(preferences.canvasEffects, name, value)
        preferences.graphicsPreset = self._preset
        self._preset, self._ground = None, []

    def _look_as_printed(self, viewport: adsk.core.Viewport, bed_normal):
        """Turn the camera instead of the part: front right top view of the part lying on the bed."""
        rows = rotation_to_down(bed_normal)  # model -> print bed (Z up)

        def to_model(x, y, z):
            length = (x * x + y * y + z * z) ** 0.5
            return [sum(rows[r][c] * value / length for r, value in enumerate((x, y, z))) for c in range(3)]

        camera = viewport.camera
        camera.isSmoothTransition = False
        extents = camera.viewExtents
        target = camera.target
        distance = camera.eye.distanceTo(target)
        eye = to_model(1, -1, 1)
        camera.viewOrientation = adsk.core.ViewOrientations.ArbitraryViewOrientation  # type: ignore[assignment]
        camera.eye = adsk.core.Point3D.create(
            target.x + eye[0] * distance, target.y + eye[1] * distance, target.z + eye[2] * distance)
        camera.upVector = adsk.core.Vector3D.create(*to_model(-1, 1, 2))
        viewport.camera = camera
        viewport.fit()
        if self._locked_camera is not None:  # centred on the part, but in the common scale
            camera = viewport.camera
            camera.isSmoothTransition = False
            camera.viewExtents = extents
            viewport.camera = camera


class ViewState:
    """Snapshot of everything the export changes, to restore it afterwards."""

    _FOLDER_PROPS = ('isJointsFolderLightBulbOn', 'isOriginFolderLightBulbOn', 'isSketchFolderLightBulbOn',
                     'isBodiesFolderLightBulbOn', 'isConstructionFolderLightBulbOn')

    def __init__(self, viewport: adsk.core.Viewport, root: adsk.fusion.Component):
        self._viewport = viewport
        self._style = viewport.visualStyle
        self._camera = viewport.camera
        self._components = []
        self._occurrences = []
        self._bodies = [(body, body.isLightBulbOn) for body in root.bRepBodies]
        for occ in root.allOccurrences:  # named views switch bodies inside components too
            self._bodies += [(body, body.isLightBulbOn) for body in occ.bRepBodies]
        self._remember_component(root)
        self._remember_children(root.occurrences)
        # Fusion draws the highlight of whatever is under the mouse pointer into saved pictures (#14).
        # What cannot be selected is not highlighted.
        self._selectable = [item for item in [o for o, _ in self._occurrences] + [b for b, _ in self._bodies]
                            if item.isSelectable]
        for item in self._selectable:
            item.isSelectable = False
        ui = adsk.core.Application.get().userInterface
        if ui.activeCommand == 'SelectCommand':  # not while the export dialog is running
            ui.terminateActiveCommand()  # drops a highlight that is already there
            adsk.doEvents()

    def _remember_component(self, comp):
        self._components.append((comp, [getattr(comp, p) for p in self._FOLDER_PROPS]))

    def _remember_children(self, occurrences):
        for i in range(occurrences.count):
            occ = occurrences.item(i)
            self._occurrences.append((occ, occ.isLightBulbOn))
            self._remember_component(occ.component)
            self._remember_children(occ.childOccurrences)

    def restore(self):
        """Best effort: every step is tried, so one failure does not block the others."""
        def attempt(action):
            try:
                action()
            except Exception:
                pass

        for item in self._selectable:
            attempt(lambda: setattr(item, 'isSelectable', True))
        for comp, values in self._components:
            for prop, value in zip(self._FOLDER_PROPS, values):
                attempt(lambda: setattr(comp, prop, value))
        for occ, visible in self._occurrences:
            attempt(lambda: setattr(occ, 'isLightBulbOn', visible))
        for body, visible in self._bodies:
            attempt(lambda: body.isLightBulbOn != visible and setattr(body, 'isLightBulbOn', visible))
        attempt(lambda: setattr(self._viewport, 'visualStyle', self._style))
        self._camera.isSmoothTransition = False
        attempt(lambda: setattr(self._viewport, 'camera', self._camera))
