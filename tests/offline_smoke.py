"""Run AMP Storage Tools smoke checks without a running AMP instance."""

import argparse
from contextlib import contextmanager
from functools import partial
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
PANEL_FILES = ("addons.js", "panel.js", "popup.css", "popup.js")
RELEASE_FILES = {
    "LICENSE", "README.md", "collect.py", "config.example.json", "configure.py",
    "nginx-example.conf", "extension/addons.js", "extension/browser.js",
    "extension/manifest.json", "extension/popup.css", "extension/popup.html",
    "extension/popup.js", "extension/settings.js",
    *(f"panel/{name}" for name in PANEL_FILES),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_package(archive_path, sums_path):
    expected = None
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        fields = line.split(maxsplit=1)
        if len(fields) == 2 and fields[1].removeprefix("*") == archive_path.name:
            expected = fields[0].lower()
            break
    require(expected, f"No checksum listed for {archive_path.name}")
    package = archive_path.read_bytes()
    digest = hashlib.sha256(package).hexdigest()
    require(digest == expected, f"SHA-256 mismatch for {archive_path.name}")

    with ZipFile(BytesIO(package)) as archive:
        files = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
        file_names = set(files)
        require(len(files) == len(file_names), "Duplicate ZIP entries")
        expected_files = {f"amp-storage-tools/{name}" for name in RELEASE_FILES}
        missing = expected_files - file_names
        require(not missing, f"Missing Preview files: {', '.join(sorted(missing))}")
        unexpected = file_names - expected_files
        require(not unexpected, f"Unexpected Preview files: {', '.join(sorted(unexpected))}")
        bad_entry = archive.testzip()
        require(bad_entry is None, f"ZIP integrity error in {bad_entry}")
    print(f"Package passed: {digest} ({len(files)} files)")
    return package


@contextmanager
def smoke_source(release):
    if release is None:
        yield ROOT
        return

    package = check_package(*release)
    with TemporaryDirectory() as directory, ZipFile(BytesIO(package)) as archive:
        source = Path(directory)
        for name in sorted(RELEASE_FILES):
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(f"amp-storage-tools/{name}"))
        yield source


def check_collector(source):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        datastore = root / "datastore"
        shard = datastore / "fixture01"
        shard.mkdir(parents=True)
        fixture_size = 2 ** 20
        (shard / "fixture.bin").write_bytes(b"s" * fixture_size)
        config = root / "config.json"
        config.write_text(json.dumps({
            "host": "Smoke Host",
            "datastore": str(datastore),
            "shards": {"Smoke Shard": shard.name, "Missing Shard": "missing"},
        }), encoding="utf-8")
        output = root / "snapshot"
        output.mkdir()

        start = int(time.time())
        subprocess.run([
            sys.executable, str(source / "collect.py"),
            "--config", str(config), "--output", str(output),
        ], check=True, timeout=30)
        end = int(time.time())
        overview = json.loads((output / "storage.json").read_text(encoding="utf-8"))
        shards = json.loads((output / "server-storage.json").read_text(encoding="utf-8"))
        allocated = int(subprocess.check_output(
            ["du", "-sx", "-B1", "--", str(shard)], text=True, timeout=10,
        ).split(maxsplit=1)[0])

    require(overview.get("host") == "Smoke Host", "Overview host did not match the fixture")
    require(start <= overview["sampledAt"] == shards["sampledAt"] <= end,
            "Snapshot timestamps were not fresh and equal")
    require(overview["volumes"]["system"]["totalBytes"] > 0, "Overview volume has no capacity")
    require([server["name"] for server in shards["servers"]] == ["Smoke Shard"],
            "Expected exactly the measured shard")
    sample = shards["servers"][0]
    require(sample["usedBytes"] == allocated > 0, "Shard usage did not match GNU du")
    require(sample["volumeBytes"] > 0, "Shard backing volume has no capacity")
    print(f"Collector passed: {sample['usedBytes']} allocated bytes, "
          f"{sample['volumeBytes']} backing-volume bytes")


class FixtureHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, routes):
        self.routes = routes
        super().__init__(*args)

    def do_GET(self):
        route = self.routes.get(self.path)
        if route is None:
            self.send_error(404)
            return
        path, content_type = route
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def check_browser(browser, source):
    routes = {"/": (ROOT / "tests/shard-smoke.html", "text/html")}
    for name in PANEL_FILES:
        content_type = "text/css" if name.endswith(".css") else "text/javascript"
        routes[f"/amp-tools/{name}"] = (source / "panel" / name, content_type)
    handler = partial(FixtureHandler, routes=routes)
    with TemporaryDirectory() as profile, ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            result = subprocess.run([
                browser, "--headless", "--disable-background-networking", "--no-first-run",
                "--no-proxy-server", f"--user-data-dir={profile}", "--lang=en-US",
                "--virtual-time-budget=8000", "--dump-dom",
                f"http://127.0.0.1:{server.server_port}/",
            ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
        finally:
            server.shutdown()
            worker.join()
    require('data-smoke="passed"' in result.stdout, f"Browser fixture failed:\n{result.stdout}")
    print("Browser passed: stale snapshot hidden, 256 MiB / 1 GiB (25% of volume), native quota precedence, and lock")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="check", required=True)
    collector = commands.add_parser("collector", help="Run the Linux collector against a temporary shard")
    browser = commands.add_parser("browser", help="Render a synthetic shard in headless Chromium")
    browser.add_argument("executable", help="Path to the Chromium or Chrome executable")
    for command in (collector, browser):
        command.add_argument("--release", nargs=2, type=Path, metavar=("ZIP", "SHA256SUMS"),
                             help="Run against the verified contents of a downloaded Preview ZIP")
    package = commands.add_parser("package", help="Check a downloaded release ZIP and its manifest")
    package.add_argument("archive", type=Path)
    package.add_argument("sha256sums", type=Path)
    args = parser.parse_args()
    try:
        if args.check == "package":
            check_package(args.archive, args.sha256sums)
        else:
            with smoke_source(args.release) as source:
                if args.check == "collector":
                    check_collector(source)
                else:
                    check_browser(args.executable, source)
    except (BadZipFile, KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{args.check} smoke failed: {error}\n")


if __name__ == "__main__":
    main()
