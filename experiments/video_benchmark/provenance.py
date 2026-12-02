"""Local, read-only provenance collection for benchmark artifacts."""

import hashlib
import importlib.metadata
import platform
import subprocess
import sys
from pathlib import Path


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def environment(cv2_module=None):
    packages = {}
    for distribution, key in (
        ("ultralytics", "ultralytics"), ("opencv-python", "opencv-python"),
        ("torch", "torch"), ("numpy", "numpy"), ("psutil", "psutil"),
        ("nvidia-ml-py", "pynvml"),
    ):
        try:
            packages[key] = importlib.metadata.version(distribution)
        except importlib.metadata.PackageNotFoundError:
            packages[key] = None
    if cv2_module is not None:
        packages["cv2_runtime"] = getattr(cv2_module, "__version__", "synthetic-test-double")
    return {
        "python": sys.version,
        "python_version": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": packages,
    }


def code_provenance():
    root = Path(__file__).resolve().parent
    hashes = {
        path.name: sha256_file(path)
        for path in sorted(root.glob("*.py"))
        if not path.name.startswith("test_") and path.name != "fakes.py"
    }
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root.parents[1],
            check=True, capture_output=True, text=True, timeout=5,
        )
        commit = completed.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = None
    return {"module_version": None, "git_commit": commit, "code_sha256": hashes}
