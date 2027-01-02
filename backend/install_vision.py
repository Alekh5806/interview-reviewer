"""Install verified browser-only dependencies at build time. No camera access."""
import base64
import hashlib
import io
import tarfile
from pathlib import Path

import requests

from .config import PROJECT_ROOT

TARGET = PROJECT_ROOT / ".cache" / "camera"
VISION = "https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-1.5.0.tgz"
MODEL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
FILES = ("vision_bundle.mjs", "wasm/vision_wasm_module_internal.js", "wasm/vision_wasm_module_internal.wasm",
         "LICENSE", "NOTICE")
ASSETS = {Path(name).name for name in FILES} | {"face_landmarker.task"}


def download(url, algorithm, digest):
    response = requests.get(url, timeout=(8, 90))
    response.raise_for_status()
    if hashlib.new(algorithm, response.content).digest() != digest:
        raise RuntimeError("Downloaded camera dependency failed integrity verification")
    return response.content


def install():
    archive = download(VISION, "sha512", base64.b64decode(
        "xO/MMBsBGxJAdFMWOh4B95tPC4sP1p7qIYL3M3Is69r/h7/Vc0dfYAj4+MQRXQDG8TwwPzflgldiH/2FGrX6EQ=="))
    model = download(MODEL, "sha256", bytes.fromhex("64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"))
    TARGET.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as bundle:
        for name in FILES:
            (TARGET / Path(name).name).write_bytes(bundle.extractfile("package/" + name).read())
    (TARGET / "face_landmarker.task").write_bytes(model)
    print("Camera assets installed.")


if __name__ == "__main__":
    install()
