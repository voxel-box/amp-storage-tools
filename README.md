# AMP Storage Tools

Self-hosted storage cards for AMP 3 Overview and Shards, plus an optional unpacked Chromium extension. This preview targets AMP 3.0.3 on Linux and a private nginx HTTPS reverse proxy.

## Collect capacity

1. Copy `config.example.json` to a local config. Set the exact AMP host and shard display names and enter each shard's directory name relative to its datastore. Give the collector read access to those directories.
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

## Offline smoke checks

The collector smoke check runs the collector against a temporary fixture with
a synthetic shard. It reads `storage.json` for the volume overview and
`server-storage.json` for per-shard storage usage from the fixture's output
directory.

## Preview status

Tested on a fresh Debian 13 VM with stock AMP 3.0.3 through licence setup.
The kit's asset injection and protected storage endpoint worked on that install.
The populated shard bar was verified separately using the deployed add-on.
End-to-end shard bar testing on a freshly activated AMP install is pending.

This is an independent add-on under the MIT License. It requires an existing AMP
installation and your own AMP licence. The browser extension is distributed as
an unpacked Chromium extension.

See [LICENSE](LICENSE).
