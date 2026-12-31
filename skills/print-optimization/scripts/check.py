#!/usr/bin/env python3
"""Look for typical design and export errors in STL files in print orientation (Z up). Without Fusion.

check.py part.stl ... [--axes xyz|z] [--paths] [--fil petg|pla|tpu] [--set k=v]... [--images folder] [--all]

Mesh:   open edges, number of bodies (broken STL, whole assembly instead of a part)
Lie:    largest flat face is tilted (exported as installed instead of as printed)
Holes:  diameter over the depth, thinnest wall to the neighbouring contour, narrow spots
Pairs:  same hole pattern in two parts, clearance hole against core hole
Paths:  (--paths, slices) contours where the slicer prints nothing at all; checks findings also with the
        Arachne wall generator; --images draws the worst spot
"""
import argparse, itertools, json, os, re, subprocess, sys, tempfile, glob
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import measure as m

LINE = 0.42
AXIS = {"z": "+z", "x": "+x", "y": "+y"}


def mesh(T):
    """Open edges and connected bodies through shared corners."""
    _, i = np.unique(np.round(T.reshape(-1, 3), 3), axis=0, return_inverse=True)
    F = i.reshape(-1, 3)
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    E = np.sort(np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    _, n = np.unique(E, axis=0, return_counts=True)
    lab = np.arange(i.max() + 1)
    while True:  # pass on the smallest number per triangle until nothing changes
        new = lab.copy()
        np.minimum.at(new, F.ravel(), np.repeat(lab[F].min(1), 3))
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    P = np.zeros((i.max() + 1, 3))
    P[i] = T.reshape(-1, 3)
    bodies = [np.round(np.ptp(P[F[lab[F[:, 0]] == k].ravel()], axis=0), 1).tolist() for k in np.unique(lab[F[:, 0]])]
    return {"open_edges": int((n % 2).sum()), "bodies": sorted(bodies, key=lambda g: -np.prod(g))}


def tilted(T):
    """Angle in degrees by which the part would have to tip if it hardly rests but has a large flat face; otherwise 0."""
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    l = np.linalg.norm(n, axis=1)
    k = l > 1e-9
    T, n, l = T[k], n[k] / l[k][:, None], l[k]
    resting = l[(n[:, 2] < -0.999) & (T[:, :, 2].max(1) < 0.05)].sum() / 2
    u, i = np.unique(np.round(n, 2), axis=0, return_inverse=True)
    f = np.bincount(i.ravel(), l) / 2
    tip = np.where((u[:, 2] < -0.03) & (u[:, 2] > -0.999), f, 0)
    if resting > 0.1 * f.max() or tip.max() < 0.5 * f.max():
        return 0.0
    return float(np.degrees(np.arccos(-u[tip.argmax()][2])))


def section(T, z):
    """Cut segments (n,2,2) at height z and the outward normal per segment."""
    d = T[:, :, 2] - z
    d = np.where(d == 0, 1e-7, d)
    k = (d.min(1) < 0) & (d.max(1) > 0)
    T, d = T[k], d[k]
    if not len(T):
        return np.zeros((0, 2, 2)), np.zeros((0, 2))
    P, has = [], []
    for i in range(3):
        j = (i + 1) % 3
        q = d[:, i] * d[:, j] < 0
        t = np.where(q, d[:, i] / np.where(q, d[:, i] - d[:, j], 1), 0)
        P.append(T[:, i, :2] + (T[:, j, :2] - T[:, i, :2]) * t[:, None])
        has.append(q)
    P, has = np.stack(P, 1), np.stack(has, 1)
    S = P[has].reshape(-1, 2, 2)
    N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])[:, :2]
    long = np.linalg.norm(S[:, 1] - S[:, 0], axis=1) > 1e-6
    return S[long], N[long] / np.maximum(np.linalg.norm(N[long], axis=1), 1e-12)[:, None]


def contours(S):
    """Number of the closed contour per segment."""
    _, i = np.unique(np.round(S.reshape(-1, 2), 3), axis=0, return_inverse=True)
    E, lab = i.reshape(-1, 2), np.arange(i.max() + 1)
    while True:
        new = lab.copy()
        np.minimum.at(new, E.ravel(), np.repeat(lab[E].min(1), 2))
        new = new[new]
        if (new == lab).all():
            return lab[E[:, 0]]
        lab = new


def distance(p, S):
    a, v = S[:, 0], S[:, 1] - S[:, 0]
    t = np.clip(((p - a) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
    return np.linalg.norm(a + t[:, None] * v - p, axis=1)


def steps(T, coarse=0.15, at_most=150):
    """Gapless sections between the heights at which the shape can change (corner points)."""
    z = np.unique(np.round(T[:, :, 2], 2))
    while True:
        g = [z[0]]
        for v in z[1:]:
            if v - g[-1] >= coarse - 1e-6:
                g.append(v)
        if len(g) <= at_most:
            return list(zip(g[:-1], g[1:]))
        coarse *= 1.3


def inside(T, c, z):
    """Is point c at height z inside the material?"""
    S, _ = section(T, z)
    a, b = S[:, 0] - c, S[:, 1] - c
    q = (a[:, 1] > 0) != (b[:, 1] > 0)
    a, b = a[q], b[q]
    return bool(((a[:, 0] - a[:, 1] * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])) > 0).sum() % 2)


def holes(T, dmax=12.0):
    """Round holes along Z, closed all around. A broken open hole is no circle and is missing here."""
    found = []
    for a, b in steps(T):
        S, N = section(T, (a + b) / 2)
        if not len(S):
            continue
        K = contours(S)
        for k in np.unique(K):
            s, n = S[K == k], N[K == k]
            p = s.reshape(-1, 2)
            g = np.ptp(p, axis=0)
            if len(s) < 8 or g.max() > dmax or g.min() < 0.8 or abs(g[0] - g[1]) > 0.04 * g.max() + 0.03:
                continue
            c = (p.max(0) + p.min(0)) / 2
            r = np.linalg.norm(p - c, axis=1)
            if np.ptp(r) > 0.05 * r.max() + 0.02 or ((s.mean(1) - c) * n).sum(1).mean() > 0:
                continue  # not round, or a pin instead of a hole
            rest = S[K != k]
            wall = None
            if len(rest):
                d = distance(c, rest)
                d = d[d > r.max()]  # pins inside the hole do not count
                wall = float(d.min() - r.max()) if len(d) else None
            found.append(dict(c=c, z=(a, b), d=2 * r.max(), wall=wall))
    rows = []
    for f in found:
        for q in rows:
            if np.linalg.norm(q[-1]["c"] - f["c"]) < 0.1 and f["z"][0] - q[-1]["z"][1] < 0.5:
                q.append(f)
                break
        else:
            rows.append([f])
    out = []
    for q in rows:
        parts = []
        for f in q:
            if parts and abs(parts[-1][2] - f["d"]) < 0.06:
                parts[-1][1] = f["z"][1]
            else:
                parts.append([f["z"][0], f["z"][1], f["d"]])
        w, total = None, 0.0
        for f in sorted((f for f in q if f["wall"] is not None), key=lambda f: f["wall"]):
            w, total = f, total + f["z"][1] - f["z"][0]
            if total >= 0.4:  # thinnest wall at least 0.4 mm high, otherwise every chamfer counts
                break
        main_ = max(parts, key=lambda x: x[1] - x[0])
        narrow = [x for x in parts if main_[2] - x[2] > 0.25 and x[1] - x[0] <= 0.6]
        tip = len(narrow) > 1 and all(abs(p[1] - n[0]) < 0.02 for p, n in zip(narrow, narrow[1:]))  # cone in several steps
        if tip or narrow and (narrow[0] is parts[0] and inside(T, q[0]["c"], parts[0][0] - 0.5) or narrow[-1] is parts[-1] and inside(T, q[0]["c"], parts[-1][1] + 0.5)):
            narrow = []  # drill tip of a blind hole
        shaft = min([x[2] for x in parts if x[1] - x[0] >= 0.6] or [main_[2]])
        thin = sum(f["z"][1] - f["z"][0] for f in q if f["wall"] is not None and f["wall"] < 2 * LINE - 0.02)
        out.append(dict(thin=round(thin, 1), centre=[round(float(v), 1) for v in q[0]["c"]], d=round(main_[2], 2), shaft=round(shaft, 2), depth=round(q[-1]["z"][1] - q[0]["z"][0], 1),
                        sections=[[round(float(v), 2) for v in x] for x in parts],
                        wall=round(w["wall"], 2) if w else None, wall_z=round(float(np.mean(w["z"])), 1) if w else None,
                        narrow=[[round(float(v), 2) for v in x] for x in narrow]))
    return [l for l in out if l["depth"] >= 0.6]


def pairs(parts):
    """Same hole pattern (count and distances) in two parts: probably belongs to the same screws."""
    G = []
    for name, (size, L) in parts.items():
        rest = sorted((l for l in L if l["shaft"] < 5.4), key=lambda l: l["shaft"])  # larger ones are head bores
        while rest:
            g = [l for l in rest if l["shaft"] - rest[0]["shaft"] < 0.06]
            rest = rest[len(g):]
            if 2 <= len(g) <= 24:
                ab = [np.linalg.norm(np.subtract(a["centre"], b["centre"])) for a, b in itertools.combinations(g, 2)]
                G.append((name, size, g[0]["shaft"], np.sort(ab), len(g)))
    for (n1, m1, d1, a1, k1), (n2, m2, d2, a2, k2) in itertools.combinations(G, 2):
        if n1 != n2 and k1 == k2 and np.abs(a1 - a2).max() < 0.3 and np.abs(np.subtract(m1, m2)).max() > 0.5:  # same outer size: a variant
            yield n1, d1, n2, d2, k1


def gcode(T, fil, extra):
    with tempfile.TemporaryDirectory() as d:
        m.save(d + "/part.stl", T)
        s, _, error = m.slice_raw(d + "/part.stl", fil, extra, fixed=True)
    if s is None:
        raise RuntimeError(f"slicer {error}")
    return s


def paths(s):
    """Per layer (z top, height) the printed lines without supports and brim."""
    x = y = z = 0.0
    h, new, feat, L = 0.2, True, "", {}
    for l in s.splitlines():
        if l.startswith("; Z_HEIGHT:"):
            z, new = round(float(l.split(":")[1]), 3), True
        elif l.startswith("; LAYER_HEIGHT:"):
            if new:  # bridges report another line height later in the same layer
                h, new = float(l.split(":")[1]), False
        elif l.startswith("; FEATURE:"):
            feat = l[11:].strip()
        elif l[:3] in ("G1 ", "G2 ", "G3 "):
            q = {a: float(b) for a, b in re.findall(r" ([XYEIJ])(-?[\d.]+)", l)}
            nx, ny = q.get("X", x), q.get("Y", y)
            if q.get("E", 0) > 0 and (nx, ny) != (x, y) and not re.search("Support|Brim|Skirt|Prime|Custom", feat):
                if l[1] == "1":
                    pts = [(x, y), (nx, ny)]
                else:
                    mx, my = x + q.get("I", 0), y + q.get("J", 0)
                    r, a, b = np.hypot(x - mx, y - my), np.arctan2(y - my, x - mx), np.arctan2(ny - my, nx - mx)
                    if l[1] == "3" and b <= a:
                        b += 2 * np.pi
                    if l[1] == "2" and b >= a:
                        b -= 2 * np.pi
                    pts = [(mx + r * np.cos(t), my + r * np.sin(t)) for t in np.linspace(a, b, max(3, int(abs(b - a) * r / 0.2)))]
                L.setdefault((z, round(h, 3)), []).append((feat, pts))
            x, y = nx, ny
    return L


def unprinted(T, L, at_most=120, px=0.1):
    """Spots on the contour with no path nearby: the wall is missing in the print."""
    from PIL import Image, ImageDraw
    P = np.concatenate([np.array(p) for k, b in L.items() for f, p in b if "Outer wall" in f])
    middle = (P.min(0) + P.max(0)) / 2
    lo, hi = T[:, :, :2].reshape(-1, 2).min(0) - 2, T[:, :, :2].reshape(-1, 2).max(0) + 2
    size = tuple(int(v) for v in np.ceil((hi - lo) / px))
    L, (z, h) = dict(L), max(L)  # heights without any path: everything is missing there, e.g. a thin wall on top
    while z + h < T[:, :, 2].max() - 0.05:
        z = round(z + h, 3)
        L[(z, h)] = []
    layers = sorted(L)[1:]  # the first layer is smaller because of the elephant foot compensation
    if len(layers) > at_most:
        layers = [layers[i] for i in np.linspace(0, len(layers) - 1, at_most).astype(int)]
    found, step = [], max(b[0] - a[0] for a, b in zip(layers, layers[1:])) if len(layers) > 1 else 0.2
    for z, h in layers:
        im = Image.new("1", size)
        dr = ImageDraw.Draw(im)
        for f, p in L[(z, h)]:
            q = [tuple(v) for v in (np.array(p) - middle - lo) / px]
            dr.line(q, fill=1, width=int(0.7 / px))
            for u, v in (q[0], q[-1]):  # round line ends, otherwise every sharp corner counts as a gap
                dr.ellipse([u - 0.35 / px, v - 0.35 / px, u + 0.35 / px, v + 0.35 / px], fill=1)
        B = np.array(im)
        S, N = section(T, z - h / 2)
        if not len(S):
            continue
        n = np.maximum(1, (np.linalg.norm(S[:, 1] - S[:, 0], axis=1) / 0.1).astype(int))
        i = np.repeat(np.arange(len(S)), n)
        t = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n) + 0.5) / n[i]
        Q = S[i, 0] + t[:, None] * (S[i, 1] - S[i, 0]) - 0.1 * N[i]  # 0.1 mm into the material
        g = ((Q - lo) / px).astype(int)
        empty = Q[~B[g[:, 1], g[:, 0]]]
        while len(empty):  # count connected spots one by one
            c = empty[0]
            for _ in range(3):
                near = np.linalg.norm(empty - c, axis=1) < 2.5
                c = empty[near].mean(0) if near.any() else c
            near |= np.linalg.norm(empty - empty[0], axis=1) < 0.3
            if near.sum() >= 10:
                p = empty[near]
                found.append((float(z), h, p[np.linalg.norm(p - c, axis=1).argmin()], near.sum() * 0.1))
            empty = empty[~near]
    spots = []
    for z, h, c, length in found:
        for o in spots:
            if np.linalg.norm(o["c"] - c) < 2.5 and z - o["z"][-1] < 1.6 * step + 0.01:  # connected height only
                o["z"].append(z)
                o["mm"] = max(o["mm"], length)
                if length >= o["mm"]:
                    o["zb"] = (z, h)
                break
        else:
            spots.append(dict(c=c, z=[z], mm=length, zb=(z, h)))
    for o in spots:
        o["high"] = o["z"][-1] - o["z"][0] + o["zb"][1]
    return sorted(spots, key=lambda o: -o["high"] * o["mm"]), middle


def draw(path, T, L, middle, o, span=9.0, k=50):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (int(2 * span * k),) * 2, "white")
    d = ImageDraw.Draw(im)
    g = lambda v: (float((v[0] - o["c"][0] + span) * k), float((span - v[1] + o["c"][1]) * k))
    colour = {"Outer wall": "#e07020", "Inner wall": "#e0b020", "Gap infill": "#50b050"}
    for f, p in L.get(o["zb"], []):
        d.line([g(v) for v in np.array(p) - middle], fill=colour.get(f, "#7090d0"), width=int(LINE * k))
    for s in section(T, o["zb"][0] - o["zb"][1] / 2)[0]:
        d.line([g(s[0]), g(s[1])], fill="black", width=2)
    d.ellipse([g(o["c"] + [-1.8, 1.8]), g(o["c"] + [1.8, -1.8])], outline="#b00000", width=5)
    im.save(path)


def check_part(path, o, extra):
    name, T = os.path.splitext(os.path.basename(path))[0], m.load(path)
    if not len(T):
        return name, None, ["ERROR no readable triangles in the STL"], []
    T = m.turn(T, "+z")
    out, n, everything, upright = [], mesh(T), [], []
    n["size"] = np.sort(np.ptp(T.reshape(-1, 3), axis=0))
    if n["open_edges"]:
        out.append(f"Mesh: {n['open_edges']} open edges")
    if len(n["bodies"]) > 1:
        out.append(f"Mesh: {len(n['bodies'])} separate bodies, sizes {n['bodies'][:4]} (intended? otherwise wrongly exported or not combined)")
    w = tilted(T)
    if w > 2:
        out.append(f"Lie: the largest flat face is tilted by {w:.0f} degrees, probably not exported in print orientation")
    for a in o.axes:
        U = T if a == "z" else m.turn(T, AXIS[a])
        L = holes(U)
        everything += L
        upright = L if a == "z" else upright
        groups = {}
        for l in L:
            groups.setdefault((l["d"], l["depth"], l["wall"] and round(l["wall"], 1), str(l["narrow"])), []).append(l)
        for g in sorted(groups.values(), key=lambda g: g[0]["wall"] if g[0]["wall"] is not None else 99):
            l, w = g[0], []
            if l["thin"] >= 0.6:  # flatter is usually only a chamfer
                w.append(f"WALL {l['wall']} mm at {a} {l['wall_z']}, under two lines over {l['thin']} mm depth" + (", under one line" if l["wall"] < LINE else ""))
            if l["narrow"]:
                w.append("NARROW SPOT " + ", ".join(f"D{x[2]} from {a} {x[0]} to {x[1]}" for x in l["narrow"]))
            if w or o.all:
                out.append(f"Hole {a}: {len(g)}x D{l['d']} depth {l['depth']} at {[x['centre'] for x in g[:4]]}: " + ("; ".join(w) or f"ok, wall {l['wall']}"))
    if o.paths:
        try:
            L = paths(gcode(T, o.fil, extra))
            spots, middle = unprinted(T, L)
            small = [x for x in spots if x["high"] < 0.5]  # one or two layers: usually a transition at a chamfer or countersink
            spots = [x for x in spots if x["high"] >= 0.5]
            # Classic drops walls under one line, Arachne usually prints them: change the setting or the shape?
            second = None
            if spots and "wall_generator" not in extra:
                second = unprinted(T, paths(gcode(T, o.fil, {**extra, "wall_generator": "arachne"})))[0]
            for x in spots:
                x["hole"] = any(np.linalg.norm(x["c"] - l["centre"]) < l["d"] / 2 + 1.2 and l["sections"][0][0] < x["z"][-1]
                                and l["sections"][-1][1] > x["z"][0] for l in upright)
                x["also"] = second is not None and any(y["high"] >= 0.5 and np.linalg.norm(x["c"] - y["c"]) < 2.5
                                                       and y["z"][0] <= x["z"][-1] and y["z"][-1] >= x["z"][0] for y in second)
            for x in spots[:6]:
                out.append(f"Paths: at ({x['c'][0]:.1f}, {x['c'][1]:.1f}) z {x['z'][0]:.1f} to {x['z'][-1]:.1f} the slicer does not print {x['mm']:.1f} mm of contour"
                           + (", at a hole" if x["hole"] else "") + (", not with Arachne either" if x["also"] else ", with Arachne it does" if second is not None else ""))
            if len(spots) > 6:
                out.append(f"Paths: {len(spots) - 6} more spots")
            if second is not None:
                new = [y for y in second if y["high"] >= 0.5 and not any(np.linalg.norm(x["c"] - y["c"]) < 2.5 for x in spots)]
                if new:
                    out.append(f"Paths: Arachne leaves out {len(new)} other spots instead, e.g. {new[0]['mm']:.1f} mm at ({new[0]['c'][0]:.1f}, {new[0]['c'][1]:.1f}) z {new[0]['z'][0]:.1f}")
                n_also, n_hole = sum(x["also"] for x in spots), sum(x["hole"] for x in spots)
                out.append(f"Paths in total: {len(spots)} spots missing with the profile's setting, {n_also} of them with Arachne too; {n_hole} at a hole"
                           + (" (Arachne prints only a thin line there: change the shape if the hole carries load)" if n_hole else ""))
            if small and o.all:
                out.append(f"Paths: {len(small)} spots in only one or two layers, usually harmless")
            if spots and o.images:
                os.makedirs(o.images, exist_ok=True)
                draw(os.path.join(o.images, name + ".png"), T, L, middle, spots[0])
        except RuntimeError as e:
            out.append(f"ERROR {e}")
    return name, n, out, everything


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("stl", nargs="+")
    a.add_argument("--axes", default="xyz", choices=["xyz", "z"])
    a.add_argument("--paths", action="store_true")
    a.add_argument("--fil", default="petg", choices=["petg", "pla", "tpu"])
    a.add_argument("--set", action="append", default=[], metavar="K=V")
    a.add_argument("--images", metavar="FOLDER")
    a.add_argument("--all", action="store_true", help="also show holes without findings")
    o = a.parse_args()
    extra = dict(x.split("=", 1) for x in o.set)
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda f: check_part(f, o, extra), o.stl))
    for name, n, out, _ in results:
        print(name + ("" if out else ": nothing found"))
        for z in out:
            print("  " + z)
    for n1, d1, n2, d2, k in pairs({e[0]: (e[1]["size"], e[3]) for e in results if e[1]}):
        t = "CHECK almost the same width, right only with a nut or pin" if abs(d1 - d2) < 0.4 else "ok"
        print(f"Pair: {k} holes, {n1} D{d1} and {n2} D{d2}: {t}")
    sys.exit(any(z.startswith("ERROR") for e in results for z in e[2]))


if __name__ == "__main__":
    main()
