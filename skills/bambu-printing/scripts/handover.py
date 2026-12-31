#!/usr/bin/env python3
"""Hand a print file over to Bambu Connect. Does not start a print.

handover.py FILE.3mf [--name NAME]

Starts Bambu Connect first if it is not running: a hand over during the start gets lost.
Exit 0 only means "sent". Then confirm the dialog "Import file" in the window and compare the values printed
below, only then the file has arrived.
Exit 1: not sent, the reason is given.
"""
import argparse, re, subprocess, sys, time, zipfile
from pathlib import Path
from urllib.parse import quote

APP = "Bambu Connect"
WINDOW = """ObjC.import('CoreGraphics'); ObjC.bindFunction('CGWindowListCopyWindowInfo', ['id', ['int', 'int']]);
ObjC.deepUnwrap($.CGWindowListCopyWindowInfo(0, 0)).filter(w => w.kCGWindowOwnerName == '%s' && w.kCGWindowLayer == 0 && w.kCGWindowBounds.Height > 200).length""" % APP


def out(*a):
    return subprocess.run(a, capture_output=True, text=True, timeout=30).stdout.strip()


def window():
    return out("osascript", "-l", "JavaScript", "-e", WINDOW) not in ("", "0")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("file"); a.add_argument("--name"); o = a.parse_args()
    f = Path(o.file).expanduser().resolve()
    if not f.is_file(): sys.exit(f"File missing: {f}")
    z = zipfile.ZipFile(f)
    if "Metadata/plate_1.gcode" not in z.namelist(): sys.exit("The file is not sliced, Bambu Connect will not take it")
    i = z.read("Metadata/slice_info.config").decode(); w = lambda k: re.search(rf'key="{k}" value="([^"]*)"', i)[1]
    if '"CGSSessionScreenIsLocked"=Yes' in out("ioreg", "-n", "Root", "-d1"):
        sys.exit("The screen is locked: ask the user to unlock it, then call again")
    if not subprocess.run(["pgrep", "-x", APP], capture_output=True).stdout or not window():
        print(f"starting {APP}"); subprocess.run(["open", "-a", APP], check=True)
        end = time.time() + 40
        while not window():
            if time.time() > end: sys.exit(f"{APP} shows no window after 40 s")
            time.sleep(1)
        time.sleep(8)              # the window is there before the page inside it
    name = o.name or f.stem; s = int(w("prediction"))
    subprocess.run(["open", f"bambu-connect://import-file?path={quote(str(f), safe='')}&name={quote(name)}&version=1.0.0"], check=True)
    print(f"sent, not confirmed yet. The window must show: {name}.3mf | H2D | {s // 3600}h{s % 3600 // 60}m | {float(w('weight')):.2f}g")


if __name__ == "__main__":
    main()
