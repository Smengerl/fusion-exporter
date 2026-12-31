"""Everything the add-in can do, without any dialog. Used by fusion_export.py (command line).

All functions work on the active design, take and return plain JSON values and raise on errors.
"""
import re
from pathlib import Path

import adsk.core
import adsk.fusion

from . import config
from .apper import apper
from .commands import SetPrintFaceCommand as marks
from .commands import export_helpers, named_views, slicing, visualization

DIRECTIONS = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0), '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}


def _design():
    design = apper.AppObjects().design
    if not design:
        raise RuntimeError('No Fusion design is active')
    return design


def _entities(linked: bool) -> list:
    root = _design().rootComponent
    return list(root.bRepBodies) + [occ for occ in root.allOccurrences if linked or not export_helpers.is_linked(occ)]


def _all_parts(linked: bool = False) -> list:
    """All parts of the design, hidden ones too."""
    return export_helpers.collect_parts(_entities(linked))[0]


def _part(name: str):
    parts = _all_parts(linked=True)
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


def parts(faces: int = 0) -> dict:
    """The parts with their print bed face, optionally with the `faces` largest planar faces of each."""
    result = []
    for part in _all_parts():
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


def _bom_name(name: str) -> str:
    """Copies and mirrored imports count as the same part: "_Bearing (1)(Mirror)" is "Bearing"."""
    return re.sub(r'(\s*\((\d+|Mirror|Spiegeln)\))+$', '', name).lstrip('_')


MAX_SIZED_BODIES = 4  # more bodies: electronics and the like, their single sizes are of no use


def _sizes(component) -> list:
    """Length, width and height in mm of each body, longest side first, along the axes of the component."""
    if component.bRepBodies.count > MAX_SIZED_BODIES:
        return []
    sizes = []
    for body in component.bRepBodies:
        box = body.boundingBox
        sides = (high - low for low, high in zip(box.minPoint.asArray(), box.maxPoint.asArray()))
        sizes.append(sorted((round(side * 10, 1) for side in sides), reverse=True))
    return sorted(sizes, reverse=True)


def bom(assembly: str = None) -> dict:
    """What the model, or one assembly of it, consists of. Hidden components count too.

    printed: parts to print (names starting with "_" are not printed), hardware: linked components such as
    library screws, other: everything else, e.g. modelled electronics. An assembly of STEP imports is one part.
    `sizes` in other: the bodies of a part in mm, for rods and other parts that are cut to length.
    """
    design = _design()
    root = design.rootComponent
    tops, bodies = list(root.occurrences), list(root.bRepBodies)
    if assembly:
        found = [o for o in root.allOccurrences if assembly in (o.name, o.component.name)]
        if not found:
            raise ValueError(f'No assembly named "{assembly}". '
                             f'Top level: {", ".join(o.component.name for o in tops)}')
        tops, bodies = found[:1], []  # one unit, even if the assembly is used several times

    names, excluded = export_helpers.part_names(), export_helpers.excluded_parts()
    found = {'printed': {}, 'hardware': {}, 'other': {}}

    def count(kind, name):
        found[kind].setdefault(name, {'name': name, 'qty': 0})['qty'] += 1

    for body in bodies:
        key = export_helpers.part_key(body)
        if key not in excluded and not body.name.startswith('_'):
            count('printed', names[key])
        else:
            count('other', _bom_name(body.name))

    pending = tops
    while pending:
        occ = pending.pop()
        component, children = occ.component, list(occ.childOccurrences)
        if any(c.component.name.lower().endswith(('.stp', '.step')) for c in children):
            count('other', _bom_name(component.name))
            continue
        pending += children
        if not component.bRepBodies.count:
            continue
        key = export_helpers.part_key(component)
        if export_helpers.is_linked(occ):
            count('hardware', _bom_name(component.name))
        elif key not in excluded and not component.name.startswith('_'):
            count('printed', names[key])
        else:
            name = _bom_name(component.name)
            count('other', name)
            sizes = _sizes(component)
            if sizes:
                found['other'][name]['sizes'] = sizes

    result = {'document': apper.AppObjects().app.activeDocument.name, 'assembly': assembly}
    result.update({kind: sorted(entries.values(), key=lambda e: e['name']) for kind, entries in found.items()})
    stored = export_helpers.all_slicing()
    for key, data in stored.items():
        entry = found['printed'].get(names.get(key))
        if entry:
            entry['slicing'] = data
    result['assemblies'] = [o.component.name for o in root.occurrences if o.childOccurrences.count]
    return result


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
    linked = [part.name for part in found if export_helpers.is_linked(part.occ)]
    if linked:
        raise ValueError(f'Linked components cannot be switched: {", ".join(linked)}')
    marks.set_printable([part.body or part.occ.component for part in found], printable)
    return {'printed' if printable else 'not_printed': names}


def slicer_settings(part: str, changes: dict = None, clear: bool = False) -> dict:
    """Show, or change, the slicer settings and print notes of a part."""
    found = _part(part)
    if found.occ and export_helpers.is_linked(found.occ):
        raise ValueError(f'Linked components cannot carry slicer settings: {part}')
    target = found.body or found.occ.component
    if changes or clear:
        data = marks.set_slicing([target], changes or {}, clear)[0]
    else:
        data = export_helpers.all_slicing().get(export_helpers.part_key(target), {})
    return {'part': part, 'slicing': data}


def views() -> dict:
    """The named views with what each one hides (None: nothing stored, rendered with the current visibility)."""
    _design()
    stored = named_views.stored_visibility()
    return {'document': apper.AppObjects().app.activeDocument.name,
            'views': [{'name': view.name, 'hidden': sorted(stored[view.name]) if view.name in stored else None}
                      for view in named_views.all_views()]}


def view(name: str, keep: bool = False, hide: list = (), show: list = ()) -> dict:
    """Define or update a named view from what is on screen."""
    _design()
    return named_views.save_view(name, keep, hide, show)


def save(description: str = 'AutoExporter') -> dict:
    document = apper.AppObjects().app.activeDocument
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
           zoom_to_fit: bool = True, transparent: bool = False, orient: bool = True,
           render: bool = True,
           render_dir: str = config.RENDER_SUB_PATH_DEFAULT_VALUE,
           render_width: int = config.RENDER_WIDTH_DEFAULT_VALUE,
           render_height: int = config.RENDER_HEIGHT_DEFAULT_VALUE,
           render_quality: int = config.RENDER_QUALITY_DEFAULT_VALUE,
           render_transparent: bool = config.RENDER_TRANSPARENT_DEFAULT_VALUE,
           parts_list: str = None) -> dict:
    """Export every part to be printed (default), only those with a bed face ('marked') or the visible ones.

    `only` names exactly the parts to export, whether they are printed or not.
    """
    _design()
    render = render and not only and bool(named_views.all_views())
    if parts_list:
        slicing.check_parts_list(parts_list)
    if not (stl or png or zsb or full or render):
        raise ValueError('Nothing to export: STL files, pictures and renderings are switched off')
    if render:
        low, high = config.RENDER_MIN_SIZE, config.RENDER_MAX_SIZE
        if not all(low <= size <= high for size in (render_width, render_height)):
            raise ValueError(f'Width and height of renderings must be between {low} and {high}')
        if not 25 <= render_quality <= 100:
            raise ValueError('The render quality must be between 25 and 100')
    if not all(100 <= size <= config.IMAGE_MAX_SIZE for size in (width, height)):
        raise ValueError(f'Width and height must be between 100 and {config.IMAGE_MAX_SIZE}')
    for label, wanted, value in (('STL folder', stl, stl_dir), ('picture folder', png, png_dir),
                                 ('assembly folder', zsb or full, zsb_dir), ('full assembly name', full, full_name),
                                 ('rendering folder', render, render_dir)):
        if wanted and not value.strip():
            raise ValueError(f'The {label} must not be empty')
    if only:
        for name in only:
            _part(name)  # fail on a typo instead of silently exporting less
        entities = _entities(linked=True)  # naming a linked component is picking it by hand
        zsb, full = False, False
    elif select == 'visible':
        entities = export_helpers.visible_entities()
        if not entities and not full:
            raise ValueError('No visible part is to be printed')
    else:
        entities = export_helpers.printable_entities(marked_only=select == 'marked')
        if not entities:
            raise ValueError('No part has a print bed face.' if select == 'marked'
                             else 'No part is to be printed.')

    base = Path(out)
    if not base.is_absolute():
        raise ValueError(f'The export folder must be an absolute path: {out}')
    paths = {}
    for key, wanted, sub in (('stl', stl, stl_dir), ('png', png, png_dir), ('zsb', zsb or full, zsb_dir),
                             ('render', render, render_dir)):
        paths[key] = base / sub.lstrip('/') if wanted else base
        if wanted:
            error = export_helpers.check_folder_validity(paths[key])
            if error:
                raise ValueError(f'{paths[key]}: {error}')

    report = export_helpers.export_components(
        entities,
        stl, paths['stl'], zsb, paths['zsb'], full, full_name, png, paths['png'],
        width, height, visualization.normalize_mode(visual), zoom_to_fit, transparent,
        only=set(only) if only else None, show_progress=False, orient=orient,
        render={'path': paths['render'], 'width': render_width, 'height': render_height,
                'quality': render_quality, 'transparent': render_transparent} if render else None)
    if parts_list:
        slicing.write_parts_list(parts_list, bom()['printed'])
        report['parts_list'] = parts_list
    report['document'] = apper.AppObjects().app.activeDocument.name
    return report
