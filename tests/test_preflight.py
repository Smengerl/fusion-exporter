"""python3 tests/test_preflight.py   (needs numpy)"""
import sys, tempfile, unittest, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/bambu-printing/scripts"))
import preflight

INFO = """<config><plate>
<metadata key="prediction" value="1561"/><metadata key="weight" value="6.42"/><metadata key="outside" value="false"/>
<object identify_id="8" name="t1_lid.stl"/><object identify_id="9" name="t2_lid.stl"/>
<filament id="2" tray_info_idx="GFG99" type="PETG" used_g="6.42"/>
<nozzle id="1" extruder_id="%s" nozzle_diameter="0.4"/>
</plate></config>"""
SETTINGS = """<config><object id="1"><metadata key="name" value="t1_lid.stl"/><metadata key="wall_loops" value="3"/>
<metadata key="extruder" value="2"/><part id="1"/></object></config>"""


class Preflight(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)

    def make(self, nozzle="2", skip=()):
        f = self.d / "box.3mf"
        files = {"Metadata/plate_1.png": b"plate", "Metadata/top_1.png": b"top", "Metadata/slice_info.config": INFO % nozzle,
                 "Metadata/model_settings.config": SETTINGS}
        with zipfile.ZipFile(f, "w") as z:
            for n, data in files.items():
                if n not in skip:
                    z.writestr(n, data)
        return f

    def test_pictures_and_values(self):
        r = preflight.preflight(self.make(), self.d / "out")
        self.assertEqual([Path(p).read_bytes() for p in r["pictures"]], [b"plate", b"top"])
        self.assertEqual((r["name"], r["minutes"], r["grams"], r["errors"]), ("box", 26, 6.42, []))
        self.assertEqual(r["parts"], [{"part": "lid", "count": 2, "settings": {"wall_loops": "3"}}])
        self.assertEqual((r["nozzles"], r["filament"]), (["right"], ["PETG GFG99"]))

    def test_missing_picture(self):
        with self.assertRaises(preflight.Error):
            preflight.preflight(self.make(skip=("Metadata/top_1.png",)), self.d / "out")

    def test_wrong_file_name(self):
        with self.assertRaises(preflight.Error):
            preflight.preflight(self.d / "other.3mf", self.d / "out")

    def test_wrong_nozzle(self):
        self.assertTrue(preflight.preflight(self.make(nozzle="1"), self.d / "out")["errors"])


if __name__ == "__main__":
    unittest.main()
