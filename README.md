# AMP Storage Tools

Self-hosted storage cards for AMP 3 Overview and Shards, plus an optional unpacked Chromium extension. This preview targets AMP 3.0.3 on Linux and a private nginx HTTPS reverse proxy.

## Collect capacity

1. Copy `config.example.json` to a local config. Set the exact AMP host and shard display names. For each shard, enter the name of its directory directly under `datastore`. For example, with `datastore` set to `/path/to/amp/datastore`, `Example game server` maps to `example-game-directory`, which the collector reads at `/path/to/amp/datastore/example-game-directory`. Give the collector read access to those directories.
2. Create `/var/lib/amp-storage-tools` with write access for the collector and group read access for nginx. Use a setgid directory so snapshots inherit the nginx-readable group.
3. Run `python3 collect.py --config /path/to/config.json --output /var/lib/amp-storage-tools`. Schedule it every few minutes as the same unprivileged user. Shard scans use GNU `du`. An optional `backupTimestampFile` can contain the UNIX timestamp of a successful backup from your own backup job.

## Integrate with AMP

1. Copy the four files in `panel/` into `/var/www/amp-tools/`.
2. Review and include `nginx-example.conf` inside the existing AMP HTTPS virtual host. Set each allow rule to your private management subnet if needed. Create a local Basic Auth credential with username `amp-storage` and keep its hash in the configured htpasswd file. Retain your normal AMP routes.
3. Add the following tags to your vhost's HTML substitution for `</head>`. Preserve any existing substitutions and validate nginx before reloading.

```html
<link rel="stylesheet" href="/amp-tools/popup.css">
<script type="module" src="/amp-tools/panel.js"></script>
```

Open **Add-ons** in the signed-in AMP panel and unlock with the password for `amp-storage`. Measured shards add a bar when an AMP-native quota bar is absent. The percentage is the game's share of its backing volume. To roll back, remove the tags and include, validate nginx, and reload.

## Optional browser extension

Run `python3 configure.py https://amp.example.org` with your own HTTPS AMP origin. Then load the `extension/` folder as an unpacked Chromium extension. The build requests access to the configured hostname and reads the same protected snapshot. Use **Remember on this browser** to retain the storage-only code across browser restarts, or **Lock** to clear it.

## Preview status

Tested on a fresh Debian 13 VM with stock AMP 3.0.3 through licence setup.
The kit's asset injection and protected storage endpoint worked on that install.
The populated shard bar was verified separately using the deployed add-on.
End-to-end shard bar testing on a freshly activated AMP install is pending.

## Offline smoke checks

Run these from a source checkout with Python 3.9 or later. The checks use
temporary files and a loopback browser fixture. They require no AMP licence.

```sh
# Linux with GNU du. Measure a temporary shard and check both snapshots.
python3 tests/offline_smoke.py collector

# Chromium or Chrome. Render 256 MiB of a synthetic 1 GiB volume.
python3 tests/offline_smoke.py browser /path/to/chromium

# nginx with standard HTTP modules. Check the shipped locations on loopback.
python3 tests/offline_smoke.py nginx /path/to/nginx

# Download both files from the same GitHub release and keep their names.
python3 tests/offline_smoke.py package /path/to/amp-storage-tools-0.5.0-preview.zip /path/to/SHA256SUMS
```

To smoke-test the published files, download both files from the
[Preview release](https://github.com/voxel-box/amp-storage-tools/releases/tag/v0.5.0-preview)
and run the same checks with `--release`. Each command verifies the checksum
and archive layout before running the packaged code from a temporary directory.

```sh
python3 tests/offline_smoke.py collector --release /path/to/amp-storage-tools-0.5.0-preview.zip /path/to/SHA256SUMS
python3 tests/offline_smoke.py browser /path/to/chromium --release /path/to/amp-storage-tools-0.5.0-preview.zip /path/to/SHA256SUMS
python3 tests/offline_smoke.py nginx /path/to/nginx --release /path/to/amp-storage-tools-0.5.0-preview.zip /path/to/SHA256SUMS
```

The nginx check requires version 1.19.5 or later for `-e stderr`. Omit the
executable path to use `nginx` from `PATH`. It remaps the shipped file paths
to temporary files and starts its own nginx on an unused loopback port. It
checks JSON, Basic Auth, cache directives, and POST denial over local HTTP.
Add `--tls` to test the same routes over HTTPS with a synthetic reverse-proxy
upstream. This mode needs OpenSSL on `PATH`. It generates a temporary CA and
certificate, loads the CA only in the test client, and checks refusal without
that CA and with a mismatched hostname. Repeat the boundary checks against
the real AMP upstream and its certificate in the activated lab.

The browser check uses a test page and simulated responses. Record those
results and the later stock AMP and nginx checks in the
[lab evidence template](docs/lab-evidence.md).

This is an independent add-on under the MIT License. It requires an existing AMP
installation and your own AMP licence. The browser extension is distributed as
an unpacked Chromium extension.

See [LICENSE](LICENSE).
