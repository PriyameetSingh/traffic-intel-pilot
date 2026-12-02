import json
import unittest
from pathlib import Path


MAPPING_PATH = Path(__file__).resolve().parent / "model_mappings.json"


class ModelMappingTests(unittest.TestCase):
    def load_models(self):
        self.assertTrue(MAPPING_PATH.is_file(), "model mapping config is missing")
        return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))["models"]

    def test_uvh_has_all_ids_including_three_wheeler_without_fake_classes(self):
        uvh = self.load_models()["uvh26"]["classes"]
        self.assertEqual(set(uvh), {str(class_id) for class_id in range(14)})
        self.assertEqual(uvh["6"]["model_label"], "Three-wheeler")
        self.assertEqual(uvh["6"]["operational_class"], "three_wheeler")
        self.assertEqual(uvh["6"]["rollup"], "passenger")
        self.assertIsNone(uvh["13"]["operational_class"])
        self.assertIsNone(uvh["13"]["rollup"])

        labels = " ".join(
            str(value).lower().replace("_", "-")
            for entry in uvh.values()
            for value in (entry["model_label"], entry["operational_class"])
            if value is not None
        )
        self.assertNotIn("person", labels)
        self.assertNotIn("cycle-rickshaw", labels)

    def test_official_uvh_checkpoint_names_match_mapping_without_inference(self):
        from ultralytics import YOLO

        weights_path = MAPPING_PATH.parents[2] / "models" / "uvh26" / "UVH-26-MV-YOLOv11-S.pt"
        self.assertTrue(weights_path.is_file(), f"official UVH checkpoint is missing: {weights_path}")
        model = YOLO(str(weights_path), task="detect")
        actual_names = {
            int(class_id): str(label) for class_id, label in model.names.items()
        } if isinstance(model.names, dict) else {
            class_id: str(label) for class_id, label in enumerate(model.names)
        }
        expected_names = {
            int(class_id): entry["model_label"]
            for class_id, entry in self.load_models()["uvh26"]["classes"].items()
        }
        self.assertEqual(expected_names, actual_names)

    def test_coco_retains_person_and_supported_vehicle_mappings(self):
        models = self.load_models()
        self.assertIn("coco", models)
        coco = models["coco"]["classes"]
        expected = {
            "0": ("person", "person", "other"),
            "1": ("bicycle", "bicycle", "personal"),
            "2": ("car", "car", "personal"),
            "3": ("motorcycle", "motorcycle", "personal"),
            "5": ("bus", "bus", "passenger"),
            "7": ("truck", "truck", "goods"),
        }
        self.assertEqual(set(coco), set(expected))
        for class_id, values in expected.items():
            self.assertEqual(
                (coco[class_id]["model_label"], coco[class_id]["operational_class"], coco[class_id]["rollup"]),
                values,
            )


if __name__ == "__main__":
    unittest.main()
