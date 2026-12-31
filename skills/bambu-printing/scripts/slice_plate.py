#!/usr/bin/env python3
"""Build a print file for the right nozzle (AMS) of the H2D from one or more parts and check it.

slice_plate.py [--project FOLDER] [--from-bom bom.json] [--name NAME] [--out FOLDER] [--spool GFG99] [--interface PART,PART|all] [--no-tower] PART[*COUNT] ...

PART is a name from the project's STL folder or the path of an STL. Walls, infill, supports and print orientation come per
part from print-pipeline.json and from the Fusion component (--from-bom), as with `pipeline.py check`; without a project file
the slicer defaults apply and supports are on.
Print notes on the component are printed, not applied.
--spool: filament id of the AMS slot (tray_info_idx from get_printer_filaments), must match the template.
--interface: for these parts the contact layer of the supports is PLA from the left nozzle (external spool), without air
gap. PLA does not stick to PETG, the supports hold while printing and come off easily afterwards. PLA must be loaded left.
--no-tower: with --interface print no prime tower. Each nozzle has one material only, nothing is purged.
Result: FOLDER/NAME.3mf. Exit: 0 good, 1 do not send (reason given).

The template ~/.config/print-chain/project_settings.config (`pipeline.py setup --template`) provides the settings of the
two filaments; this script puts filament 2 on the right nozzle. The command line alone always takes the left one.
"""
import argparse, json, re, subprocess, sys, tempfile, zipfile
from pathlib import Path
import numpy as np
import pipeline                    # sets the search path for measure
import measure as m

DISTANCE = 1.0                     # mm between the paths of two parts, supports included
GAPS = (6, 14, 24)                 # mm between the bounding boxes; the larger ones if supports or brim stick out
AREA = (30, 5, 345, 315)           # the right nozzle reaches x 25 to 350, with margin
TOWER = (150, 252)                 # prime tower at the back, reachable by both nozzles; the parts stay in front of it
AREA_PLA = (30, 5, 320, 240)
PLA = "Generic PLA @BBL H2D"
INTERFACE = {"support_filament": "2", "support_interface_filament": "1", "support_top_z_distance": "0", "support_interface_spacing": "0",
             "support_interface_top_layers": "3", "support_type": "normal(auto)", "support_style": "grid"}
DROP = {"Metadata/plate_1.gcode", "Metadata/plate_1.gcode.md5", "Metadata/slice_info.config"}


def template(pla, tower=True):
    """Print template; with pla filament 1 (left nozzle) is PLA instead of PETG. The bed keeps the PETG values."""
    if not pipeline.TEMPLATE.exists():
        sys.exit(f"print template {pipeline.TEMPLATE} is missing: save an H2D project in Bambu Studio, then pipeline.py setup --template FILE.3mf")
    v = json.loads(pipeline.TEMPLATE.read_text())
    if not pla: return v
    folder = Path(m.STUDIO).parent.parent / "Resources/profiles/BBL/filament"
    def preset(n):
        d = json.loads((folder / (n + ".json")).read_text())
        return {**(preset(d["inherits"]) if d.get("inherits") else {}), **d}
    for k, x in preset(PLA).items():
        if isinstance(x, list) and isinstance(v.get(k), list) and len(v[k]) % 2 == 0 and "plate_temp" not in k:
            h = len(v[k]) // 2; v[k][:h] = x if len(x) == h else [x[0]] * h
    v["filament_settings_id"][0] = PLA; v["filament_ids"][0] = "GFL99"; v["filament_colour"][0] = "#FF8000"
    if not tower: v["enable_prime_tower"] = "0"
    v["wipe_tower_x"], v["wipe_tower_y"] = [str(TOWER[0])], [str(TOWER[1])]
    return v


def studio(*a):
    r = subprocess.run([m.STUDIO, *map(str, a)], capture_output=True, text=True, timeout=600)
    return r.returncode, (r.stdout + r.stderr)[-400:]


def read_parts(o):
    """[(object name, STL, settings)], every copy on its own."""
    c = pipeline.read(o.project); from_fusion = pipeline.from_bom(o.from_bom); L = []
    for t in o.parts:
        x = re.fullmatch(r"(.+?)(?:\*(\d+))?", t); q, n = x[1], int(x[2] or 1)
        if q.lower().endswith(".stl"): stl = Path(q)
        elif c: stl = Path(o.project) / c["folders"]["out"] / c["folders"]["stl"] / (q + ".stl")
        else: sys.exit(f"{q}: without {pipeline.FILE} in {o.project} give the path of the STL")
        if not stl.exists(): sys.exit(f"STL missing: {stl}")
        v, _ = pipeline.part_settings(c or {}, stl.stem, from_fusion)
        if v["filament"] != "petg" or v["process"] != "process_020":
            sys.exit(f"{stl.stem}: needs {v['filament']} / {v['process']}. The template handles PETG at 0.20 mm only, a new template from Bambu Studio is needed")
        s = {**v["settings"], "enable_support": "0" if v["supports"] == "none" else v["settings"].get("enable_support", "1")}
        if o.pla and s["enable_support"] == "1":    # fix the filament for every part, otherwise the slicer takes the one just loaded
            s |= INTERFACE if stl.stem in o.pla else {"support_filament": "2", "support_interface_filament": "2"}
        for _ in range(n): L.append((f"t{len(L) + 1}_{stl.stem}", stl, {**v, "settings": s}))
    return L


def arrange(sizes, gap, area):
    """Corner per part, in rows and centred. None: does not fit. Computed here because Bambu Studio ignores supports."""
    x0, y0, x1, y1 = area; at = {}; x = y = depth = width = 0.0
    for i in sorted(range(len(sizes)), key=lambda i: -sizes[i][1]):
        b, t = sizes[i]
        if x and x + b > x1 - x0: x, y, depth = 0.0, y + depth + gap, 0.0
        at[i] = (x, y); width = max(width, x + b); depth = max(depth, t); x += b + gap
    if width > x1 - x0 or y + depth > y1 - y0: return None
    return [(at[i][0] + (x0 + x1 - width) / 2, at[i][1] + (y0 + y1 - y - depth) / 2) for i in range(len(sizes))]


def build_project(L, d, gap, tmpl, pla):
    """Put the parts in print orientation on one plate, set values per object and the right nozzle. Returns the bounding boxes, None: does not fit."""
    sizes = []
    for n, stl, v in L:
        T = m.load(str(stl)) @ np.array(m.ORIENTATIONS[v["up"]], float).T; T -= T.reshape(-1, 3).min(0)
        m.save(str(d / (n + ".stl")), T); sizes.append(T.reshape(-1, 3).max(0)[:2])
    at = arrange(sizes, gap, AREA_PLA if pla else AREA)
    if not at: return None
    code, text = studio("--load-settings", f"{m.profile('machine_h2d')};{m.profile('process_020')}", "--load-filaments", m.profile("petg"),
                        "--arrange", "0", "--orient", "0", "--outputdir", d, "--export-3mf", "raw.3mf", *(d / (n + ".stl") for n, _, _ in L))
    if code: sys.exit(f"arranging failed (exit {code}): {text}")
    zi = zipfile.ZipFile(d / "raw.3mf"); t = zi.read("Metadata/model_settings.config").decode()
    model = zi.read("3D/3dmodel.model").decode()
    for n, _, v in L:
        lines = "".join(f'\n    <metadata key="{k}" value="{x}"/>' for k, x in v["settings"].items())
        t, k = re.subn(rf'(<object id="\d+">\s*<metadata key="name" value="{re.escape(n)}\.stl"/>)', lambda g: g[1] + lines, t)
        if k != 1: sys.exit(f"object {n} not found in the project")
        nr = re.search(rf'<object id="(\d+)">\s*<metadata key="name" value="{re.escape(n)}\.stl"/>', t)[1]; ox, oy = at[[x[0] for x in L].index(n)]
        model, k = re.subn(rf'(<item objectid="{nr}"[^>]*transform=")[^"]*', rf"\g<1>1 0 0 0 1 0 0 0 1 {ox:.3f} {oy:.3f} 0", model)
        if k != 1: sys.exit(f"position of {n} not found in the project")
    t = re.sub(r'(<metadata key="extruder" value=")[^"]*', r"\g<1>2", t)
    t = re.sub(r'\s*<metadata key="filament_(?:map_mode|maps|volume_maps)" value="[^"]*"/>', "", t)
    t = t.replace("<plate>", '<plate>\n    <metadata key="filament_map_mode" value="Manual"/>\n    <metadata key="filament_maps" value="1 2"/>'
                             '\n    <metadata key="filament_volume_maps" value="0 0"/>')
    with zipfile.ZipFile(d / "project.3mf", "w", zipfile.ZIP_DEFLATED) as zo:
        for i in zi.infolist():
            if i.filename in DROP or i.filename.endswith(".png"): continue   # pictures show the state before arranging
            zo.writestr(i, {"Metadata/project_settings.config": json.dumps(tmpl).encode(), "Metadata/model_settings.config": t.encode(), "3D/3dmodel.model": model.encode()}.get(i.filename) or zi.read(i))
    return [(x, y, x + b, y + t) for (x, y), (b, t) in zip(at, sizes)]


def too_close(g, names):
    """Pairs of parts whose paths are closer than DISTANCE seen from above."""
    P, cur, x, y = {}, None, 0.0, 0.0
    for l in g.splitlines():
        if l.startswith("; start printing object, unique label id:"): cur = l.split(":")[1].strip()
        elif l.startswith("; stop printing object"): cur = None
        elif l[:3] in ("G1 ", "G2 ", "G3 "):
            q = {a: float(b) for a, b in re.findall(r" ([XYE])(-?[\d.]+)", l)}; nx, ny = q.get("X", x), q.get("Y", y)
            if cur and q.get("E", 0) > 0 and (nx, ny) != (x, y):
                k = int(max(abs(nx - x), abs(ny - y)) / .25) + 2
                P.setdefault(cur, []).append(np.c_[np.linspace(x, nx, k), np.linspace(y, ny, k)])
            x, y = nx, ny
    if len(names) < 2: return []                    # with one part the G-code names none, and nothing can be too close
    if set(P) != set(names): return ["parts missing in the G-code: " + ", ".join(names[i] for i in set(names) - set(P))]
    F = {}
    for i, a in P.items():                          # 0.25 mm grid
        z = np.zeros((1600, 1600), bool); r = np.round(np.vstack(a) / .25).astype(int) + 40
        z[r[:, 0].clip(0, 1599), r[:, 1].clip(0, 1599)] = True; F[i] = z
    w = int(DISTANCE / .25); K = list(F); near = []
    disc = [(a, b) for a in range(-w, w + 1) for b in range(-w, w + 1) if a * a + b * b <= w * w]
    for i, a in enumerate(K):
        thick = np.zeros_like(F[a])
        for s in disc: thick |= np.roll(F[a], s, (0, 1))
        near += [f"{names[a]} and {names[b]} are closer than {DISTANCE} mm" for b in K[i + 1:] if (thick & F[b]).any()]
    return near


def pla_elsewhere(g):
    """Path types printed with filament 1 (PLA) other than interface and prime tower."""
    t = kind = None; L = {}
    for l in g.splitlines():
        if re.match(r"T[01]\b", l): t = l[1]
        elif l.startswith("; FEATURE:"): kind = l[10:].strip()
        elif t == "0" and l.startswith("G1 ") and re.search(r" E\d*\.?\d*[1-9]", l) and re.search(r" [XY]", l): L[kind] = L.get(kind, 0) + 1
    return {k: n for k, n in L.items() if k not in ("Support interface", "Prime tower", "Custom", None)}, "Support interface" in L


def outside(g, boxes, gap, with_tower=True):
    """With two filaments the G-code names no parts. Then: every path lies at most (gap - DISTANCE) / 2 beside the bounding
    box of a part, so at least DISTANCE stays between two parts, and the tower stands free."""
    P, kind, x, y, tower = [], None, 0.0, 0.0, []
    for l in g[g.find("; FEATURE:"):].splitlines():
        if l.startswith("; FEATURE:"): kind = l[10:].strip()
        elif l[:3] in ("G1 ", "G2 ", "G3 "):
            q = {a: float(b) for a, b in re.findall(r" ([XYE])(-?\d*\.?\d+)", l)}; nx, ny = q.get("X", x), q.get("Y", y)
            if q.get("E", 0) > 0 and (nx, ny) != (x, y) and kind != "Custom": (tower if kind == "Prime tower" else P).extend(((x, y), (nx, ny)))
            x, y = nx, ny
    if not P or bool(tower) != with_tower: return ["no paths in the G-code" if not P else "prime tower missing" if with_tower else "prime tower despite --no-tower"]
    P, tower = np.array(P), np.array(tower or [(150.0, 1e3)]); K = np.array(boxes)
    d = np.min([np.hypot(np.maximum(np.maximum(k[0] - P[:, 0], P[:, 0] - k[2]), 0), np.maximum(np.maximum(k[1] - P[:, 1], P[:, 1] - k[3]), 0)) for k in K], 0)
    errors = []
    if d.max() > (gap - DISTANCE) / 2: errors.append(f"parts may be closer than {DISTANCE} mm (overshoot {d.max():.1f} mm)")
    if P[:, 1].max() > tower[:, 1].min() - DISTANCE: errors.append("parts and prime tower are closer than 1 mm")
    if P[:, 0].min() < 0 or max(P[:, 0].max(), tower[:, 0].max()) > 325 or tower[:, 0].min() < 25: errors.append("outside the area both nozzles share")
    return errors


def check_info(info, pla):
    """Nozzles and print area according to slice_info.config."""
    errors = []
    nozzles = set(re.findall(r'<nozzle id="\d+" extruder_id="(\d+)"', info))
    if nozzles != ({"1", "2"} if pla else {"2"}): errors.append(f"wrong nozzles: {sorted(nozzles)}")
    if 'key="outside" value="true"' in info: errors.append("parts lie outside the print area")
    return errors


def check_file(file, L, tmpl, pla, boxes, gap):
    """What is really in the finished print file, not what should have been entered."""
    z = zipfile.ZipFile(file); info = z.read("Metadata/slice_info.config").decode(); t = z.read("Metadata/model_settings.config").decode()
    g = z.read("Metadata/plate_1.gcode").decode(errors="ignore"); errors = check_info(info, pla)
    if pla:
        foreign, there = pla_elsewhere(g)
        if foreign: errors.append(f"PLA also in other paths: {foreign}")
        if not there: errors.append("no PLA interface found")
    objects = {x[1]: x[0] for x in re.findall(r'(<object id="\d+">\s*<metadata key="name" value="([^"]+)\.stl"/>.*?)<part ', t, re.S)}
    for n, _, v in L:
        for k, x in v["settings"].items():
            if f'key="{k}" value="{x}"' not in objects.get(n, ""): errors.append(f"{n}: {k}={x} was not taken over")
    if pla: errors += outside(g, boxes, gap, tmpl["enable_prime_tower"] == "1")
    else: errors += too_close(g, dict(re.findall(r'identify_id="(\d+)" name="([^"]+)\.stl"', info)))
    density = float(tmpl["filament_density"][1])
    w = m.evaluate(g, density); w["grams"] = round(sum(map(float, re.findall(r'used_g="([\d.]+)"', info))), 2)   # all filaments
    return errors, w


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("parts", nargs="+"); a.add_argument("--from-bom"); a.add_argument("--project", default="."); a.add_argument("--name")
    a.add_argument("--out", default=str(Path.home() / "3d-prints")); a.add_argument("--spool"); a.add_argument("--interface", default=""); a.add_argument("--no-tower", action="store_true"); o = a.parse_args()
    names = {Path(re.sub(r"\*\d+$", "", t)).stem for t in o.parts}; o.pla = names if o.interface == "all" else set(filter(None, o.interface.split(",")))
    if o.pla - names: sys.exit(f"--interface: {sorted(o.pla - names)} is not being printed")
    tmpl = template(o.pla, not o.no_tower); want = tmpl["filament_ids"][1]
    if o.spool and o.spool != want: sys.exit(f"The AMS slot holds {o.spool}, the template is for {want} ({tmpl['filament_settings_id'][1]}): other slot or new template")
    L = read_parts(o); name = o.name or (L[0][1].stem if len(L) == 1 else "plate")
    if not re.fullmatch(r"[\w.-]+", name): sys.exit("Choose a name without spaces and special characters")
    target = Path(o.out).expanduser(); target.mkdir(parents=True, exist_ok=True); done = target / (name + ".3mf")
    with tempfile.TemporaryDirectory() as x:
        d = Path(x).resolve(); why = ""
        for gap in GAPS:
            boxes = build_project(L, d, gap, tmpl, o.pla)
            if not boxes: sys.exit(why or "The parts do not fit on one plate together: split them")
            code, text = studio("--slice", "0", "--outputdir", d, "--export-3mf", "done.3mf", "--allow-newer-file", d / "project.3mf")
            if code:
                why = f"slicing failed (exit {code}, gap {gap} mm): {text}"
                if "conflict" in text: continue
                sys.exit(why)
            errors, w = check_file(d / "done.3mf", L, tmpl, o.pla, boxes, gap)
            if not any("closer than" in f for f in errors): break
            why = "DO NOT SEND: " + "; ".join(errors)
        else: sys.exit(why)
        if errors: print("DO NOT SEND:", *errors, sep="\n  "); return 1
        done.write_bytes((d / "done.3mf").read_bytes())
    for n, _, v in L: print(f"  {n}: " + ", ".join(f"{k}={x}" for k, x in v["settings"].items()))
    for stl, v in {s: v for _, s, v in L}.items():
        for z in pipeline.note_lines(stl.stem, v): print(z)
    print(f"ok: {done}\n{len(L)} parts, {w['minutes'] // 60} h {w['minutes'] % 60:02d} min, {w['grams']} g, of which supports {w['support_g']} g | right nozzle{', PLA interface left' if o.pla else ''} | {tmpl['filament_settings_id'][1]} ({want})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
