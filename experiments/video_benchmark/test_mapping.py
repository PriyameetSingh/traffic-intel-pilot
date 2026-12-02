import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MAPPING_PATH = ROOT / "experiments" / "indian_vehicle_zero_shot" / "model_mappings.json"


class ClassMappingTests(unittest.TestCase):
    def test_uvh_and_unmapped_labels_are_preserved_exactly(self):
        try:
            from experiments.video_benchmark.mapping import ClassMapper
        except ModuleNotFoundError as error:
            self.fail(f"PR2 class mapper is missing: {error}")
        mapper = ClassMapper.load(MAPPING_PATH, "uvh26")
        names = {index: entry["model_label"] for index, entry in mapper.entries.items()}
        names[42] = "Unmapped Exact Label"
        self.assertEqual("Three-wheeler", mapper.label(6, names))
        self.assertEqual("Others", mapper.label(13, names))
        self.assertEqual("Unmapped Exact Label", mapper.label(42, names))

    def test_known_mapping_disagreement_with_weights_is_rejected(self):
        from experiments.video_benchmark.mapping import ClassMapper

        mapper = ClassMapper.load(MAPPING_PATH, "uvh26")
        names = {index: entry["model_label"] for index, entry in mapper.entries.items()}
        names[6] = "person"
        with self.assertRaisesRegex(ValueError, "class 6.*Three-wheeler.*person"):
            mapper.validate_names(names)


if __name__ == "__main__":
    unittest.main()
