import adsk.core
import adsk.fusion
from pathlib import Path
from typing import Callable, Optional, List, Set

from ..apper import apper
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

    root = ao.root_comp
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


def print_face(occ: adsk.fusion.Occurrence):
    """The marked print bed face of this component (in assembly context), or None."""
    for attribute in apper.AppObjects().design.findAttributes(PRINT_FACE_GROUP, PRINT_FACE_NAME):
        face = adsk.fusion.BRepFace.cast(attribute.parent)  # None if the face no longer exists
        if face and face.body.parentComponent.id == occ.component.id:
            return face.createForAssemblyContext(occ)
    return None


def print_face_normal(occ: adsk.fusion.Occurrence):
    """Outward normal (assembly coordinates) of the marked print bed face of this component, or None."""
    face = print_face(occ)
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


def print_parts(components, include_referenced_components: bool, include_flagged_components: bool):
    """The parts an STL export would write, as (name, bed face or None, bodies)."""
    root = apper.AppObjects().design.rootComponent
    marked = root_print_faces()
    parts = [(body.name, marked.get(body.name), [body]) for body in root.bRepBodies]
    seen = set()
    for occ in components:
        if type(occ) != adsk.fusion.Occurrence:
            continue
        if occ.isReferencedComponent and not include_referenced_components:
            continue
        if occ.name.startswith('_') and not include_flagged_components:
            continue
        if occ.component.id in seen or not is_exportable_component(occ):
            continue
        seen.add(occ.component.id)
        parts.append((sanitize_filename(occ.component.name), print_face(occ), list(occ.bRepBodies)))
    return parts


def export_print_root_bodies(print_path: Path):
    """Bodies in the root component have no component STL: write one turned STL per marked body.

    Returns the number of files written and the names of the bodies without a mark."""
    design = apper.AppObjects().design
    root = design.rootComponent
    marked = root_print_faces()

    unmarked = [body.name for body in root.bRepBodies if body.name not in marked]
    for name in unmarked:  # an older copy would be outdated
        (print_path / f"{sanitize_filename(name)}.stl").unlink(missing_ok=True)

    written = 0
    for name, face in marked.items():
        ok, normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
        if not ok:
            continue
        print_path.mkdir(exist_ok=True)
        out = print_path / f"{sanitize_filename(name)}.stl"
        out.unlink(missing_ok=True)
        body = face.body
        visible, folder = body.isLightBulbOn, root.isBodiesFolderLightBulbOn
        body.isLightBulbOn = root.isBodiesFolderLightBulbOn = True  # Fusion writes no file for hidden bodies
        try:
            design.exportManager.execute(design.exportManager.createSTLExportOptions(body, str(out.resolve())))
        finally:
            body.isLightBulbOn, root.isBodiesFolderLightBulbOn = visible, folder
        orient_stl(out, out, (normal.x, normal.y, normal.z))
        written += 1
    return written, unmarked


def export_full_assembly_image(file_name: str, width: int, height: int, view: ViewSettings, included: Set[str]):
    """Export a viewport snapshot of the root to an PNG file.
    """
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport

    root = ao.root_comp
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


def export_png_to_file(file_name: str, occ: adsk.fusion.Occurrence, width: int, height: int, view: ViewSettings):
    """Export a viewport snapshot of the given occurrence to an PNG file.
    """
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport

    root = ao.root_comp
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

    view.apply(viewport)
    view.save_image(viewport, file_name, width, height)

#    export_options = adsk.fusion.ImageExportOptions.create(file_name)
#    export_options.width = width
#    export_options.height = height
#    export_options.isBackgroundTransparent = transparency
#    export_options.imageType = adsk.core.ImageFileTypes.PNGImageFileType
#    view.saveAsImageFileWithOptions(export_options)






def export_root_stl_to_file(file_name: str):
    """Export the given occurrence to an STL file.
    """
    ao = apper.AppObjects()

    root = ao.root_comp
    occs = root.occurrences
    for i in range(occs.count):
        other = occs.item(i)
        set_occurrence_recursive(other, lambda o: False) # Hide all other elements  

    export_mgr = ao.design.exportManager
    opts = export_mgr.createSTLExportOptions(root, file_name)
    export_mgr.execute(opts)

def export_root_png_to_file(file_name: str, width: int, height: int, view: ViewSettings):
    """Export a viewport snapshot of the given occurrence to an PNG file.
    """
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport

    root = ao.root_comp
    root.isJointsFolderLightBulbOn = False
    root.isOriginFolderLightBulbOn = False
    root.isSketchFolderLightBulbOn = False
    root.isBodiesFolderLightBulbOn = True
    root.isConstructionFolderLightBulbOn = False

    occs = root.occurrences
    for i in range(occs.count):
        other = occs.item(i)
        set_occurrence_recursive(other, lambda o: False) # Hide all other elements

    view.apply(viewport)
    view.save_image(viewport, file_name, width, height)

#    export_options = adsk.fusion.ImageExportOptions.create(file_name)
#    export_options.width = width
#    export_options.height = height
#    export_options.isBackgroundTransparent = transparency
#    export_options.imageType = adsk.core.ImageFileTypes.PNGImageFileType
#    view.saveAsImageFileWithOptions(export_options)




def is_zsb(occ: adsk.fusion.Occurrence) -> bool:
    return occ.childOccurrences.count > 0

def is_exportable_component(occ: adsk.fusion.Occurrence) -> bool:
    return occ.component.bRepBodies.count > 0

def export_components(components: List[adsk.fusion.Occurrence], 
                      include_referenced_components: bool,
                      include_flagged_components: bool,
                      root_name: str,
                      export_stl: bool, stl_path: Path,
                      export_zsb: bool, zsb_path: Path, 
                      full_zsb_export: bool, full_zsb_name: str,
                      export_png: bool, png_path: Path, 
                      width: int, height: int,
                      visualization_mode: str = DEFAULT_MODE,
                      zoom_to_fit_each: bool = True,
                      transparent_background: bool = False):
    ao = apper.AppObjects()
    viewport = ao.app.activeViewport
    state = ViewState(viewport, ao.root_comp)  # restored when the export is done
    try:
        _export_components(ao, ViewSettings(visualization_mode, zoom_to_fit_each, transparent_background),
                           components, include_referenced_components, include_flagged_components, root_name,
                           export_stl, stl_path, export_zsb, zsb_path, full_zsb_export, full_zsb_name,
                           export_png, png_path, width, height)
    finally:
        state.restore()


def collect_included_occurrences(root: adsk.fusion.Component,
                                 include_referenced_components: bool,
                                 include_flagged_components: bool) -> Set[str]:
    """Entity tokens of all occurrences that make up the "full assembly" of the export.

    Occurrences that are hidden in Fusion, referenced (unless wanted) or flagged with "_" (unless wanted)
    are left out together with everything below them. Must be called before the export changes any visibility.
    """
    included: Set[str] = set()

    def walk(occurrences):
        for i in range(occurrences.count):
            occ = occurrences.item(i)
            if not occ.isLightBulbOn:
                continue
            if occ.isReferencedComponent and not include_referenced_components:
                continue
            if occ.name.startswith('_') and not include_flagged_components:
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


def _export_components(ao, view: ViewSettings, components: List[adsk.fusion.Occurrence],
                       include_referenced_components: bool,
                       include_flagged_components: bool,
                       root_name: str,
                       export_stl: bool, stl_path: Path,
                       export_zsb: bool, zsb_path: Path,
                       full_zsb_export: bool, full_zsb_name: str,
                       export_png: bool, png_path: Path,
                       width: int, height: int):

    dlg = ao.ui.createProgressDialog()
    dlg.cancelButtonText = 'Cancel'
    dlg.isBackgroundTranslucent = False
    dlg.isCancelButtonShown = True
    dlg.show('Exporting', '%p%% (%v of %m components exported)', 0, max(len(components), 1), 1)
    
    ao.ui.activeSelections.clear() # Make sure no components are selected
    ao.design.activateRootComponent() # Ensure root component is active = no component is selected and hence blue
    
    exported_components = set()
    skippedItems = 0
    zsb_exported = 0
    stl_exported = 0
    png_exported = 0
    print_exported = 0
    without_print_face = []
    print_path = stl_path.with_name(stl_path.name + '_print')  # print-oriented copies, next to the STL folder

    root = ao.root_comp
    included = collect_included_occurrences(root, include_referenced_components, include_flagged_components)

    if not view.zoom_to_fit_each and (export_png or export_zsb or full_zsb_export):
        # One zoom level for all pictures: fit once on the whole assembly (=> true scale between pictures)
        show_everything(root, included)
        view.lock_scale(ao.app.activeViewport)

    if export_stl and root.bRepBodies.count > 0:
        written, unmarked = export_print_root_bodies(print_path)  # before the components, so theirs win
        print_exported += written
        without_print_face += unmarked

    # Export root component if it has bodies 
    if root.bRepBodies.count > 0: 
        if export_stl:
            out_stl = str((stl_path / f"{root_name}.stl").resolve())
            export_root_stl_to_file(out_stl)
            stl_exported += 1
        if export_png:
            out_png = str((png_path / f"{root_name}.png").resolve())
            export_root_png_to_file(out_png, width, height, view)
            png_exported += 1

    # Export full ZSB if requested
    if full_zsb_export:
        full_zsb = str((zsb_path / f"{full_zsb_name}.png").resolve())
        export_full_assembly_image(full_zsb, width, height, view, included)
        zsb_exported += 1

    # Export each component to STL and PNG
    for occ in components:
        if dlg.wasCancelled:
            break

        if type(occ) != adsk.fusion.Occurrence:
            skippedItems += 1
            continue

        dlg.progressValue += 1
        if occ.isReferencedComponent and not include_referenced_components: # Skip referenced components if not wanted
            skippedItems += 1
            continue
        if occ.name.startswith('_') and not include_flagged_components: # Skip flagged components if not wanted
            skippedItems += 1
            continue

        if occ.component.id in exported_components: # Skip already exported components
            skippedItems += 1
            continue
        else:
            exported_components.add(occ.component.id)

        safe = sanitize_filename(occ.component.name)
        
        # If component has bodies -> export as STL + PNG (regardless of whether it's an assembly)
        if is_exportable_component(occ):
            if export_stl:
                out_stl = str((stl_path / f"{safe}.stl").resolve())
                export_stl_to_file(out_stl, occ)
                stl_exported += 1
                normal = print_face_normal(occ)
                out_print = print_path / f"{safe}.stl"
                if normal:
                    print_path.mkdir(exist_ok=True)
                    orient_stl(Path(out_stl), out_print, normal)
                    print_exported += 1
                else:
                    without_print_face.append(safe)
                    out_print.unlink(missing_ok=True)  # an older copy would be outdated
            if export_png:
                out_png = str((png_path / f"{safe}.png").resolve())
                export_png_to_file(out_png, occ, width, height, view)
                png_exported += 1
        # If it's an assembly WITHOUT own bodies -> export only as ZSB PNG
        elif is_zsb(occ):
            if export_zsb:
                out_zsb = str((zsb_path / f"{safe}.png").resolve())
                export_png_to_file(out_zsb, occ, width, height, view)
                zsb_exported += 1


    dlg.hide()
    print_report = ''
    if export_stl:
        print_report = f"\n\n{print_exported} print-oriented STL in '{print_path.name}'."
        if without_print_face:
            print_report += f"\nWARNING, no print bed face: {', '.join(without_print_face)}"
    ao.ui.messageBox(f"Export finished.\n{len(components)} items processed of which {skippedItems} were skipped.\n\n{stl_exported} STL exported.\n{zsb_exported} ZSB exported.\n{png_exported} PNG exported.{print_report}")  # type: ignore
