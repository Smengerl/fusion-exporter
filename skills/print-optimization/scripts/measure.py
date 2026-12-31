#!/usr/bin/env python3
"""Measure STL files in print orientation (Z up) for the Bambu H2D. Needs only numpy and Bambu Studio, no Fusion.

measure.py part.stl ... [--fil petg|pla|tpu] [--set key=value]... [--orientations] [--no-slice]
                        [--wall 1.2] [--out values.json] [--compare before.json]

Per part: volume, size, overhanging area (steeper than 45 degrees), bed area, thinnest wall,
print time, filament and support material according to the slicer (supports on).
"""
import argparse, glob, json, os, re, struct, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np

CONFIG = os.environ.get("PRINT_CHAIN_CONFIG", os.path.expanduser("~/.config/print-chain"))
PROFILES = os.path.join(CONFIG, "profiles")
STUDIO = os.environ.get("BAMBU_STUDIO_PATH", "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")
ORIENTATIONS = {  # side that points up -> rotation
    "+z": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "-z": [[1, 0, 0], [0, -1, 0], [0, 0, -1]],
    "+y": [[1, 0, 0], [0, 0, -1], [0, 1, 0]], "-y": [[1, 0, 0], [0, 0, 1], [0, -1, 0]],
    "+x": [[0, 0, -1], [0, 1, 0], [1, 0, 0]], "-x": [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]}


def load(path):
    d = open(path, "rb").read()
    n = struct.unpack_from("<I", d, 80)[0] if len(d) >= 84 else -1
    if len(d) == 84 + 50 * n:
        a = np.frombuffer(d, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), n, 84)
        return a["v"].astype(float)
    v = [l.split()[1:4] for l in d.decode(errors="ignore").splitlines() if l.strip().startswith("vertex")]
    return np.array(v, float).reshape(-1, 3, 3)


def turn(T, up):
    R = T @ np.array(ORIENTATIONS[up], float).T
    lo, hi = R.reshape(-1, 3).min(0), R.reshape(-1, 3).max(0)
    return R - [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]


def save(path, T):
    a = np.zeros(len(T), np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    a["v"] = T
    with open(path, "wb") as h:
        h.write(b"\0" * 80 + struct.pack("<I", len(T)) + a.tobytes())


def geometry(T, wall):
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    l = np.linalg.norm(n, axis=1)
    T, n, l = T[l > 1e-9], n[l > 1e-9], l[l > 1e-9]
    n = n / l[:, None]
    area = l / 2
    down = n[:, 2] < -0.72  # steeper than 45 degrees (with a little reserve), facing down
    bed = T[:, :, 2].max(1) < 0.3
    vol = abs(np.einsum("ij,ij->i", T[:, 0], np.cross(T[:, 1], T[:, 2])).sum() / 6)
    thin, robust, where, share = thickness(T, n, area, wall)
    return {"volume_cm3": round(vol / 1000, 2), "size_mm": [round(float(x), 1) for x in np.ptp(T.reshape(-1, 3), axis=0)],
            "overhang_mm2": round(float(area[down & ~bed].sum())), "bed_mm2": round(float(area[down & bed].sum())),
            "wall_min_mm": thin, "wall_min_at": where, "wall_1percent_mm": robust, "wall_too_thin_percent": share}


def thickness(T, n, area, wall, samples=1500):
    """Ray from random surface points inwards to the opposite face.
    A sample: finds walls, can miss single small spots; edges and chamfers do not count."""
    rng = np.random.default_rng(0)
    k = rng.choice(len(T), samples, p=area / area.sum())
    r = np.sort(rng.random((samples, 2)), axis=1)
    P = T[k, 0] * r[:, :1] + T[k, 1] * (r[:, 1:] - r[:, :1]) + T[k, 2] * (1 - r[:, 1:])
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    d = np.full(samples, np.inf)
    for i in range(samples):
        v = -n[k[i]]
        h = np.cross(v, e2)
        det = (e1 * h).sum(1)
        ok = (np.abs(det) > 1e-9) & (n @ v > 0.8)  # only roughly parallel opposite faces
        if not ok.any():
            continue
        s = P[i] - T[ok, 0]
        u = (s * h[ok]).sum(1) / det[ok]
        q = np.cross(s, e1[ok])
        w = (q @ v) / det[ok]
        t = (e2[ok] * q).sum(1) / det[ok]
        t = t[(u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6) & (t > 0.02)]
        if len(t):
            d[i] = t.min()
    if not np.isfinite(d).any():
        return None, None, None, 0.0
    i = int(d.argmin())
    robust = round(float(np.quantile(d[np.isfinite(d)], 0.01)), 2)  # without outliers at edges and knife edges
    return round(float(d[i]), 2), robust, [round(float(x), 1) for x in P[i]], round(100 * float((d < wall - 0.01).mean()), 1)


def profile(name):
    """Name of a profile made by make_profiles.py, or an own path to a .json"""
    if name.endswith(".json"):
        return name
    p = os.path.join(PROFILES, name + ".json")
    if not os.path.exists(p):
        sys.exit(f"profile {p} is missing: run make_profiles.py")
    return p


def slice_raw(stl, fil, extra, process="process_020", fixed=False):
    """G-code (or None), warnings, error text. fixed: do not let the part be rotated, otherwise positions are wrong."""
    p = json.load(open(profile(process)))
    for k, v in extra.items():
        p[k] = [v] * len(p[k]) if isinstance(p.get(k), list) else v
    with tempfile.TemporaryDirectory() as d:
        json.dump(p, open(d + "/p.json", "w"))
        r = subprocess.run([STUDIO, "--load-settings", profile("machine_h2d") + ";" + d + "/p.json",
                            "--load-filaments", profile(fil), *(["--allow-rotations=0"] if fixed else []), "--slice", "0",
                            "--outputdir", d, stl], capture_output=True, text=True, timeout=600)
        try:
            e = open(d + "/result.json").read()
        except OSError:
            e = ""
        warn = sorted(set(re.findall(r'"warning_message": "([^"]+)"', e)))
        g = glob.glob(d + "/*.gcode")
        if not g:
            why = re.search(r'"error_string": "([^"]+)"', e)
            return None, warn, f"Exit {r.returncode}: " + (why.group(1) if why else (r.stdout + r.stderr)[-300:])
        return open(g[0], errors="ignore").read(), warn, None


def evaluate(s, density):
    """Print time, weight and support material from the G-code."""
    time_ = re.search(r"total estimated time: ([^\n;]+)", s).group(1)
    minutes = sum(int(a) * {"d": 1440, "h": 60, "m": 1, "s": 1 / 60}[b] for a, b in re.findall(r"(\d+)([dhms])", time_))
    grams = float(re.search(r"total filament weight \[g\] : ([\d.]+)", s).group(1))
    support, on = 0.0, False
    for z in s.splitlines():
        if z.startswith("; FEATURE:"):
            on = "Support" in z
        elif on and z.startswith(("G1 ", "G2 ", "G3 ")):
            m = re.search(r" E(-?[\d.]+)", z)
            if m and " X" in z:
                support += max(0.0, float(m.group(1)))
    return {"minutes": round(minutes), "grams": grams, "support_g": round(support * 2.405 * density / 1000, 1)}


def slice_part(stl, fil, extra):
    s, warn, error = slice_raw(stl, fil, {"enable_support": "1", **extra})
    if s is None:
        return {"slicer_error": error}
    return {**evaluate(s, float(json.load(open(profile(fil)))["filament_density"][0])), "warnings": warn}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("stl", nargs="+")
    a.add_argument("--fil", default="petg", choices=["petg", "pla", "tpu"])
    a.add_argument("--set", action="append", default=[], metavar="K=V")
    a.add_argument("--orientations", action="store_true")
    a.add_argument("--no-slice", action="store_true")
    a.add_argument("--wall", type=float, default=1.2)
    a.add_argument("--out")
    a.add_argument("--compare")
    o = a.parse_args()
    extra = dict(x.split("=", 1) for x in o.set)
    old = json.load(open(o.compare))["parts"] if o.compare else {}
    ups = list(ORIENTATIONS) if o.orientations else ["+z"]

    def measure(job):
        f, up = job
        name = os.path.splitext(os.path.basename(f))[0]
        T = load(f)
        if not len(T):
            return name, {"error": "no readable triangles in the STL"}
        U = turn(T, up)
        w = geometry(U, o.wall)
        if not o.no_slice:
            with tempfile.TemporaryDirectory() as d:
                save(d + "/part.stl", U)
                w.update(slice_part(d + "/part.stl", o.fil, extra))
        return (f"{name} [{up} up]" if o.orientations else name), w

    with ThreadPoolExecutor(4) as ex:
        values = dict(ex.map(measure, [(f, u) for f in o.stl for u in ups]))
    for key, w in values.items():
        print(key)
        for k, v in w.items():
            v0 = old.get(key, {}).get(k)
            delta = f"   (before {v0}, {v - v0:+.2f})" if isinstance(v, (int, float)) and isinstance(v0, (int, float)) else ""
            print(f"  {k:22} {v}{delta}")
    if o.out:
        json.dump({"filament": o.fil, "settings": extra, "parts": values}, open(o.out, "w"), indent=1, ensure_ascii=False)
    sys.exit(any("error" in w or "slicer_error" in w for w in values.values()))


if __name__ == "__main__":
    main()
