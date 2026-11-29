"""Run AMP Storage Tools smoke checks without a running AMP instance."""

import argparse
from base64 import b64encode
from contextlib import ExitStack, closing, contextmanager
from functools import partial
import hashlib
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from zipfile import BadZipFile, ZipFile

from nginx_tls_fixture import check_certificate_refusals, create_tls_context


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


@contextmanager
def fixture_server(routes):
    handler = partial(FixtureHandler, routes=routes)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()


def check_browser(browser, source):
    routes = {"/": (ROOT / "tests/shard-smoke.html", "text/html")}
    for name in PANEL_FILES:
        content_type = "text/css" if name.endswith(".css") else "text/javascript"
        routes[f"/amp-tools/{name}"] = (source / "panel" / name, content_type)
    with TemporaryDirectory() as profile, fixture_server(routes) as port:
        result = subprocess.run([
            browser, "--headless", "--disable-background-networking", "--no-first-run",
            "--no-proxy-server", f"--user-data-dir={profile}", "--lang=en-US",
            "--virtual-time-budget=8000", "--dump-dom", f"http://127.0.0.1:{port}/",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    require('data-smoke="passed"' in result.stdout, f"Browser fixture failed:\n{result.stdout}")
    print("Browser passed: stale snapshot hidden, 256 MiB / 1 GiB (25% of volume), native quota precedence, and lock")


def nginx_request(port, path, method="GET", authorization=None, *, tls_context=None):
    headers = {"Authorization": authorization} if authorization else {}
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
    if tls_context is not None:
        connection = HTTPSConnection("127.0.0.1", port, timeout=2, context=tls_context)
    with closing(connection):
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        return response.status, response, response.read()


def check_nginx(executable, source, tls):
    binary = shutil.which(executable)
    require(binary, f"nginx executable not found: {executable}")
    binary = Path(binary).resolve()
    summary_url = "/amp-tools/storage.json"
    detail_url = "/amp-tools/server-storage.json"
    summary = {"host": "Smoke Host"}
    detail = {"servers": [{"name": "Smoke Shard", "usedBytes": 2 ** 28, "volumeBytes": 2 ** 30}]}
    password = b"fixture-code"
    authorization = "Basic " + b64encode(b"amp-storage:" + password).decode("ascii")
    # nginx supports this legacy hash. It is used only for the synthetic password.
    password_hash = "{SHA}" + b64encode(hashlib.sha1(password, usedforsecurity=False).digest()).decode("ascii")

    with TemporaryDirectory() as directory, ExitStack() as stack:
        root = Path(directory)
        snapshots = root / "snapshots"
        snapshots.mkdir()
        (snapshots / "storage.json").write_text(json.dumps(summary), encoding="ascii")
        (snapshots / "server-storage.json").write_text(json.dumps(detail), encoding="ascii")
        (root / "fixture.htpasswd").write_text(f"amp-storage:{password_hash}\n", encoding="ascii")
        example = (source / "nginx-example.conf").read_text(encoding="utf-8")
        for shipped, local in (
            ("root /var/www;", "root www;"),
            ("alias /var/lib/amp-storage-tools/", "alias snapshots/"),
            ("/etc/nginx/amp-storage-tools.htpasswd", "fixture.htpasswd"),
        ):
            require(shipped in example, f"Could not remap fixture path in nginx-example.conf: {shipped}")
            example = example.replace(shipped, local)
        (root / "nginx-example.conf").write_text(example, encoding="utf-8")

        tls_context = None
        listen_suffix = ""
        proxy_config = ""
        if tls:
            tls_context = create_tls_context(root)
            upstream = root / "upstream.json"
            upstream.write_bytes(b'{"source":"synthetic-upstream"}')
            upstream_port = stack.enter_context(fixture_server({"/": (upstream, "application/json")}))
            listen_suffix = " ssl"
            proxy_config = f"""
        ssl_certificate server.pem;
        ssl_certificate_key server.key;
        location / {{ proxy_pass http://127.0.0.1:{upstream_port}; }}"""

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
            (root / "nginx.conf").write_text(f"""\
daemon off;
master_process off;
pid nginx.pid;
error_log stderr;
events {{ worker_connections 32; }}
http {{
    access_log off;
    client_body_temp_path client_body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    server {{
        listen 127.0.0.1:{port}{listen_suffix};
        include nginx-example.conf;{proxy_config}
    }}
}}
""", encoding="ascii")

        log = root / "nginx.log"
        command = [str(binary), "-p", root.as_posix() + "/", "-c", "nginx.conf", "-e", "stderr"]
        with log.open("wb") as stderr, subprocess.Popen(
            command, cwd=root, stdout=subprocess.DEVNULL, stderr=stderr,
        ) as process:
            try:
                deadline = time.monotonic() + 5
                while True:
                    require(process.poll() is None, "nginx exited during startup")
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                            break
                    except OSError:
                        require(time.monotonic() < deadline, "nginx did not listen on loopback")
                        time.sleep(0.05)

                request = partial(nginx_request, port, tls_context=tls_context)
                if tls_context is not None:
                    status, _, body = request("/")
                    require(status == 200 and body == upstream.read_bytes(), "HTTPS upstream did not return the fixture")
                    check_certificate_refusals(port, tls_context)

                status, _, body = request(summary_url)
                require(status == 200 and json.loads(body) == summary, f"Summary GET returned {status} or wrong JSON")
                status, response, _ = request(detail_url)
                require(status == 401 and response.getheader("WWW-Authenticate", "").startswith("Basic "),
                        f"Unauthenticated detail GET returned {status} or no Basic challenge")
                status, response, body = request(detail_url, authorization=authorization)
                require(status == 200 and json.loads(body) == detail, f"Authenticated detail GET returned {status} or wrong JSON")
                cache_control = response.getheader("Cache-Control", "")
                require({value.strip().lower() for value in cache_control.split(",")} == {"private", "no-store"},
                        f"Unexpected detail Cache-Control: {cache_control!r}")
                for path, credentials in ((summary_url, None), (detail_url, authorization)):
                    status, _, _ = request(path, "POST", credentials)
                    require(status == 403, f"POST {path} returned {status}, expected 403")
            except (OSError, HTTPException, ValueError) as error:
                raise ValueError(f"{error}\n{log.read_text(encoding='utf-8', errors='replace').strip()}") from error
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()

    print("nginx passed: summary 200, detail 401/200 with private, no-store, and both POSTs 403")
    if tls:
        print("HTTPS passed: trusted synthetic upstream, untrusted CA refused, hostname mismatch refused")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="check", required=True)
    collector = commands.add_parser("collector", help="Run the Linux collector against a temporary shard")
    browser = commands.add_parser("browser", help="Render a synthetic shard in headless Chromium")
    browser.add_argument("executable", help="Path to the Chromium or Chrome executable")
    nginx = commands.add_parser("nginx", help="Check the example config with a temporary loopback nginx")
    nginx.add_argument("executable", nargs="?", default="nginx", help="nginx executable, defaults to nginx on PATH")
    nginx.add_argument("--tls", action="store_true", help="Exercise HTTPS and proxying with a temporary CA and upstream")
    for command in (collector, browser, nginx):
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
                elif args.check == "browser":
                    check_browser(args.executable, source)
                else:
                    check_nginx(args.executable, source, args.tls)
    except (BadZipFile, KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{args.check} smoke failed: {error}\n")


if __name__ == "__main__":
    main()
