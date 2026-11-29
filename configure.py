"""Point an unpacked browser extension at one HTTPS AMP origin."""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="HTTPS AMP origin, for example https://amp.example.org")
    value = parser.parse_args().origin
    origin = urlsplit(value)
    try:
        port = origin.port
    except ValueError:
        parser.error("Invalid origin port")
    if (origin.scheme != "https" or origin.path not in ("", "/") or origin.query or origin.fragment
            or origin.username or origin.password
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", origin.hostname or "")
            or port == 0):
        parser.error("Use an HTTPS hostname and optional port without a path or credentials")
    address = "https://" + origin.netloc.lower()
    extension = Path(__file__).resolve().parent / "extension"
    manifest_path = extension / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["host_permissions"] = [f"https://{origin.hostname.lower()}/*"]
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (extension / "settings.js").write_text(
        "export const ampOrigin = " + json.dumps(address) + ";\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
# Comment: This is the entry point of the script.