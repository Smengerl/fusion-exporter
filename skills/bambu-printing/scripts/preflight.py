#!/usr/bin/env python3
"""Check a sliced print file and take out its pictures, for the question before a print.

preflight.py FILE.3mf --out FOLDER

Writes plate_1.png and top_1.png to the folder and prints name, parts with their settings, nozzle, filament, time and
weight as JSON. Printer state, loaded filament and camera are not in the file: read them with the bambu-printers connector.
Exit: 0 fine, 1 do not print (field "errors"), 2 not a usable print file
"""
import argparse, json, re, sys, zipfile
from pathlib import Path
import slice_plate

PICTURES = ("plate_1.png", "top_1.png")


class Error(Exception):
    pass


def preflight(file, out):
    file, out = Path(file), Path(out)
    try:
        with zipfile.ZipFile(file) as z:
            info = z.read("Metadata/slice_info.config").decode()
            model = z.read("Metadata/model_settings.config").decode()
            pictures = {n: z.read("Metadata/" + n) for n in PICTURES}
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        raise Error(f"{file}: not a sliced print file with preview ({e})")
    value = lambda k: re.search(rf'key="{k}" value="([^"]*)"', info)[1]
    filaments = [dict(re.findall(r'(\w+)="([^"]*)"', f)) for f in re.findall(r"<filament ([^>]*)>", info)]
    pla = any(f.get("id") == "1" and f.get("type") == "PLA" for f in filaments)    # PLA interface from the left nozzle
    settings = {n: dict(re.findall(r'<metadata key="(\w+)" value="([^"]*)"', body)) for n, body in
                re.findall(r'<object id="\d+">\s*<metadata key="name" value="([^"]+)\.stl"/>(.*?)<part ', model, re.S)}
    parts = {}
    for name in re.findall(r'<object identify_id="\d+" name="([^"]+?)\.stl"', info):
        p = re.sub(r"^t\d+_", "", name)
        own = {k: v for k, v in settings.get(name, {}).items() if k != "extruder"}
        parts.setdefault(p, {"part": p, "count": 0, "settings": own})["count"] += 1
    if not parts:    # with one object Bambu Studio names none in slice_info
        parts = {n: {"part": re.sub(r"^t\d+_", "", n), "count": 1, "settings": {k: v for k, v in s.items() if k != "extruder"}} for n, s in settings.items()}
    out.mkdir(parents=True, exist_ok=True)
    for n, data in pictures.items():
        (out / n).write_bytes(data)
    nozzles = sorted(set(re.findall(r'<nozzle id="\d+" extruder_id="(\d+)"', info)))
    return {"name": file.stem, "parts": list(parts.values()), "nozzles": [{"1": "left", "2": "right"}.get(n, n) for n in nozzles],
            "filament": [f"{f.get('type')} {f.get('tray_info_idx')}" for f in filaments], "minutes": round(int(value("prediction")) / 60),
            "grams": float(value("weight")), "pictures": [str((out / n).resolve()) for n in PICTURES],
            "errors": slice_plate.check_info(info, pla)}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file"); a.add_argument("--out", required=True); o = a.parse_args()
    try:
        r = preflight(o.file, o.out)
    except Error as e:
        print(e); return 2
    print(json.dumps(r, indent=1, ensure_ascii=False))
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
