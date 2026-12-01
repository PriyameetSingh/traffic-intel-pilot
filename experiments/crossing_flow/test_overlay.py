"""Synthetic gate-overlay CLI test."""

from copy import deepcopy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET

from experiments.crossing_flow.overlay import main, render_gate_overlay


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

    def test_same_line_entry_exit_are_separated_readably_without_changing_source_geometry(self):
        config = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        entry, exit_gate = config["gates"]
        entry.update({
            "gate_id": 'north_<in>&"',
            "arm_id": "North & <main>",
            "start": [100, 100],
            "end": [300, 100],
            "inward_sign": 1,
            "hysteresis_px": 5.0,
        })
        exit_gate.clear()
        exit_gate.update(deepcopy(entry))
        exit_gate.update({"gate_id": 'north_<out>&"', "movement": "exit"})
        config.update({
            "camera_view": '<Camera & "Preset">',
            "config_version": 'v<1>&"review"',
        })
        physical_config = deepcopy(config)

        def coordinates(element):
            return tuple(float(element.attrib[name]) for name in ("x1", "y1", "x2", "y2"))

        with TemporaryDirectory() as directory:
            output = Path(directory) / "paired-gates.svg"
            render_gate_overlay(config, output, width=1920, height=1080)
            self.assertEqual(physical_config, config, "display offsets must not mutate physical config")
            svg = output.read_text(encoding="utf-8")
            root = ET.fromstring(svg)

        elements = list(root.iter())
        gates = {
            element.attrib["data-gate-id"]: element
            for element in elements if element.attrib.get("data-role") == "gate"
        }
        entry_line = gates['north_<in>&"']
        exit_line = gates['north_<out>&"']
        self.assertNotEqual(
            coordinates(entry_line), coordinates(exit_line),
            "same-line entry/exit gates must not render at identical coordinates",
        )
        self.assertEqual((100.0, 92.0, 300.0, 92.0), coordinates(entry_line))
        self.assertEqual((100.0, 108.0, 300.0, 108.0), coordinates(exit_line))
        for line in (entry_line, exit_line):
            self.assertEqual("#22c55e" if line is entry_line else "#f97316", line.attrib["stroke"])
            self.assertEqual(
                {"x1": "100", "y1": "100", "x2": "300", "y2": "100"},
                {key: line.attrib[f"data-source-{key}"] for key in ("x1", "y1", "x2", "y2")},
            )

        arrows = {
            element.attrib["data-gate-id"]: element
            for element in elements if element.attrib.get("data-role") == "direction"
        }
        self.assertEqual((200.0, 92.0, 200.0, 152.0), coordinates(arrows['north_<in>&"']))
        self.assertEqual((200.0, 108.0, 200.0, 48.0), coordinates(arrows['north_<out>&"']))
        for arrow in arrows.values():
            self.assertAlmostEqual(60.0, math.dist(
                (float(arrow.attrib["x1"]), float(arrow.attrib["y1"])),
                (float(arrow.attrib["x2"]), float(arrow.attrib["y2"])),
            ))

        buffers = {}
        for element in elements:
            if element.attrib.get("data-role") == "hysteresis":
                buffers.setdefault(element.attrib["data-gate-id"], set()).add(coordinates(element)[1])
        self.assertEqual({87.0, 97.0}, buffers['north_<in>&"'])
        self.assertEqual({103.0, 113.0}, buffers['north_<out>&"'])

        labels = {
            (element.text or "").split(" | ", 1)[0]: element
            for element in elements
            if element.tag.endswith("text") and " | " in (element.text or "")
            and not element.attrib.get("data-role")
        }
        entry_label = labels['north_<in>&"']
        exit_label = labels['north_<out>&"']
        self.assertEqual("18", entry_label.attrib["font-size"])
        self.assertEqual("18", exit_label.attrib["font-size"])
        self.assertEqual(("206", "72"), (entry_label.attrib["x"], entry_label.attrib["y"]))
        self.assertEqual(("206", "128"), (exit_label.attrib["x"], exit_label.attrib["y"]))

        title = next(element for element in elements if element.attrib.get("data-role") == "overlay-title")
        self.assertEqual("22", title.attrib["font-size"])
        legend = " ".join(
            element.text or "" for element in elements
            if element.attrib.get("data-role") == "legend"
        ).lower()
        self.assertIn("green = entry toward junction", legend)
        self.assertIn("orange = exit away from junction", legend)
        self.assertIn("dashed = hysteresis", legend)
        self.assertIn("paired lines are separated only for readability", legend)
        self.assertIn('<Camera & "Preset">', title.text or "")
        self.assertIn('v<1>&"review"', title.text or "")
        self.assertNotIn('<Camera & "Preset">', svg)
        self.assertNotIn("north_<in>", svg)

    def test_partially_offscreen_gate_places_direction_and_label_on_visible_segment(self):
        config = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        gate = deepcopy(config["gates"][0])
        gate.update({
            "gate_id": "nh_entry",
            "arm_id": "National Highway",
            "start": [1198.7, 731.0],
            "end": [2905.2, 1234.1],
        })
        hidden = deepcopy(gate)
        hidden.update({
            "gate_id": "hidden_entry",
            "start": [2000.0, 200.0],
            "end": [2100.0, 300.0],
        })
        config["gates"] = [gate, hidden]
        physical_config = deepcopy(config)

        with TemporaryDirectory() as directory:
            output = Path(directory) / "partially-offscreen-gate.svg"
            render_gate_overlay(config, output, width=1920, height=1080)
            root = ET.parse(output).getroot()

        self.assertEqual(physical_config, config, "placement clipping must not mutate source geometry")
        elements = list(root.iter())
        gates = {
            element.attrib["data-gate-id"]: element
            for element in elements if element.attrib.get("data-role") == "gate"
        }
        self.assertEqual(
            {"x1": "1198.7", "y1": "731", "x2": "2905.2", "y2": "1234.1"},
            {key: gates["nh_entry"].attrib[key] for key in ("x1", "y1", "x2", "y2")},
            "clipping is for placement only and must not shorten the displayed gate",
        )
        self.assertEqual(
            {"x1": "1198.7", "y1": "731", "x2": "2905.2", "y2": "1234.1"},
            {key: gates["nh_entry"].attrib[f"data-source-{key}"] for key in ("x1", "y1", "x2", "y2")},
        )

        arrows = {
            element.attrib["data-gate-id"]: element
            for element in elements if element.attrib.get("data-role") == "direction"
        }
        self.assertIn("nh_entry", arrows)
        arrow = arrows["nh_entry"]
        visible_end_y = 731.0 + (1920.0 - 1198.7) * (1234.1 - 731.0) / (2905.2 - 1198.7)
        expected_reference = ((1198.7 + 1920.0) / 2, (731.0 + visible_end_y) / 2)
        self.assertAlmostEqual(expected_reference[0], float(arrow.attrib["x1"]), delta=0.001)
        self.assertAlmostEqual(expected_reference[1], float(arrow.attrib["y1"]), delta=0.001)
        for x_name, y_name in (("x1", "y1"), ("x2", "y2")):
            self.assertGreaterEqual(float(arrow.attrib[x_name]), 0.0)
            self.assertLessEqual(float(arrow.attrib[x_name]), 1920.0)
            self.assertGreaterEqual(float(arrow.attrib[y_name]), 106.0)
            self.assertLessEqual(float(arrow.attrib[y_name]), 1080.0)
        self.assertEqual({"nh_entry"}, set(arrows), "an invisible segment must not create direction geometry")

        labels = {
            (element.text or "").split(" | ", 1)[0]: element
            for element in elements
            if element.tag.endswith("text") and " | " in (element.text or "")
            and not element.attrib.get("data-role")
        }
        self.assertEqual({"nh_entry"}, set(labels), "an invisible segment must not create a floating label")
        label = labels["nh_entry"]
        font_size = float(label.attrib["font-size"])
        estimated_width = len(label.text or "") * font_size * 0.6
        label_x = float(label.attrib["x"])
        label_y = float(label.attrib["y"])
        self.assertEqual("end", label.attrib.get("text-anchor"), "right-edge overflow must use end anchoring")
        text_left = label_x - estimated_width if label.attrib.get("text-anchor") == "end" else label_x
        text_right = label_x if label.attrib.get("text-anchor") == "end" else label_x + estimated_width
        self.assertGreaterEqual(text_left, 0.0)
        self.assertLessEqual(text_right, 1920.0)
        self.assertGreaterEqual(label_y - font_size, 106.0)
        self.assertLessEqual(label_y, 1080.0)


if __name__ == "__main__":
    unittest.main()
