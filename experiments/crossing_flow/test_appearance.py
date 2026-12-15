import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import json

from PIL import Image

from .appearance import crop, descriptor, rank, similarity


class AppearanceTest(unittest.TestCase):
    def test_colour_and_layout(self):
        im = Image.new("RGB", (40, 60), "red")
        im.paste("blue", (0, 0, 40, 30))
        f = descriptor(im)
        self.assertAlmostEqual(similarity(f, f), 1)
        self.assertLess(similarity(f, descriptor(im.rotate(180))), .95)

    def test_tall_camera_excludes_marker(self):
        sheet = Image.new("RGB", (1170, 1520))
        sheet.paste("yellow", (349, 105, 360, 116))
        event = dict(cam="ALLENGANJ_BOX1", crossing_px=[812, 1013])
        result = crop(sheet, (0, 0), event, [0, 0, 200, 300])
        self.assertIsNone(result.getbbox())

    def test_rival_must_share_destination_camera_and_group(self):
        with TemporaryDirectory() as tmp:
            pairs, crops = [], {}
            for i, (cam, group) in enumerate([("a","x"), ("a","x"), ("b","x"), ("a","y")]):
                pairs.append({s: dict(cam=cam, rollup=group, event_id=str(i)+s)
                              for s in ("entry", "exit")})
                for j in (0, 1):
                    crops[i,j] = Image.new("RGB", (24, 32), "blue" if (i,j)==(0,1) else "red")
            rank(Path(tmp), pairs, crops)
            rows = {r["case"]: r for r in json.loads((Path(tmp)/"appearance.json").read_text())}
            self.assertEqual(rows[1]["rival"], 2)
            self.assertLess(rows[1]["margin"], 0)
            self.assertIsNone(rows[3]["margin"])
            self.assertIsNone(rows[4]["margin"])
            self.assertTrue(all(r["status"] == "unverified" for r in rows.values()))
