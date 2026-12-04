# AMP Storage Tools for Chromium

The unpacked extension reads shard storage measurements from your private AMP
HTTPS origin. You need the AMP Storage Tools nginx configuration, a browser on
the private management network, and the separate storage access code.

## Set up the extension

1. From the AMP Storage Tools directory, run this command with your own private
   HTTPS hostname in place of the example. Use the origin only. An optional
   port is supported. Leave out paths such as `/instances`, query strings,
   fragments, and credentials.

   ```sh
   python3 configure.py https://amp.example.org
   ```

   The command updates the origin in `extension/settings.js` and the hostname
   permission in `extension/manifest.json`.
2. In Chromium, open `chrome://extensions`, turn on **Developer mode**, choose
   **Load unpacked**, and select the `extension/` folder. When moving to a
   different origin, click **Lock** first if storage is unlocked. Run the
   configuration command with the new origin, then click **Reload** on the
   AMP Storage Tools card in `chrome://extensions`.
3. Open the AMP Storage Tools popup. Enter the password for the nginx
   `amp-storage` account in **Storage access code** and click **Unlock**. Use
   the separate storage password here. Sign in to AMP through its own login
   page.

## Remembering and locking access

By default, the extension keeps the code for the browser session. **Remember
on this browser** keeps a successfully verified code in the current browser
profile across restarts. Turning it off removes the saved copy and keeps the
current session unlocked. **Lock** clears both copies. Enter the code again
to unlock storage.

## If storage cannot load

- Open your configured HTTPS origin in the same browser. Check the hostname
  and port and resolve any certificate warning. If you changed the origin,
  rerun `configure.py` and reload the extension.
- Check that the browser is on a network allowed by nginx. The example allows
  only loopback by default, so a browser on another machine needs its source
  network to be allowed in the private management configuration.
- If you had a saved code, click **Lock** and enter the current `amp-storage`
  password again. If the problem persists, ask your AMP administrator to check
  that `/amp-tools/server-storage.json` is served on that origin and that the
  collector has written the snapshot file.
