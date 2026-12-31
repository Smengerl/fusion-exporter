import adsk.core
import adsk.fusion
from collections import namedtuple
from pathlib import Path
from typing import Callable, Optional, List, Set

from .. import config
from ..apper import apper
from . import named_views
from . import slicing
from .print_orientation import orient_stl
from .visualization import ViewSettings, ViewState, DEFAULT_MODE


def check_folder_validity(path: Path) -> Optional[str]:
    """Ensure path exists (or can be created) and is writable.

    Returns None on success, otherwise an error message string.
    """
    try:
        path.resolve(strict=False)
    except Exception as e:
        return f"Invalid path: {e}"

    if path.exists():
        if path.is_file():
            return "A file with this name already exists."
        if not path.is_dir():
            return "Path exists but is not a directory."
    else:
        try:
            path.mkdir(parents=True)
        except Exception as e:
            return f"Could not create directory: {e}"

    try:
        testfile = path / ".deleteme.tmp"
        with open(testfile, "w") as f:
            f.write("test")
        testfile.unlink()
    except Exception as e:
        return f"Directory is not writable: {e}"

    return None


def set_occurrence_recursive(occurrence: adsk.fusion.Occurrence, predicate: Callable[[adsk.fusion.Occurrence], bool]):
    """Set visibility for an occurrence and all children based on predicate."""
    occurrence.component.isJointsFolderLightBulbOn = False
    occurrence.component.isOriginFolderLightBulbOn = False
    occurrence.component.isSketchFolderLightBulbOn = False
    occurrence.component.isBodiesFolderLightBulbOn = True
    occurrence.component.isConstructionFolderLightBulbOn = True

    occurrence.isLightBulbOn = bool(predicate(occurrence))

    children = occurrence.childOccurrences
    for i in range(children.count):
        child = children.item(i)
        set_occurrence_recursive(child, predicate)

def is_parent_of(potential_parent: adsk.fusion.Occurrence, occurrence: adsk.fusion.Occurrence) -> bool:
    if (occurrence == potential_parent):
        return True
    else:
        children = potential_parent.childOccurrences
        for i in range(children.count):
            child = children.item(i)
            if is_parent_of(child, occurrence):
                return True
    return False



def sanitize_filename(name: str, replacement: str = '_') -> str:
    """Return a filesystem-safe filename by replacing unsafe characters.

    This is a conservative sanitizer: it replaces characters that are invalid
    in common filesystems and strips control characters. It also trims
    whitespace from ends. Keeps file extensions if present (caller should
    include extension separately).
    """
    # Keep only a whitelist of safe characters plus dot and dash
    import re
    name = name.strip()
    # Replace path separators and control characters
    name = re.sub(r'[\\/\x00-\x1f]', replacement, name)
    # Replace other unsafe chars
    name = re.sub(r'[:\*\?"<>\|]', replacement, name)
    # Collapse multiple replacements
    name = re.sub(re.escape(replacement) + r'+', replacement, name)
    # Trim leading/trailing dots or spaces
    name = name.strip(' .')
    if len(name) == 0:
        return 'unnamed'
    return name


def export_stl_to_file(file_name: str, occ: adsk.fusion.Occurrence):
    """Export the given occurrence to an STL file.
    """
    ao = apper.AppObjects()

    root = ao.design.rootComponent
    occs = root.occurrences
    for i in range(occs.count):
        other = occs.item(i)
        set_occurrence_recursive(other, lambda o: is_parent_of(o, occ)) # Make the current occurence and all its parents visible

    export_mgr = ao.design.exportManager
    opts = export_mgr.createSTLExportOptions(occ, file_name)
    export_mgr.execute(opts)


# A planar face marked with this attribute lies on the print bed (see SetPrintFaceCommand)
PRINT_FACE_GROUP = 'AutoExporter'
PRINT_FACE_NAME = 'printBed'
# A part (root body, or component) with this attribute is not printed. Everything else is.
NO_PRINT_NAME = 'noPrint'


def component_key(component: adsk.fusion.Component) -> str:
    """Tells components apart. Component.id alone does not: linked designs can share it (copies, standard parts)."""
    design = component.parentDesign
    if design == apper.AppObjects().design:
        return component.id
    return f'{design.parentDocument.dataFile.versionId}/{component.id}'


def part_key(body_or_component) -> tuple:
    """The key of a part in part_names() and excluded_parts()."""
    body = adsk.fusion.BRepBody.cast(body_or_component)
    return ('body', body.name) if body else ('component', component_key(body_or_component))


def excluded_parts() -> set:
    keys = set()
    for attribute in apper.AppObjects().design.findAttributes(PRINT_FACE_GROUP, NO_PRINT_NAME):
        parent = adsk.fusion.BRepBody.cast(attribute.parent) or adsk.fusion.Component.cast(attribute.parent)
        if parent:  # None if the body or component no longer exists
            keys.add(part_key(parent))
    return keys


# Slicer settings and print notes of a part (see slicing.py), stored like the no print mark
SLICING_NAME = 'slicing'


def all_slicing() -> dict:
    """Stored settings and notes by part_key(). Parts without any are not in it."""
    found = {}
    for attribute in apper.AppObjects().design.findAttributes(PRINT_FACE_GROUP, SLICING_NAME):
        parent = adsk.fusion.BRepBody.cast(attribute.parent) or adsk.fusion.Component.cast(attribute.parent)
        data = slicing.load(attribute.value) if parent else {}
        if data:
            found[part_key(parent)] = data
    return found


def print_face(occ: adsk.fusion.Occurrence):
    """The marked print bed face of this component (in assembly context), or None."""
    for attribute in apper.AppObjects().design.findAttributes(PRINT_FACE_GROUP, PRINT_FACE_NAME):
        face = adsk.fusion.BRepFace.cast(attribute.parent)  # None if the face no longer exists
        if face and component_key(face.body.parentComponent) == component_key(occ.component):
            return face.createForAssemblyContext(occ)
    return None


def face_normal(face, in_component: bool = False):
    """Outward normal of a face, or None. In assembly coordinates, or in those of its component."""
    if face and in_component:
        face = face.nativeObject or face  # None for a face that is not seen from an assembly
    if face:
        ok, normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
        if ok:
            return (normal.x, normal.y, normal.z)
    return None


def root_print_faces() -> dict:
    """Marked print bed faces of bodies in the root component, by body name."""
    design = apper.AppObjects().design
    marked = {}
    for attribute in design.findAttributes(PRINT_FACE_GROUP, PRINT_FACE_NAME):
        face = adsk.fusion.BRepFace.cast(attribute.parent)
        if face and face.body.parentComponent.id == design.rootComponent.id:
            marked[face.body.name] = face
    return marked


# One STL / picture: either a component (occ) or a body of the root component (body).
Part = namedtuple('Part', 'name face occ body printable')


def part_names() -> dict:
    """File name of every part of the design, by part_key().

    Assigned over all parts, so a part keeps its name whatever is selected.
    """
    root = apper.AppObjects().design.rootComponent
    found = [(('body', body.name), body.name) for body in root.bRepBodies]
    found += [(part_key(occ.component), occ.component.name)
              for occ in root.allOccurrences if is_exportable_component(occ)]
    names, used = {}, set()
    for key, name in found:
        if key in names:  # a further occurrence of the same component
            continue
        name = sanitize_filename(name)
        stem, number = name, 1
        while name.lower() in used:  # a body and a component of the same name must not share a file
            number += 1
            name = f'{stem}_{number}'
        used.add(name.lower())
        names[key] = name
    return names


def is_linked(occ: adsk.fusion.Occurrence) -> bool:
    """Inserted from another design (library screw and the like), or part of such a component.

    Linked components show up in assembly pictures, but are only exported as parts if picked by hand.
    """
    while occ:
        if occ.isReferencedComponent:
            return True
        occ = occ.assemblyContext
    return False


def collect_parts(entities):
    """Sort the selection into parts to export, assemblies to take a picture of and a number of skipped items."""
    marked = root_print_faces()
    parts, assemblies, skipped = [], [], 0
    seen = set()
    names = part_names()
    excluded = excluded_parts()

    for entity in entities:
        if adsk.fusion.Component.cast(entity):
            continue  # Fusion puts the active root component into the selection on its own
        body = adsk.fusion.BRepBody.cast(entity)
        if body and not body.assemblyContext:
            if body.entityToken not in seen:
                seen.add(body.entityToken)
                parts.append(Part(names[part_key(body)], marked.get(body.name), None, body, part_key(body) not in excluded))
            continue
        occ = body.assemblyContext if body else adsk.fusion.Occurrence.cast(entity)
        if not occ or component_key(occ.component) in seen:
            skipped += 1
            continue
        seen.add(component_key(occ.component))
        if is_exportable_component(occ):
            key = part_key(occ.component)
            parts.append(Part(names[key], print_face(occ), occ, None, key not in excluded))
        elif is_zsb(occ):
            assemblies.append(occ)
        else:
            skipped += 1
    return parts, assemblies, skipped


def visible_entities() -> list:
    """Everything that is visible and to be printed: root bodies and occurrences at any depth."""
    root = apper.AppObjects().design.rootComponent
    excluded = excluded_parts()
    entities = [body for body in root.bRepBodies if body.isVisible and part_key(body) not in excluded]
    entities += [occ for occ in root.allOccurrences
                 if occ.isVisible and not is_linked(occ)
                 and not (is_exportable_component(occ) and part_key(occ.component) in excluded)]
    return entities


def printable_entities(marked_only: bool = False) -> list:
    """Every part to be printed, hidden or not, plus the assemblies above it (for their pictures).

    With `marked_only` just the parts that have a print bed face.
    """
    root = apper.AppObjects().design.rootComponent
    marked, excluded = root_print_faces(), excluded_parts()
    entities = [body for body in root.bRepBodies
                if part_key(body) not in excluded and (not marked_only or body.name in marked)]
    assemblies, seen = {}, set()
    for occ in root.allOccurrences:
        if is_linked(occ):
            continue
        key = component_key(occ.component)
        if key in seen or not is_exportable_component(occ):
            continue
        if part_key(occ.component) in excluded or (marked_only and not print_face(occ)):
            continue
        seen.add(key)
        entities.append(occ)
        parent = occ.assemblyContext
        while parent:
            if not is_exportable_component(parent):
                assemblies[parent.fullPathName] = parent
            parent = parent.assemblyContext
    return entities + list(assemblies.values())


def export_body_stl_to_file(file_name: str, body: adsk.fusion.BRepBody):
    """Export one body of the root component. Fusion writes no file for hidden bodies, so show it."""
    design = apper.AppObjects().design
    root = design.rootComponent
    visible, folder = body.isLightBulbOn, root.isBodiesFolderLightBulbOn
    body.isLightBulbOn = root.isBodiesFolderLightBulbOn = True
    try:
        design.exportManager.execute(design.exportManager.createSTLExportOptions(body, file_name))
    finally:
        body.isLightBulbOn, root.isBodiesFolderLightBulbOn = visible, folder


def export_full_assembly_image(file_name: str, width: int, height: int, view: ViewSettings, included: Set[str]):
    """Export a viewport snapshot of the root to an PNG file.
    """
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport

    root = ao.design.rootComponent
    root.isJointsFolderLightBulbOn = False
    root.isOriginFolderLightBulbOn = False
    root.isSketchFolderLightBulbOn = False
    root.isBodiesFolderLightBulbOn = True
    root.isConstructionFolderLightBulbOn = False
    
    occs = root.occurrences
    for i in range(occs.count):
        other = occs.item(i)
        set_occurrence_recursive(other, lambda o: o.entityToken in included) # Only what takes part in the export
    
    view.apply(viewport)
    view.save_image(viewport, file_name, width, height)


def export_png_to_file(file_name: str, occ: adsk.fusion.Occurrence, width: int, height: int, view: ViewSettings,
                       bed_normal=None):
    """Export a viewport snapshot of the given occurrence to an PNG file.
    """
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport

    root = ao.design.rootComponent
    root.isJointsFolderLightBulbOn = False
    root.isOriginFolderLightBulbOn = False
    root.isSketchFolderLightBulbOn = False
    root.isBodiesFolderLightBulbOn = False
    root.isConstructionFolderLightBulbOn = False

    occs = root.occurrences
    for i in range(occs.count):
        other = occs.item(i)
        set_occurrence_recursive(other, lambda o: is_parent_of(o, occ)) # Make the current occurence and all its parents visible

    set_occurrence_recursive(occ, lambda o: True) # Ensure all children of occurence are also visible

    view.apply(viewport, bed_normal)
    view.save_image(viewport, file_name, width, height)


def export_body_png_to_file(file_name: str, body: adsk.fusion.BRepBody, width: int, height: int,
                            view: ViewSettings, bed_normal=None):
    """Export a viewport snapshot of one body of the root component to an PNG file.
    """
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport

    root = ao.design.rootComponent
    root.isJointsFolderLightBulbOn = False
    root.isOriginFolderLightBulbOn = False
    root.isSketchFolderLightBulbOn = False
    root.isBodiesFolderLightBulbOn = True
    root.isConstructionFolderLightBulbOn = False

    occs = root.occurrences
    for i in range(occs.count):
        set_occurrence_recursive(occs.item(i), lambda o: False) # Hide all components
    for other in root.bRepBodies:
        other.isLightBulbOn = other == body  # restored by ViewState after the export

    view.apply(viewport, bed_normal)
    view.save_image(viewport, file_name, width, height)


def is_zsb(occ: adsk.fusion.Occurrence) -> bool:
    return occ.childOccurrences.count > 0

def is_exportable_component(occ: adsk.fusion.Occurrence) -> bool:
    return occ.component.bRepBodies.count > 0


def leave_other_workspace(ao):
    """Go back to the design. In the Animation workspace the pictures would show the storyboard, not the design."""
    def in_design():
        product = ao.app.activeProduct
        return product is not None and product.productType == 'DesignProductType'

    if in_design():
        return
    workspace = ao.ui.workspaces.itemById('FusionSolidEnvironment')
    if workspace:
        workspace.activate()
        adsk.doEvents()
    if not in_design():
        raise RuntimeError('Switch to the workspace "Design" and export again')


def export_components(components: List[adsk.fusion.Occurrence], 
                      export_stl: bool, stl_path: Path,
                      export_zsb: bool, zsb_path: Path, 
                      full_zsb_export: bool, full_zsb_name: str,
                      export_png: bool, png_path: Path, 
                      width: int, height: int,
                      visualization_mode: str = DEFAULT_MODE,
                      zoom_to_fit_each: bool = True,
                      transparent_background: bool = False,
                      only: Optional[Set[str]] = None,
                      show_progress: bool = True,
                      orient: bool = True,
                      render: Optional[dict] = None) -> dict:
    """Export the selection and return a report. No dialogs apart from the optional progress bar.

    With `only` (part names) every other part and all assembly pictures of the selection are left out.
    Without `orient` the print bed faces are ignored: STL and pictures stay in assembly position.
    With `render` (path, width, height, quality, transparent) every named view is rendered.
    """
    ao = apper.AppObjects()
    leave_other_workspace(ao)
    viewport = ao.app.activeViewport
    state = ViewState(viewport, ao.design.rootComponent)  # restored when the export is done
    hidden = named_views.hidden_now() if render else None  # before the export changes any visibility
    try:
        report = _export_components(ao, ViewSettings(visualization_mode, zoom_to_fit_each, transparent_background),
                           components,
                           export_stl, stl_path, export_zsb, zsb_path, full_zsb_export, full_zsb_name,
                           export_png, png_path, width, height, only, show_progress, orient)
        report.update(render_views(render, hidden, show_progress) if render else {'rendering': []})
        return report
    finally:
        state.restore()


def render_views(render: dict, current: set, show_progress: bool) -> dict:
    """One rendering per named view. A view without stored visibility shows what was visible before (`current`)."""
    views = named_views.all_views()
    files, as_current, used = [], [], set()
    if not views:
        return {'rendering': files}
    ao = apper.AppObjects()
    stored = named_views.stored_visibility()

    dlg = None
    if show_progress:
        dlg = ao.ui.createProgressDialog()
        dlg.cancelButtonText = 'Cancel'
        dlg.isCancelButtonShown = True
        dlg.show('Rendering', 'Named view %v of %m', 0, len(views), 0)

    root = ao.design.rootComponent
    root.isJointsFolderLightBulbOn = root.isOriginFolderLightBulbOn = False
    root.isSketchFolderLightBulbOn = root.isConstructionFolderLightBulbOn = False
    renderer = named_views.Renderer(render['width'], render['height'], render['quality'], render['transparent'])
    try:
        for view in views:
            if dlg:
                if dlg.wasCancelled:
                    break
                dlg.progressValue += 1
                adsk.doEvents()
            stem = name = sanitize_filename(view.name)
            number = 1
            while name.lower() in used:
                number += 1
                name = f'{stem}_{number}'
            used.add(name.lower())
            if view.name not in stored:
                as_current.append(view.name)
            named_views.apply_visibility(stored.get(view.name, current))
            out = str((render['path'] / f'{name}.png').resolve())
            renderer.render(view.name, out)
            files.append(out)
    finally:
        renderer.restore()
        if dlg:
            dlg.hide()
    return {'rendering': files, 'views_without_visibility': as_current}


def collect_included_occurrences(root: adsk.fusion.Component) -> Set[str]:
    """Entity tokens of all occurrences that make up the "full assembly" of the export.

    Occurrences that are hidden in Fusion are left out together with everything below them. Must be called before the export changes any visibility.
    """
    included: Set[str] = set()

    def walk(occurrences):
        for i in range(occurrences.count):
            occ = occurrences.item(i)
            if not occ.isLightBulbOn:
                continue
            included.add(occ.entityToken)
            walk(occ.childOccurrences)

    walk(root.occurrences)
    return included


def show_everything(root: adsk.fusion.Component, included: Set[str]):
    """Make the full assembly (only the included occurrences) visible."""
    root.isJointsFolderLightBulbOn = False
    root.isOriginFolderLightBulbOn = False
    root.isSketchFolderLightBulbOn = False
    root.isBodiesFolderLightBulbOn = True
    root.isConstructionFolderLightBulbOn = False
    for i in range(root.occurrences.count):
        set_occurrence_recursive(root.occurrences.item(i), lambda o: o.entityToken in included)


def _export_components(ao, view: ViewSettings, components: list,
                       export_stl: bool, stl_path: Path,
                       export_zsb: bool, zsb_path: Path,
                       full_zsb_export: bool, full_zsb_name: str,
                       export_png: bool, png_path: Path,
                       width: int, height: int,
                       only: Optional[Set[str]], show_progress: bool, orient: bool) -> dict:

    root = ao.design.rootComponent
    parts, assemblies, skipped = collect_parts(components)
    if only is not None:
        parts, assemblies, skipped = [p for p in parts if p.name in only], [], 0
    total = len(parts) + len(assemblies)

    dlg = None
    if show_progress:
        dlg = ao.ui.createProgressDialog()
        dlg.cancelButtonText = 'Cancel'
        dlg.isBackgroundTranslucent = False
        dlg.isCancelButtonShown = True
        dlg.show('Exporting', '%p% (%v of %m exported)', 0, max(total, 1), 1)

    ao.ui.activeSelections.clear() # Make sure no components are selected
    ao.design.activateRootComponent() # Ensure root component is active = no component is selected and hence blue

    zsb_files, stl_files, png_files = [], [], []
    stl_turned = 0
    without_print_face = []

    included = collect_included_occurrences(root)

    if not view.zoom_to_fit_each and (export_png or export_zsb or full_zsb_export):
        # One zoom level for all pictures: fit once on the whole assembly (=> true scale between pictures)
        show_everything(root, included)
        view.lock_scale(ao.app.activeViewport)

    # Export full ZSB if requested
    if full_zsb_export:
        full_zsb = str((zsb_path / f"{full_zsb_name}.png").resolve())
        export_full_assembly_image(full_zsb, width, height, view, included)
        zsb_files.append(full_zsb)

    # Export each part to STL and PNG, turned onto its print bed face if it has one
    for part in parts:
        if dlg:
            if dlg.wasCancelled:
                break
            dlg.progressValue += 1
        normal = face_normal(part.face) if orient else None
        if orient and not normal and (export_stl or export_png):
            without_print_face.append(part.name)

        if export_stl:
            out_stl = str((stl_path / f"{part.name}.stl").resolve())
            if part.body:
                export_body_stl_to_file(out_stl, part.body)
            else:
                export_stl_to_file(out_stl, part.occ)
            stl_files.append(out_stl)
            if normal:
                # Fusion writes the STL in the coordinates of the component, however the part is placed
                orient_stl(Path(out_stl), Path(out_stl), face_normal(part.face, in_component=True))
                stl_turned += 1

        if export_png:
            out_png = str((png_path / f"{part.name}.png").resolve())
            if part.body:
                export_body_png_to_file(out_png, part.body, width, height, view, normal)
            else:
                export_png_to_file(out_png, part.occ, width, height, view, normal)
            png_files.append(out_png)

    # Assemblies WITHOUT own bodies -> export only as ZSB PNG
    for occ in assemblies:
        if dlg:
            if dlg.wasCancelled:
                break
            dlg.progressValue += 1
        if export_zsb:
            out_zsb = str((zsb_path / f"{sanitize_filename(occ.component.name)}.png").resolve())
            export_png_to_file(out_zsb, occ, width, height, view)
            zsb_files.append(out_zsb)

    if dlg:
        dlg.hide()
    return {
        'selected': len(parts) + len(assemblies) + skipped,
        'skipped': skipped,
        'stl': stl_files,
        'png': png_files,
        'zsb': zsb_files,
        'turned': stl_turned,
        'oriented': orient,
        'without_print_face': without_print_face,
    }


def report_text(report: dict) -> str:
    text = (f"Export finished.\n{report['selected']} items selected of which {report['skipped']} were skipped.\n\n"
            f"{len(report['stl'])} STL exported.\n{len(report['zsb'])} ZSB exported.\n{len(report['png'])} PNG exported.")
    if report['rendering']:
        text += f"\n{len(report['rendering'])} named views rendered."
    if report['without_print_face']:
        text += f"\nWARNING, no print bed face: {', '.join(report['without_print_face'])}"
    if report['stl'] and not report['oriented']:
        text += "\n\nSTL kept in assembly position."
    elif report['stl']:
        text += f"\n\n{report['turned']} of {len(report['stl'])} STL turned to print orientation."
    return text
