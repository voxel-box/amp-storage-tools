# AMP Storage Tools smoke evidence

Copy this template for each run. Record Pass, Fail, or Pending and attach sanitized output or screenshots for failures. Keep the offline and activated lab results separate.

| Run detail | Value |
| --- | --- |
| Test date and tester | |
| Commit and release tag | |
| Release ZIP SHA-256, if tested | |
| Offline smoke input (checkout or verified ZIP with `--release`) | |
| OS, Python, browser, and nginx versions used | |
| Lab AMP version, if activated | |

## Offline smoke with synthetic data

Record the synthetic shard name, fixture file size, and resulting allocated byte count. If a browser fixture uses fixed snapshot values, record its `usedBytes` and `volumeBytes` separately.

| Check | Expected | Observed and result |
| --- | --- | --- |
| Release package, if supplied | ZIP matches published `SHA256SUMS` and contains the expected files | |
| Collector | The 1 MiB fixture produces one measured shard in the snapshot. `usedBytes` equals its GNU `du -sx -B1` result and `volumeBytes` is positive | |
| Browser fixture | The accepted code and fresh snapshot show one Storage bar with 256 MiB and 25% of volume. An authenticated stale snapshot shows no bar. A native quota bar takes precedence. A rejected code and a locked panel show no added bar | |
| Loopback nginx | Summary GET returns 200. Detail GET returns 401 without a credential and 200 with the dummy credential and `Cache-Control: private, no-store`. Summary POST and authenticated detail POST return 403 | |
| Loopback nginx HTTPS | With the temporary CA, the synthetic upstream and the same summary and detail routes pass over HTTPS. TLS rejects an empty trust store and a mismatched hostname | |

## Activated lab smoke

Leave this section Pending until a disposable AMP Preview instance can be activated. Use one test shard with synthetic files, a private nginx HTTPS origin, a fresh browser profile, and a lab-only storage credential. Record the fixture's allocated bytes and the snapshot's `usedBytes` and `volumeBytes`.

| Check | Expected | Observed and result |
| --- | --- | --- |
| Shard before unlock | Signed-in Shards page has no added Storage bar for the test shard | |
| Unauthenticated snapshot | GET `/amp-tools/server-storage.json` from an allowed client returns HTTP 401 without the storage credential | |
| After unlock | Snapshot returns HTTP 200 and includes the named shard. From Add-ons, unlocking storage shows exactly one Storage bar beneath CPU and RAM on the matching card without a native quota bar | |
| Values | Snapshot `usedBytes` matches GNU `du -sx -B1`. Displayed size and backing-volume percentage match the snapshot after rounding | |
