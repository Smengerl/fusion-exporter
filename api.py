"""Everything the add-in can do, without any dialog. Used by fusion_export.py (command line).

All functions work on the active design, take and return plain JSON values and raise on errors.
"""
import sys
import time
from pathlib import Path

import adsk.core
import adsk.fusion

from . import config
from .apper import apper
from .commands import SetPrintFaceCommand as marks
from .commands import export_helpers, visualization

DIRECTIONS = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0), '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}


def _design():
    design = apper.AppObjects().design
    if not design:
        raise RuntimeError('No Fusion design is active')
    return design


def _all_parts(include_referenced: bool) -> list:
    """All parts of the design, hidden ones too."""
    root = _design().rootComponent
    entities = list(root.bRepBodies) + list(root.allOccurrences)
    return export_helpers.collect_parts(entities, include_referenced)[0]


def _part(name: str):
    parts = _all_parts(True)
    for part in parts:
        if part.name == name:
            return part
    raise ValueError(f'No part named "{name}". Parts: {", ".join(p.name for p in parts)}')


def _planar_faces(part) -> list:
    """Planar faces in assembly coordinates."""
    bodies = [part.body] if part.body else part.occ.bRepBodies
    return [face for body in bodies for face in body.faces
            if face.geometry.surfaceType == adsk.core.SurfaceTypes.PlaneSurfaceType]


def _face_info(face) -> dict:
    return {'token': face.entityToken,
            'area_mm2': round(face.area * 100, 1),
            'normal': [round(v, 3) + 0.0 for v in export_helpers.face_normal(face)]}


def parts(include_referenced: bool = False, faces: int = 0) -> dict:
    """The parts with their print bed face, optionally with the `faces` largest planar faces of each."""
    result = []
    for part in _all_parts(include_referenced):
        bodies = [part.body] if part.body else list(part.occ.bRepBodies)
        entry = {'name': part.name,
                 'print': part.printable,
                 'visible': any(body.isVisible for body in bodies),
                 'print_face': _face_info(part.face) if part.face else None}
        if faces:
            largest = sorted(_planar_faces(part), key=lambda f: f.area, reverse=True)[:faces]
            entry['faces'] = [_face_info(f) for f in largest]
        result.append(entry)
    return {'document': apper.AppObjects().app.activeDocument.name, 'parts': result}


def mark(part: str = None, down: str = None, face: str = None) -> dict:
    """Put a face on the print bed: by face token, or the outermost planar face of `part` pointing `down`."""
    design = _design()
    if face:
        found = design.findEntityByToken(face)
        chosen = adsk.fusion.BRepFace.cast(found[0]) if found else None
        if not chosen or chosen.geometry.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType:
            raise ValueError('The token is not a planar face of this design')
    else:
        direction = DIRECTIONS[down]
        candidates = []
        for f in _planar_faces(_part(part)):
            if sum(a * b for a, b in zip(export_helpers.face_normal(f), direction)) > 0.999:
                point = f.pointOnFace
                height = point.x * direction[0] + point.y * direction[1] + point.z * direction[2]
                candidates.append((round(height, 4), f.area, len(candidates), f))
        if not candidates:
            raise ValueError(f'"{part}" has no planar face pointing {down}')
        chosen = max(candidates)[3]
    info = _face_info(chosen)
    native = chosen.nativeObject or chosen
    linked = marks.linked_names({None: native})
    if linked:
        raise ValueError(f'Linked components cannot be marked: {linked}')
    name = marks.part_names({marks.part(native): native})
    marks.set_marks({marks.part(native): native})
    return {'marked': name, 'face': info}


def unmark(part: str) -> dict:
    found = _part(part)
    key = found.body.entityToken if found.body else export_helpers.component_key(found.occ.component)
    removed = marks.remove_marks({key: None})
    marks.update_selection_set()
    return {'removed': removed}


def set_printable(names: list, printable: bool) -> dict:
    """Include parts in the print or exclude them from it."""
    found = [_part(name) for name in names]  # fails on a typo before anything is changed
    linked = [part.name for part in found if part.occ and part.occ.isReferencedComponent]
    if linked:
        raise ValueError(f'Linked components cannot be switched: {", ".join(linked)}')
    marks.set_printable([part.body or part.occ.component for part in found], printable)
    return {'printed' if printable else 'not_printed': names}


def save(description: str = 'AutoExporter: print bed faces') -> dict:
    document = apper.AppObjects().app.activeDocument
    sys.autoexporter_silent_save = (document.name, time.time() + 120)  # no "Export on save" question
    if not document.save(description):
        raise RuntimeError('Fusion could not save the document')
    return {'saved': document.name}


def export(out: str, select: str = 'print', only: list = None,
           stl: bool = True, png: bool = True, zsb: bool = True, full: bool = True,
           stl_dir: str = config.STL_SUB_PATH_DEFAULT_VALUE,
           png_dir: str = config.PNG_SUB_PATH_DEFAULT_VALUE,
           zsb_dir: str = config.ZSB_SUB_PATH_DEFAULT_VALUE,
           full_name: str = config.EXPORT_FULL_ZSB_NAME_DEFAULT_VALUE,
           width: int = config.IMAGE_WIDTH_DEFAULT_VALUE,
           height: int = config.IMAGE_HEIGHT_DEFAULT_VALUE,
           visual: str = config.VISUALIZATION_MODE_DEFAULT_VALUE,
           zoom_to_fit: bool = True, transparent: bool = False, include_referenced: bool = False, orient: bool = True) -> dict:
    """Export every part to be printed (default), only those with a bed face ('marked') or the visible ones.

    `only` names exactly the parts to export, whether they are printed or not.
    """
    _design()
    if not (stl or png or zsb or full):
        raise ValueError('Nothing to export: STL files and all pictures are switched off')
    if not all(100 <= size <= config.IMAGE_MAX_SIZE for size in (width, height)):
        raise ValueError(f'Width and height must be between 100 and {config.IMAGE_MAX_SIZE}')
    for label, wanted, value in (('STL folder', stl, stl_dir), ('picture folder', png, png_dir),
                                 ('assembly folder', zsb or full, zsb_dir), ('full assembly name', full, full_name)):
        if wanted and not value.strip():
            raise ValueError(f'The {label} must not be empty')
    if only:
        for name in only:
            _part(name)  # fail on a typo instead of silently exporting less
        root = _design().rootComponent
        entities = list(root.bRepBodies) + list(root.allOccurrences)
        include_referenced, zsb, full = True, False, False
    elif select == 'visible':
        entities = export_helpers.visible_entities(include_referenced)
        if not entities and not full:
            raise ValueError('No visible part is to be printed')
    else:
        entities = export_helpers.printable_entities(include_referenced, marked_only=select == 'marked')
        if not entities:
            raise ValueError('No part has a print bed face.' if select == 'marked'
                             else 'No part is to be printed.')

    base = Path(out)
    if not base.is_absolute():
        raise ValueError(f'The export folder must be an absolute path: {out}')
    paths = {}
    for key, wanted, sub in (('stl', stl, stl_dir), ('png', png, png_dir), ('zsb', zsb or full, zsb_dir)):
        paths[key] = base / sub.lstrip('/') if wanted else base
        if wanted:
            error = export_helpers.check_folder_validity(paths[key])
            if error:
                raise ValueError(f'{paths[key]}: {error}')

    report = export_helpers.export_components(
        entities, include_referenced,
        stl, paths['stl'], zsb, paths['zsb'], full, full_name, png, paths['png'],
        width, height, visualization.normalize_mode(visual), zoom_to_fit, transparent,
        only=set(only) if only else None, show_progress=False, orient=orient)
    report['document'] = apper.AppObjects().app.activeDocument.name
    return report
