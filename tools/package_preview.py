"""Build a reproducible AMP Storage Tools preview with only distributed files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "LICENSE", "README.md", "collect.py", "config.example.json", "configure.py", "nginx-example.conf",
    "extension/addons.js", "extension/browser.js", "extension/manifest.json", "extension/popup.css",
    "extension/popup.html", "extension/popup.js", "extension/settings.js",
    "panel/addons.js", "panel/panel.js", "panel/popup.css", "panel/popup.js",
)


def load(path):
    result = subprocess.run(["git", "cat-file", "blob", f"HEAD:{path}"], cwd=ROOT,
                            capture_output=True, check=True, timeout=10)
    if not 0 < len(result.stdout) <= 512 * 1024:
        raise ValueError(f"Preview file exceeds its expected size: {path}")
    return result.stdout


def automatic_tag(previous, current):
    """Select the first preview only for a monotonic manifest version bump."""
    if not all(isinstance(version, str) and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version)
               for version in (previous, current)):
        raise ValueError("Expected three canonical manifest version parts.")
    old, new = (tuple(map(int, value.split("."))) for value in (previous, current))
    if new < old:
        raise ValueError("The published preview version cannot go backwards.")
    return f"v{current}-preview.1" if new > old else ""


def build(output, tag=None):
    files = {path: load(path) for path in FILES}
    manifest = json.loads(files["extension/manifest.json"])
    version = manifest["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("The manifest must have a three-part version.")
    if tag and not re.fullmatch(rf"v{re.escape(version)}-preview\.[1-9][0-9]*", tag):
        raise ValueError("The release tag must match the manifest version and have a new preview number.")
    if (manifest["manifest_version"] != 3 or manifest.get("permissions") != ["storage"]
            or manifest.get("host_permissions") != ["https://amp.example.invalid/*"]
            or files["extension/settings.js"].decode().strip() != "export const ampOrigin = 'https://amp.example.invalid';"):
        raise ValueError("The shipped extension must request only the placeholder origin and storage.")
    output.mkdir(parents=True, exist_ok=True)
    package = output / f"amp-storage-tools-{version}-preview.zip"
    with ZipFile(package, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path, body in sorted(files.items()):
            info = ZipInfo("amp-storage-tools/" + path, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, body, compresslevel=9)
    with ZipFile(package) as archive:
        actual = {path.removeprefix("amp-storage-tools/"): archive.read(path) for path in archive.namelist()}
        if actual != files or archive.testzip():
            raise ValueError("The preview ZIP failed exact archive readback.")
    (output / "SHA256SUMS").write_text(f"{sha256(package.read_bytes()).hexdigest()}  {package.name}\n")
    return package


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tag")
    args = parser.parse_args()
    print(build(args.output, args.tag))
