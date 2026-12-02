"""Model-specific class labels; never substitute a guessed traffic class."""

import json
from pathlib import Path


class ClassMapper:
    def __init__(self, model_key, entries, source_sha256):
        self.model_key = model_key
        self.entries = entries
        self.source_sha256 = source_sha256

    @classmethod
    def load(cls, path, model_key):
        import hashlib

        raw = Path(path).read_bytes()
        document = json.loads(raw)
        try:
            classes = document["models"][model_key]["classes"]
        except KeyError as error:
            raise ValueError(f"no mandatory class mapping for model {model_key!r}") from error
        entries = {int(key): dict(value) for key, value in classes.items()}
        return cls(model_key, entries, hashlib.sha256(raw).hexdigest())

    def validate_names(self, model_names):
        normalized = {
            int(key): str(value) for key, value in model_names.items()
        } if isinstance(model_names, dict) else {
            index: str(value) for index, value in enumerate(model_names)
        }
        for class_id, entry in self.entries.items():
            expected = entry["model_label"]
            actual = normalized.get(class_id)
            if actual is not None and actual != expected:
                raise ValueError(
                    f"class {class_id} mapping/model mismatch for {self.model_key}: "
                    f"configured {expected!r}, weights report {actual!r}"
                )
        return normalized

    def label(self, class_id, model_names):
        entry = self.entries.get(int(class_id))
        if entry is not None:
            return entry["model_label"]
        if isinstance(model_names, dict) and int(class_id) in model_names:
            return str(model_names[int(class_id)])
        if isinstance(model_names, (list, tuple)) and 0 <= int(class_id) < len(model_names):
            return str(model_names[int(class_id)])
        return str(class_id)
