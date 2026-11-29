"""Collect local filesystem and configured shard sizes on Linux."""

import argparse
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time


def capacity(path):
    stat = os.statvfs(path)
    return {
        "usedBytes": (stat.f_blocks - stat.f_bfree) * stat.f_frsize,
        "totalBytes": (stat.f_blocks - stat.f_bfree + stat.f_bavail) * stat.f_frsize,
    }


def measure(config):
    now = int(time.time())
    datastore = Path(config["datastore"]).resolve(strict=True)
    volumes = {"system": capacity(datastore)}
    if config.get("archive"):
        volumes["archive"] = capacity(config["archive"])
    overview = {"host": config.get("host") or socket.gethostname(), "sampledAt": now, "volumes": volumes}
    if config.get("backupTimestampFile"):
        try:
            backup_at = int(Path(config["backupTimestampFile"]).read_text(encoding="utf-8").strip())
            if 0 < backup_at <= now:
                overview["lastBackupAt"] = backup_at
        except (OSError, ValueError):
            pass
    servers = []
    for name, child in config["shards"].items():
        relative = Path(child)
        if relative.is_absolute() or len(relative.parts) != 1 or relative.name == "..":
            raise ValueError("Each shard directory must be a direct child of the datastore")
        directory = datastore / relative
        if directory.is_symlink() or not directory.is_dir():
            continue
        try:
            output = subprocess.check_output(
                ["du", "-sx", "-B1", "--", str(directory)],
                text=True, stderr=subprocess.DEVNULL, timeout=10,
            )
            used = int(output.split("\t", 1)[0])
            if used >= 0:
                servers.append({"name": name, "usedBytes": used, "volumeBytes": capacity(directory)["totalBytes"]})
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
    return overview, {"sampledAt": now, "servers": servers}


def publish(directory, name, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as file:
            temporary = Path(file.name)
            json.dump(data, file)
        temporary.chmod(0o640)
        temporary.replace(directory / name)
    except BaseException:
        if temporary is not None:
            with contextlib.suppress(OSError):
                temporary.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    overview, shards = measure(json.loads(args.config.read_text(encoding="utf-8")))
    publish(args.output, "storage.json", overview)
    publish(args.output, "server-storage.json", shards)


if __name__ == "__main__":
    main()
