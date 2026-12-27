"""Named views of the design: their visibility and the rendered pictures.

A named view of Fusion holds the camera only and cannot carry attributes, so what is hidden in a view is
stored in one attribute of the design. Parts are remembered as hidden, so new ones show up in every view.
"""
import json
import math
import re
import time
from pathlib import Path

import adsk.core
import adsk.fusion

from ..apper import apper

ATTRIBUTE_GROUP = 'AutoExporter'
ATTRIBUTE_NAME = 'viewVisibility'  # JSON: view name -> list of hidden keys
RENDER_TIMEOUT = 1800  # seconds for one picture
ORTHO_ANGLE = 0.02  # radians: the renderer only takes perspective, this narrow it looks orthographic


def path_name(occ: adsk.fusion.Occurrence) -> str:
    """fullPathName without the version of linked designs, which changes when they are updated."""
    return re.sub(r' v\d+(?=:)', '', occ.fullPathName)


def _items():
    """(key, occurrence or body) of everything with a light bulb.

    Occurrences are keyed by path, bodies by 'path|name', root bodies by '|name'.
    """
    root = apper.AppObjects().design.rootComponent
    for body in root.bRepBodies:
        yield f'|{body.name}', body
    for occ in root.allOccurrences:
        path = path_name(occ)
        yield path, occ
        for body in occ.bRepBodies:
            yield f'{path}|{body.name}', body


def hidden_now() -> set:
    """Keys of everything that is switched off at the moment."""
    hidden = set()
    for key, item in _items():
        body = adsk.fusion.BRepBody.cast(item)
        if not item.isLightBulbOn or (body and not body.parentComponent.isBodiesFolderLightBulbOn):
            hidden.add(key)
    return hidden


def apply_visibility(hidden: set):
    for key, item in _items():
        body = adsk.fusion.BRepBody.cast(item)
        if body and not body.parentComponent.isBodiesFolderLightBulbOn:
            body.parentComponent.isBodiesFolderLightBulbOn = True
        wanted = key not in hidden
        if item.isLightBulbOn != wanted:
            item.isLightBulbOn = wanted


def resolve(names) -> set:
    """Keys for names given by the user: an occurrence path, a component or a root body."""
    keys = set()
    for name in names:
        found = {f'|{body.name}' for body in apper.AppObjects().design.rootComponent.bRepBodies if body.name == name}
        for occ in apper.AppObjects().design.rootComponent.allOccurrences:
            if name in (path_name(occ), occ.component.name):
                found.add(path_name(occ))
        if not found:
            raise ValueError(f'No component, occurrence or root body named "{name}"')
        keys |= found
    return keys


def all_views() -> list:
    """The user's named views (the standard views top, front, right and home are not among them)."""
    views = apper.AppObjects().design.namedViews
    return [view for view in (views.item(i) for i in range(views.count)) if not view.isBuiltIn]


def stored_visibility() -> dict:
    """View name -> set of hidden keys."""
    attribute = apper.AppObjects().design.attributes.itemByName(ATTRIBUTE_GROUP, ATTRIBUTE_NAME)
    return {name: set(keys) for name, keys in json.loads(attribute.value).items()} if attribute else {}


def _distance(camera: adsk.core.Camera) -> float:
    return camera.eye.distanceTo(camera.target)


def set_camera(view, camera: adsk.core.Camera):
    """view.camera = camera, keeping the distance of a perspective camera.

    Fusion derives that distance from viewExtents when a camera is stored, and gets it wrong by a large
    factor. So store it once, see where the eye ended up and correct viewExtents by that factor.
    """
    if camera.cameraType != adsk.core.CameraTypes.OrthographicCameraType:
        wanted = _distance(camera)
        camera.viewExtents = 1.0
        view.camera = camera
        camera.viewExtents = wanted / _distance(view.camera)
    view.camera = camera


def save_view(name: str, keep: bool = False, hide=(), show=()) -> dict:
    """Define or update a named view: camera and visibility as on screen.

    With `keep` the stored camera and visibility of an existing view stay, only `hide` and `show` change.
    """
    ao = apper.AppObjects()
    name = name.strip()
    if not name:
        raise ValueError('The view needs a name')
    existing = next((view for view in all_views() if view.name == name), None)
    stored = stored_visibility()
    if keep and not existing:
        raise ValueError(f'No named view "{name}" to keep. Views: {", ".join(v.name for v in all_views()) or "none"}')
    hidden = stored.get(name) if keep else None
    if hidden is None:
        hidden = hidden_now()
    hidden = (hidden | resolve(hide)) - resolve(show)  # both fail on a typo before anything is changed

    if not keep:
        camera = ao.app.activeViewport.camera
        view = existing or ao.design.namedViews.add(camera, name)
        if not view:
            raise RuntimeError(f'Fusion could not create the named view "{name}"')
        set_camera(view, camera)

    stored[name] = hidden
    names = {view.name for view in all_views()}  # forget deleted and renamed views
    value = {view: sorted(keys) for view, keys in stored.items() if view in names}
    ao.design.attributes.add(ATTRIBUTE_GROUP, ATTRIBUTE_NAME, json.dumps(value))
    return {'view': name, 'hidden': sorted(hidden)}


def render_camera(camera: adsk.core.Camera, width: int, height: int) -> adsk.core.Camera:
    """A new camera that makes the renderer show what the view shows.

    Fusion's renderer does not take orthographic cameras as they are, and it applies the field angle to
    the height of the Fusion window while keeping the width of that window. Both are compensated here:
    the picture frames the view like a screenshot of the same size (measured, see README).
    """
    direction = camera.target.vectorTo(camera.eye)
    if camera.cameraType == adsk.core.CameraTypes.OrthographicCameraType:
        angle, visible = ORTHO_ANGLE, camera.viewExtents  # along the shorter side of the picture
    else:
        angle = camera.perspectiveAngle
        visible = 2 * direction.length * math.tan(angle / 2)
    viewport = apper.AppObjects().app.activeViewport
    field_width = visible * width / min(width, height)
    field = field_width * min(viewport.width, viewport.height) / viewport.width
    direction.normalize()
    direction.scaleBy(field / 2 / math.tan(angle / 2))
    eye = camera.target.copy()
    eye.translateBy(direction)

    result = adsk.core.Camera.create()
    result.cameraType = adsk.core.CameraTypes.PerspectiveCameraType
    result.target = camera.target
    result.eye = eye
    result.upVector = camera.upVector
    result.perspectiveAngle = angle
    return result


class Renderer:
    """Local renderings of named views. Restores the render settings of the design afterwards."""

    _SETTINGS = ('aspectRatio', 'resolutionWidth', 'resolutionHeight', 'renderQuality', 'isBackgroundTransparent')

    def __init__(self, width: int, height: int, quality: int, transparent: bool):
        # Rendering can overwrite the cameras of named views, so remember them and put them back
        self._cameras = [(view, view.camera) for view in all_views()]
        self.cameras = {view.name: render_camera(camera, width, height) for view, camera in self._cameras}
        self._rendering = apper.AppObjects().design.renderManager.rendering
        self._before = {name: getattr(self._rendering, name) for name in self._SETTINGS}
        self._resolution = self._rendering.resolution
        self._rendering.aspectRatio = adsk.fusion.RenderAspectRatios.CustomRenderAspectRatio
        self._rendering.resolutionWidth = width
        self._rendering.resolutionHeight = height
        self._rendering.renderQuality = quality
        self._rendering.isBackgroundTransparent = transparent

    def render(self, view_name: str, file_name: str):
        # Fusion sometimes drops the render job while it is being polled. Only that is retried: after a timeout
        # the old job may still be running, and other failures would just come back.
        for attempt in range(1, 4):
            try:
                return self._render(view_name, file_name)
            except RuntimeError as error:
                if attempt == 3 or "render job doesn't exist" not in str(error):
                    raise
                adsk.core.Application.get().log(f'Render job of "{view_name}" was lost, attempt {attempt + 1} of 3')

    def _render(self, view_name: str, file_name: str):
        Path(file_name).unlink(missing_ok=True)  # so an old picture cannot pass for the new one
        future = self._rendering.startLocalRender(file_name, self.cameras[view_name])
        running = (adsk.fusion.LocalRenderStates.QueuedLocalRenderState,
                   adsk.fusion.LocalRenderStates.ProcessingLocalRenderState)
        deadline = time.time() + RENDER_TIMEOUT
        while future.renderState in running:
            if time.time() > deadline:
                raise RuntimeError(f'Rendering not finished after {RENDER_TIMEOUT} s: {file_name}')
            adsk.doEvents()
            time.sleep(0.2)
        if future.renderState != adsk.fusion.LocalRenderStates.FinishedLocalRenderState or not Path(file_name).exists():
            raise RuntimeError(f'Rendering failed: {file_name}')

    def restore(self):
        for view, camera in self._cameras:
            now = view.camera
            if (now.cameraType, now.viewExtents, _distance(now)) != (
                    camera.cameraType, camera.viewExtents, _distance(camera)):
                set_camera(view, camera)
        rendering, before = self._rendering, self._before
        rendering.renderQuality = before['renderQuality']
        rendering.isBackgroundTransparent = before['isBackgroundTransparent']
        rendering.aspectRatio = before['aspectRatio']
        if before['aspectRatio'] == adsk.fusion.RenderAspectRatios.CustomRenderAspectRatio:
            rendering.resolutionWidth = before['resolutionWidth']
            rendering.resolutionHeight = before['resolutionHeight']
        else:
            rendering.resolution = self._resolution
