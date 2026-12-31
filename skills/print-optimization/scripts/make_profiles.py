#!/usr/bin/env python3
"""Write the flat H2D profiles the scripts slice with, from the installed Bambu Studio.

make_profiles.py [--out FOLDER]     default: $PRINT_CHAIN_CONFIG/profiles or ~/.config/print-chain/profiles

Bambu Studio's presets inherit from each other; its command line needs them resolved.
"""
import argparse, json, os, sys
from pathlib import Path

STUDIO = Path(os.environ.get("BAMBU_STUDIO_PATH", "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"))
ROOT = STUDIO.parent.parent / "Resources/profiles/BBL"
CONFIG = Path(os.environ.get("PRINT_CHAIN_CONFIG", Path.home() / ".config/print-chain"))
PRESETS = {  # file: (kind, preset name, extra values)
    "machine_h2d": ("machine", "Bambu Lab H2D 0.4 nozzle", {}),
    "process_020": ("process", "0.20mm Standard @BBL H2D", {"curr_bed_type": "Textured PEI Plate"}),
    "petg": ("filament", "Bambu PETG HF @BBL H2D 0.4 nozzle", {}),
    "pla": ("filament", "Bambu PLA Basic @BBL H2D", {}),
    "tpu": ("filament", "Bambu TPU 95A HF @BBL H2D 0.4 nozzle", {}),
}
OWN = ("name", "type", "instantiation", "from", "setting_id")  # an included template must not overwrite these


def flat(kind, name, root=ROOT):
    """One preset with everything it inherits and includes."""
    d = json.loads((root / kind / f"{name}.json").read_text(encoding="utf-8"))
    m = flat(kind, d["inherits"], root) if d.get("inherits") else {}
    for i in d.get("include", []):
        m.update({k: v for k, v in flat(kind, i, root).items() if k not in OWN})
    m.update(d)
    return m


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--out", default=str(CONFIG / "profiles"))
    out = Path(a.parse_args().out)
    if not ROOT.is_dir():
        sys.exit(f"Bambu Studio profiles not found in {ROOT}; set BAMBU_STUDIO_PATH")
    out.mkdir(parents=True, exist_ok=True)
    for file, (kind, name, extra) in PRESETS.items():
        d = {k: v for k, v in flat(kind, name).items() if k not in ("inherits", "include")}
        (out / f"{file}.json").write_text(json.dumps({**d, **extra}), encoding="utf-8")
        print(f"{file}.json  <- {name}")


if __name__ == "__main__":
    main()
