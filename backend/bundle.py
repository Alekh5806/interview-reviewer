"""Build same-origin assets with one cache namespace covering modules, fonts and camera files."""

from hashlib import sha256
from pathlib import Path
import re

from .config import PROJECT_ROOT
from .install_vision import ASSETS, TARGET

FRONTEND = PROJECT_ROOT / "frontend"
PAGES = {"login", "selection", "instruction", "interview", "result", "history"}
MODULES = PAGES | {"api", "media", "presence", "vision-worker", "ui"}
DESIGN = {
    "start.css",
    "studio.css",
    "reports.css",
    "theme.js",
    "logo.svg",
    "icons.svg",
    "wave.svg",
    "inter.woff2",
    "plus-jakarta-sans.woff2",
    "jetbrains-mono.woff2",
}
# Absolute references in HTML attributes, JS literals and CSS url(). Relative imports
# inherit the containing module's prefix. HTML navigation and API calls remain stable.
REFERENCE = re.compile(r"""(?<=["'(])/(?=assets/|camera(?:/|['"])|[\w-]+\.(?:js|css)['"])""")


def build(destination, camera=TARGET):
    sources = {f"{name}.html" for name in PAGES} | {f"{name}.js" for name in MODULES}
    sources |= {"practice.css"} | {f"assets/{name}" for name in DESIGN}
    sources.update(f"assets/{name}-LICENSE.txt" for name in ("inter", "plus-jakarta-sans", "jetbrains-mono"))
    digest = sha256(Path(__file__).read_bytes())
    for root, names in ((FRONTEND, sources), (camera, ASSETS)):
        for name in sorted(names):
            digest.update(name.encode())
            digest.update(sha256((root / name).read_bytes()).digest())
    version = digest.hexdigest()[:24]
    destination.mkdir(parents=True, exist_ok=False)
    for name in sources:
        content = (FRONTEND / name).read_bytes()
        output = destination / name
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.suffix in {".html", ".js", ".css"}:
            content = REFERENCE.sub(f"/static/{version}/", content.decode()).encode()
        output.write_bytes(content)
    (destination / "release.txt").write_text(version, encoding="ascii")
    return version


if __name__ == "__main__":
    print(build(PROJECT_ROOT / "dist" / "frontend"))
