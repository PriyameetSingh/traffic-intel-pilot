"""Synthetic gate-overlay CLI test."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from experiments.crossing_flow.overlay import main


ROOT = Path(__file__).parent


class OverlayTests(unittest.TestCase):
    def test_overlay_cli_writes_reviewable_gate_geometry_and_directions(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "gates.svg"
            status = main([
                "--config", str(ROOT / "config.example.json"),
                "--output", str(output), "--width", "320", "--height", "240",
            ])
            self.assertEqual(0, status)
            root = ET.parse(output).getroot()
            self.assertEqual(("320", "240"), (root.attrib["width"], root.attrib["height"]))
            elements = list(root.iter())
            gates = [element for element in elements if element.attrib.get("data-role") == "gate"]
            arrows = [element for element in elements if element.attrib.get("data-role") == "direction"]
            buffers = [element for element in elements if element.attrib.get("data-role") == "hysteresis"]
            rois = [element for element in elements if element.attrib.get("data-role") == "movement-roi"]
            self.assertEqual({"north_in", "south_out"}, {element.attrib["data-gate-id"] for element in gates})
            self.assertEqual(2, len(arrows))
            self.assertEqual(4, len(buffers))
            self.assertEqual(1, len(rois))
            text = " ".join(element.text or "" for element in elements)
            self.assertIn("synthetic-v1", text)
            self.assertIn("North entry", text)


if __name__ == "__main__":
    unittest.main()
