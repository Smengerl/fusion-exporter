#!/usr/bin/env python3
"""Fusion -> exporter -> Bambu Studio: prerequisites, project settings, slicing with a verdict.
All places are in STL coordinates; with an export using --no-orient these are the coordinates of the part in Fusion.

pipeline.py start [--project FOLDER] [--no-slice]    is everything there? Fusion MCP, exporter, slicer, project file
pipeline.py setup [--project FOLDER]                 show a proposal for print-pipeline.json, write nothing
pipeline.py setup --write [--document X] [--out print] [--stl stl] [--png png] [--bom print/bom.md]
                  [--filament petg] [--process process_020] [--set key=value]...
pipeline.py setup --template FILE.3mf                keep the print settings of a project saved in Bambu Studio
pipeline.py part NAME [--set key=value]... [--supports accepted|none|open] [--reason TEXT]
pipeline.py check [PART...] [--from-bom bom.json] [--no-variants] [--json file] [--table]

Settings per part, later wins: slicer profile < "slicing" < "parts" in print-pipeline.json < Fusion component
(--from-bom: output of `fusion_export.py bom`, field "slicing" per part).
Exit: 0 fine, 1 decision needed, 2 error
"""
import argparse, json, math, os, re, subprocess, sys, tempfile, urllib.request, zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SKILLS = REPO / "skills"
sys.path[:0] = [str(SKILLS / "print-optimization/scripts"), str(SKILLS / "fusion-modeling/scripts")]
FILE = "print-pipeline.json"
EXPORTER = Path(os.environ.get("FUSION_EXPORTER", REPO))
CONFIG = Path(os.environ.get("PRINT_CHAIN_CONFIG", Path.home() / ".config/print-chain"))
TEMPLATE = CONFIG / "project_settings.config"
LEVELS = {"ok": 0, "note": 0, "question": 1, "error": 2}


# ---------- project file ----------
def read(project):
    f = Path(project) / FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def write(project, c):
    (Path(project) / FILE).write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def check_keys(values):
    """A typo in a key would be ignored silently by the slicer."""
    f = CONFIG / "profiles/process_020.json"
    if not f.exists(): sys.exit(f"profile {f} is missing: run print-optimization/scripts/make_profiles.py")
    names = EXPORTER / "commands/slicer_settings.txt"    # the same names the dialog in Fusion allows
    known = set(json.loads(f.read_text())) | {"brim_type", "brim_width", "brim_object_gap"} | set(names.read_text().split() if names.exists() else [])
    wrong = [k for k in values if k not in known]
    if wrong:
        sys.exit("Unknown slicer setting: " + ", ".join(wrong))
    return values


def pairs(items):
    return check_keys(dict(x.split("=", 1) for x in items))


def proposal(project):
    P = Path(project)
    git = subprocess.run(["git", "-C", str(P), "ls-files"], capture_output=True, text=True).stdout.splitlines()
    files = git or [str(f.relative_to(P)) for f in P.rglob("*") if f.is_file()]
    stl = defaultdict(int)
    for f in files:
        if f.lower().endswith(".stl"):
            stl[str(Path(f).parent)] += 1
    folder = max(stl, key=stl.get) if stl else "print/stl"
    out = str(Path(folder).parent)
    pictures = [str(Path(f).parent) for f in files if f.lower().endswith(".png") and Path(f).stem in {Path(s).stem for s in files if s.lower().endswith(".stl")}]
    bom = sorted((f for f in files if re.search(r"(^|/)(bom|parts?[-_]?list|stueckliste)[^/]*\.md$", f, re.I)), key=len)
    return {"fusion": {"document": ""}, "folders": {"out": out, "stl": Path(folder).name, "png": Path(pictures[0]).name if pictures else "png"},
            "bom": bom[0] if bom else "README.md", "slicing": {"filament": "petg", "process": "process_020", "settings": {}}, "parts": {}}


def keep_template(file):
    """Store the print settings of a sliced or unsliced Bambu Studio project for slice_plate.py."""
    try:
        v = json.loads(zipfile.ZipFile(file).read("Metadata/project_settings.config"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        print(f"{file}: not a Bambu Studio project with settings ({e})"); return 2
    if "H2D" not in str(v.get("printer_settings_id")) or len(v.get("filament_ids", [])) < 2:
        print("The template must be an H2D project with two filaments (1 = left nozzle, 2 = right nozzle / AMS)"); return 2
    CONFIG.mkdir(parents=True, exist_ok=True); TEMPLATE.write_text(json.dumps(v), encoding="utf-8")
    print(f"written: {TEMPLATE}\n  filament 2 (right nozzle): {v['filament_settings_id'][1]} ({v['filament_ids'][1]}), bed {v.get('curr_bed_type')}, process {v.get('print_settings_id')}")
    return 0


# ---------- start check ----------
def start(o):
    Z = []
    def z(name, ok, text, remedy=""):
        Z.append(ok); print(f"{'ok     ' if ok else 'MISSING'} {name}: {text}" + (f"\n        -> {remedy}" if not ok and remedy else ""))
    import fusion_call as fc
    p = fc.pid()
    z("Fusion", bool(p), "running" if p else "not running", "ask the user whether to start it (skill fusion-modeling)")
    if p:
        open_ = fc.port()
        z("Fusion MCP", open_, "port 27182 open" if open_ else "port 27182 closed", "in Fusion: Preferences > General > API > switch on Fusion MCP Server")
        if open_:
            try:
                r = urllib.request.Request(fc.URL, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pipeline", "version": "1"}}}).encode(),
                                           {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
                with urllib.request.urlopen(r, timeout=8) as a: z("Fusion MCP answers", a.status == 200, f"HTTP {a.status}")
            except OSError as e:
                z("Fusion MCP answers", False, str(e), "skill fusion-modeling, section 'Fusion stops responding'")
        b = fc.reservation()
        print("Info    reservation:", fc.reservation_text(b) if b else "none")
    addins = Path.home() / "Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns"
    z("Exporter", (EXPORTER / "fusion_export.py").exists() and (EXPORTER / "apper/apper").is_dir(), str(EXPORTER), "git clone --recursive Smengerl/fusion-exporter (or: git submodule update --init), or set FUSION_EXPORTER")
    there = addins.exists() and any(q.resolve() == EXPORTER.resolve() or (q / "AutoExporter.py").exists() for q in addins.iterdir())
    print("Info    exporter as add-in:", "yes" if there else "no (only needed for the buttons in Fusion)")
    try:
        import numpy, PIL; z("Python packages", True, "numpy, Pillow")
    except ImportError as e:
        z("Python packages", False, str(e), "python3 -m pip install numpy pillow"); print("Further checks need these packages."); return 2
    import measure as m
    studio = Path(m.STUDIO); z("Bambu Studio", studio.exists(), str(studio), "install Bambu Studio or set BAMBU_STUDIO_PATH")
    made = all((Path(m.PROFILES) / f"{n}.json").exists() for n in ("machine_h2d", "process_020", "petg", "pla", "tpu"))
    z("Slicer profiles", made, m.PROFILES, "run print-optimization/scripts/make_profiles.py")
    z("Print template", TEMPLATE.exists(), str(TEMPLATE), "save an H2D project in Bambu Studio, then pipeline.py setup --template FILE.3mf")
    if studio.exists() and made and not o.no_slice:
        with tempfile.TemporaryDirectory() as d:
            m.save(d + "/c.stl", cube(10.1))  # Bambu Studio takes an even 10 mm for a text STL
            g, warn, error = m.slice_raw(d + "/c.stl", "petg", {})
            z("Test slice", bool(g), "10 mm cube" if g else error, "read the message; run make_profiles.py again")
    free = fc.free_gb(); z("Disk space", free >= fc.MIN_GB, f"{free:.1f} GB free", "ask the user to free space")
    c = read(o.project); z("Project settings", bool(c), str(Path(o.project) / FILE), "pipeline.py setup, clarify open points with the user")
    if c:
        f = c["folders"]; q = Path(o.project) / f["out"]
        z("STL folder", (q / f["stl"]).is_dir(), str(q / f["stl"])); z("Picture folder", (q / f["png"]).is_dir(), str(q / f["png"])); z("Parts list", (Path(o.project) / c["bom"]).exists(), c["bom"])
    print("Check yourself (only the session sees it): are the bambu-printers tools loaded or loadable? Needed to print, not to export or slice.")
    return 0 if all(Z) else 2


def cube(a):
    import numpy as np
    e = np.array([[x, y, z] for x in (0, a) for y in (0, a) for z in (0, a)], float)
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return np.array([e[list(t)] for i, j, k, l in f for t in ((i, j, k), (i, k, l))])


# ---------- judging a slice ----------
def traces(g):
    """Support paths and middle of the part from the G-code."""
    x = y = z = 0.0; kind = ""; P = []; X = []; Y = []
    for l in g.splitlines():
        if l.startswith("; FEATURE:"): kind = l[10:].strip()
        elif l.startswith("; Z_HEIGHT:"): z = float(l.split(":")[1])
        elif l[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
            q = {a: float(b) for a, b in re.findall(r" ([XYE])(-?[\d.]+)", l)}; nx, ny = q.get("X", x), q.get("Y", y)
            if q.get("E", 0) > 0 and (nx, ny) != (x, y):
                if "Support" in kind: P.append(((x + nx) / 2, (y + ny) / 2, z, q["E"], math.hypot(nx - x, ny - y), x, y, nx, ny))
                elif kind == "Outer wall": X.append(nx); Y.append(ny)
            x, y = nx, ny
    return P, ((min(X) + max(X)) / 2, (min(Y) + max(Y)) / 2) if X else (0, 0)


def support_spots(g, T, back, density):
    """Connected supported areas: place in the model, height, weight, angle of the face above."""
    import numpy as np
    P, (cx, cy) = traces(g)
    cells = defaultdict(lambda: [0.0, 0.0])          # 1 mm grid: highest z, weight
    for x, y, z, e, length, x0, y0, x1, y1 in P:
        n = max(1, int(length))
        for i in range(n):
            t = (i + .5) / n; k = (math.floor(x0 + (x1 - x0) * t - cx), math.floor(y0 + (y1 - y0) * t - cy)); c = cells[k]
            c[0] = max(c[0], z); c[1] += e / n * 2.405 * density / 1000
    todo, groups = set(cells), []
    while todo:
        q = [todo.pop()]; gr = []
        while q:
            a, b = q.pop(); gr.append((a, b))
            for i in range(-2, 3):
                for j in range(-2, 3):
                    if (a + i, b + j) in todo: todo.remove((a + i, b + j)); q.append((a + i, b + j))
        groups.append(gr)
    N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]); l = np.linalg.norm(N, axis=1); nz = N[:, 2] / np.maximum(l, 1e-12)
    U = T[(nz < -0.05) & (T[:, :, 2].max(1) > 0.3)]; unz = -nz[(nz < -0.05) & (T[:, :, 2].max(1) > 0.3)]
    out = []
    for gr in groups:
        weight = sum(cells[k][1] for k in gr)
        if weight < 0.02: continue
        A = np.array(gr, float) + .5; H = np.array([cells[k][0] for k in gr]); w = []
        for (px, py), h in list(zip(A, H))[:: max(1, len(gr) // 80)]:
            if not len(U): break
            a, b, c = U[:, 0], U[:, 1], U[:, 2]; det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
            with np.errstate(divide="ignore", invalid="ignore"):
                s = ((b[:, 1] - c[:, 1]) * (px - c[:, 0]) + (c[:, 0] - b[:, 0]) * (py - c[:, 1])) / det; t = ((c[:, 1] - a[:, 1]) * (px - c[:, 0]) + (a[:, 0] - c[:, 0]) * (py - c[:, 1])) / det
            inside = (s >= 0) & (t >= 0) & (s + t <= 1); hz = s * a[:, 2] + t * b[:, 2] + (1 - s - t) * c[:, 2]; ok = inside & (hz > h - .5)
            if ok.any(): i = np.where(ok)[0][hz[ok].argmin()]; w.append(math.degrees(math.acos(min(1, unz[i]))))
        lo, hi = A.min(0) - .5, A.max(0) + .5; middle = back([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, float(H.max())])
        out.append({"at": [round(float(v), 1) for v in middle], "size_mm": [round(float(v)) for v in hi - lo], "height_mm": round(float(H.max()), 1), "grams": round(weight, 2),
                    "angle": [round(min(w)), round(sorted(w)[len(w) // 2]), round(max(w))] if w else None})
    return sorted(out, key=lambda s: -s["grams"])


def advice(s):
    b = min(s["size_mm"])
    if not s["angle"]: return "face above not recognised, look at the spot"
    lo, mid, hi = s["angle"]
    if hi - lo > 25: return f"vaulted ceiling ({lo} to {hi} degrees): teardrop shape or 45 degree flanks instead of an arch"
    if mid < 10 and max(s["size_mm"]) <= 12 and s["grams"] < .1: return "small horizontal ceiling, usually a screw countersink: sacrificial layer or conical countersink"
    if mid < 10 and b > 20: return f"large horizontal ceiling, {b} mm wide: supports are usually right here. Without only with another orientation, a split part or 45 degree slopes (need {b / 2:.0f} mm height)"
    if mid < 10: return f"horizontal ceiling, about {b} mm wide: 45 degree slope below" + (", or print as a bridge between two supports" if b <= 10 else "; too wide for a short bridge") + ", or another orientation"
    return f"overhang {mid} degrees to the horizontal: raise the face to at least 45 degrees"


VARIANTS = (({"bridge_no_support": "1"}, "bridges without support"), ({"support_threshold_angle": "20"}, "support only below 20 degrees"))


def check_part(name, stl, v, variants):
    import numpy as np, measure as m, check as ck
    found, value = [], {"part": name, "filament": v["filament"], "settings": v["settings"], "supports": v["supports"]}
    f = lambda level, text: found.append((level, text))
    if not stl.exists(): return {**value, "findings": [("error", f"STL missing: {stl}")]}
    T0 = m.load(str(stl))
    if not len(T0): return {**value, "findings": [("error", "no readable triangles in the STL")]}
    R = np.array(m.ORIENTATIONS[v["up"]], float); D = T0 @ R.T; corners = D.reshape(-1, 3); lo, hi = corners.min(0), corners.max(0); shift = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
    T = D - shift; back = lambda p: (np.array(p) + shift) @ R          # print orientation -> STL coordinates
    size = hi - lo; value["size_mm"] = [round(float(x), 1) for x in size]
    if max(size[:2]) > 350 or min(size[:2]) > 320 or size[2] > 320: f("error", f"does not fit the build volume of the H2D: {value['size_mm']}")
    elif max(size[:2]) > 325: f("note", "wider than 325 mm: not printable with every nozzle")
    n = ck.mesh(T)
    if n["open_edges"]: f("error", f"mesh not closed: {n['open_edges']} open edges")
    if len(n["bodies"]) > 1: f("note", f"{len(n['bodies'])} separate bodies in the STL, intended?")
    tilt = ck.tilted(T)
    if tilt > 2: f("note", f"largest flat face is tilted by {tilt:.0f} degrees: check the print side")
    density = float(json.load(open(m.profile(v["filament"])))["filament_density"][0])
    with tempfile.TemporaryDirectory() as d:
        q = d + "/part.stl"; m.save(q, T); s = dict(v["settings"]); auto = {**s, "enable_support": "1"}
        run = lambda extra: m.slice_raw(q, v["filament"], extra, v["process"], fixed=True)
        g, warn, error = run(auto)
        for w in warn: f("error", "slicer reports: " + w)
        if not g: f("error", "slicer aborts: " + str(error)); return {**value, "findings": found}
        spots = support_spots(g, T, back, density); total = round(sum(x["grams"] for x in spots), 2); value["support_spots"] = spots
        without = v["supports"] == "none" or s.get("enable_support") == "0"
        print_ = run({**s, "enable_support": "0"})[0] if without else g
        a = m.evaluate(print_, density); value.update(a)
        if spots:
            level = "note" if v["supports"] in ("accepted", "none") else "question"
            f(level, f"supports: {total} g at {len(spots)} places" + {"accepted": ", accepted by the user", "none": ", printed without supports on request"}.get(v["supports"], ""))
            same = defaultdict(list)
            for x in spots: same[advice(x) if x["grams"] < .1 else x["at"][0], x["at"][1] if x["grams"] >= .1 else 0].append(x)
            for G in list(same.values())[:8]: x = G[0]; f(level, f"  {len(G)}x " * (len(G) > 1) + f"  at {', '.join(str(y['at']) for y in G[:3])}{' ...' if len(G) > 3 else ''}, {x['size_mm'][0]} x {x['size_mm'][1]} mm, {round(sum(y['grams'] for y in G), 2)} g: {advice(x)}")
            if len(same) > 8: f(level, f"  and {len(same) - 8} more kinds of places")
            if level == "question" and variants:
                L = [(e, t) for e, t in VARIANTS if not set(e) & set(s)]
                with ThreadPoolExecutor(2) as ex: results = list(ex.map(lambda e: run({**auto, **e[0]})[0], L))
                helps = False
                for (e, t), g2 in zip(L, results):
                    if not g2: continue
                    r2 = m.evaluate(g2, density)["support_g"]; r1 = m.evaluate(g, density)["support_g"]
                    if r2 < r1 - .05: helps = True; f(level, f"  setting {' '.join(f'{k}={x}' for k, x in e.items())} ({t}): {r1} -> {r2} g. The slicer then supports less, only a test print shows whether the spot comes out clean")
                if L and not helps: f(level, "  settings tried, none saves support: " + ", ".join(t for _, t in L))
        if v["thin_walls"] != "accepted":
            places = [x for x in ck.unprinted(T, ck.paths(print_))[0] if x["high"] >= .5]
            if places:
                second = None if s.get("wall_generator") == "arachne" else run({**s, "wall_generator": "arachne"})[0]
                rest = [y for y in ck.unprinted(T, ck.paths(second))[0] if y["high"] >= .5] if second else places
                for x in places[:6]:
                    also = any(np.linalg.norm(x["c"] - y["c"]) < 2.5 and y["z"][0] <= x["z"][-1] and y["z"][-1] >= x["z"][0] for y in rest); at = [round(float(k), 1) for k in back([*x["c"], x["z"][0]])]
                    f("error" if also else "question", f"too thin, not printed: {x['mm']:.1f} mm of contour, {x['high']:.1f} mm high at {at}: " + ("not with Arachne either, strengthen the wall to at least 0.84 mm" if also else "with wall_generator=arachne it is (one thin line). Enough for decoration and lettering, strengthen the wall where it carries load"))
                if len(places) > 6: f("question", f"  and {len(places) - 6} more thin spots")
    for l in ck.holes(T):
        if l["thin"] >= .6:
            f("note", f"hole wall only {l['wall']} mm (under two lines) at hole D {l['d']} at {[round(float(k), 1) for k in back([*l['centre'], l['wall_z']])]}")
    return {**value, "findings": found}


def part_settings(c, name, from_fusion):
    b = c.get("slicing", {}); t = c.get("parts", {}).get(name, {}); u = from_fusion.get(name) or {}
    conflict = [k for k, x in u.get("settings", {}).items() if k in t.get("settings", {}) and str(t["settings"][k]) != str(x)]
    r = {"filament": u.get("filament") or t.get("filament") or b.get("filament", "petg"), "process": u.get("process") or t.get("process") or b.get("process", "process_020"),
         "supports": u.get("supports") or t.get("supports", "open"), "thin_walls": u.get("thin_walls") or t.get("thin_walls", "open"), "up": t.get("up", "+z"),
         "settings": {k: str(x) for k, x in {**b.get("settings", {}), **t.get("settings", {}), **u.get("settings", {})}.items()}}
    if r["process"] == "prozess_020": r["process"] = "process_020"   # name used by older project files
    for f in ("notes", "reason"): r[f] = u.get(f) or t.get(f, "")
    check_keys(r["settings"]); return r, conflict


def from_bom(file):
    """{part: "slicing"} from the output of `fusion_export.py bom`."""
    if not file: return {}
    d = json.loads(Path(file).read_text(encoding="utf-8"))
    return {t["name"]: t["slicing"] for t in d.get("printed", []) if t.get("slicing")}


def note_lines(name, v):
    """Print notes of a part as text lines. Free text: no script applies it, whoever checks decides."""
    if not v.get("notes"): return []
    return [f"  PRINT NOTE for {name} (not applied automatically, settle before approval):"] + [f"    | {z}" for z in v["notes"].splitlines()]


def check_command(o):
    c = read(o.project)
    if not c: print(f"{FILE} is missing: run pipeline.py setup first"); return 2
    folder = Path(o.project) / c["folders"]["out"] / c["folders"]["stl"]; from_fusion = from_bom(o.from_bom)
    names = o.parts or sorted(f.stem for f in folder.glob("*.stl")); missing = [n for n in (*c.get("parts", {}), *from_fusion) if not (folder / (n + ".stl")).exists()]
    if missing and not o.parts: print("Settings for parts without STL:", ", ".join(sorted(set(missing))))
    A = [(n, *part_settings(c, n, from_fusion)) for n in names if not c.get("parts", {}).get(n, {}).get("skip")]
    with ThreadPoolExecutor(3) as ex: E = list(ex.map(lambda a: check_part(a[0], folder / (a[0] + ".stl"), a[1], not o.no_variants), A))
    level = 0
    for (n, v, k), e in zip(A, E):
        if k: e["findings"].append(("note", "Fusion and project file disagree, Fusion wins: " + ", ".join(k)))
        st = max([LEVELS[s] for s, _ in e["findings"]] or [0]); level = max(level, st)
        print(f"\n{n}: {('fine', 'DECISION NEEDED', 'ERROR')[st]}" + (f", {e['minutes']} min, {e['grams']} g, of which supports {e['support_g']} g" if "minutes" in e else ""))
        print(f"  settings: {v['filament']}, {v['process']}" + "".join(f", {a}={b}" for a, b in v["settings"].items()))
        for s, t in e["findings"]: print(f"  {s.upper():8} {t}")
        for z in note_lines(n, v): print(z)
        e["notes"] = v["notes"]
    if any(v["notes"] for _, v, _ in A): level = max(level, 1)
    if o.table:
        print("\n| Part | Filament | Settings other than the profile | Time | Weight | Supports |\n| ---- | -------- | ------------------------------- | ---- | ------ | -------- |")
        for e in E:
            if "minutes" in e: print(f"| {e['part']} | {e['filament'].upper()} | {', '.join(f'`{k}={x}`' for k, x in e['settings'].items()) or '–'} | {e['minutes'] // 60} h {e['minutes'] % 60:02d} min | {e['grams']:.0f} g | {e['support_g']:.1f} g |")
    if o.json: Path(o.json).write_text(json.dumps(E, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    return level


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); u = a.add_subparsers(dest="command", required=True)
    s = u.add_parser("start"); s.add_argument("--no-slice", action="store_true")
    e = u.add_parser("setup"); e.add_argument("--write", action="store_true"); e.add_argument("--set", action="append", default=[]); e.add_argument("--template", metavar="FILE.3mf")
    for k in ("document", "out", "stl", "png", "bom", "filament", "process"): e.add_argument("--" + k)
    t = u.add_parser("part"); t.add_argument("name"); t.add_argument("--set", action="append", default=[]); t.add_argument("--supports", choices=["accepted", "none", "open"]); t.add_argument("--reason")
    p = u.add_parser("check"); p.add_argument("parts", nargs="*"); p.add_argument("--from-bom"); p.add_argument("--no-variants", action="store_true"); p.add_argument("--json"); p.add_argument("--table", action="store_true")
    for q in (s, e, t, p): q.add_argument("--project", default=".")
    o = a.parse_args()
    if o.command == "start": return start(o)
    if o.command == "check": return check_command(o)
    if o.command == "setup" and o.template: return keep_template(o.template)
    c = read(o.project)
    if o.command == "setup":
        c = c or proposal(o.project)
        if o.document: c["fusion"]["document"] = o.document
        for k in ("out", "stl", "png"):
            if getattr(o, k): c["folders"][k] = getattr(o, k)
        if o.bom: c["bom"] = o.bom
        if o.filament: c["slicing"]["filament"] = o.filament
        if o.process: c["slicing"]["process"] = o.process
        c["slicing"]["settings"].update(pairs(o.set))
    else:
        if not c: print(f"{FILE} is missing: run pipeline.py setup first"); return 2
        q = c["parts"].setdefault(o.name, {})
        if o.set: q.setdefault("settings", {}).update(pairs(o.set))
        if o.supports: q["supports"] = o.supports
        if o.reason: q["reason"] = o.reason
    print(json.dumps(c if o.command == "setup" else {o.name: c["parts"][o.name]}, indent=2, ensure_ascii=False))
    if o.command == "part" or o.write: write(o.project, c); print("written:", Path(o.project) / FILE)
    else: print("A proposal only. Clarify with the user, then store it with --write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
