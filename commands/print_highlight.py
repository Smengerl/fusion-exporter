"""Show the print bed faces in the model while the export dialog is open.

Custom graphics only: nothing in the design is changed. Graphics drawn in the command's preview
event are removed by Fusion before the next preview and when the dialog closes.
"""
import adsk.core
import adsk.fusion

from ..apper import apper

BED_FACE_COLOR = (0, 200, 60)
MISSING_COLOR = (255, 120, 0)


def draw(parts):
    """Bed faces green (shining through the part), parts without one orange."""
    group = apper.AppObjects().design.rootComponent.customGraphicsGroups.add()
    copies = adsk.fusion.TemporaryBRepManager.get()
    for _, face, bodies in parts:
        if not any(body.isVisible for body in bodies):
            continue
        if face:
            color = adsk.core.Color.create(*BED_FACE_COLOR, 255)
            graphic = group.addBRepBody(copies.copy(face))
            graphic.color = adsk.fusion.CustomGraphicsShowThroughColorEffect.create(color, 0.9)
            graphic.depthPriority = 2
        else:
            color = adsk.core.Color.create(*MISSING_COLOR, 255)
            for body in bodies:
                if body.isVisible:
                    graphic = group.addBRepBody(copies.copy(body))
                    # a plain colour effect is hidden by the model itself (same depth)
                    graphic.color = adsk.fusion.CustomGraphicsShowThroughColorEffect.create(color, 0.7)
                    graphic.depthPriority = 1
