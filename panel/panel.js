import { mountAddons } from './addons.js';
import { formatSize, readJson, storageEntries } from './popup.js';

const statusUrl = null;
const storageUrl = '/amp-tools/server-storage.json';
let storageAuthorization;
let shardSnapshot;

const launcher = document.createElement('button');
launcher.type = 'button';
launcher.className = 'vbx-addon-launcher';
launcher.textContent = 'Add-ons';
launcher.setAttribute('aria-haspopup', 'dialog');

const dialog = document.createElement('dialog');
dialog.className = 'vbx-addon-dialog';
dialog.setAttribute('aria-label', 'AMP Storage Tools');
const close = document.createElement('button');
close.type = 'button';
close.className = 'vbx-addon-close';
close.textContent = 'Close';
const content = document.createElement('div');
dialog.append(close, content);
close.addEventListener('click', () => dialog.close());
launcher.addEventListener('click', () => {
  content.replaceChildren();
  mountAddons(content, {
    statusUrl,
    ampOrigin: location.origin,
    storageUrl,
    onStorageSnapshot: snapshot => {
      shardSnapshot = snapshot;
      syncShardMeters();
    },
    storageAccess: {
      get: () => storageAuthorization,
      set: value => { storageAuthorization = value; },
    },
  });
  dialog.showModal();
});
dialog.addEventListener('close', () => content.replaceChildren());
document.body.append(dialog);

function syncShardMeters() {
  const measurements = new Map();
  if (storageAuthorization) {
    for (const entry of storageEntries(shardSnapshot)) {
      measurements.set(entry.name, measurements.has(entry.name) ? null : entry);
    }
  }
  for (const card of document.querySelectorAll('amp-shard-card')) {
    const existing = card.querySelector('.vbx-shard-storage');
    const name = card.querySelector('.amp-shard-name')?.textContent.trim();
    const match = measurements.get(name);
    const target = card.querySelector('.amp-shard-metrics') ?? card.querySelector('.amp-shard-main');
    if (!target || !match || card.querySelector('.amp-shard-bar-fill--disk')) {
      existing?.remove();
      continue;
    }
    const key = match.usedBytes + ':' + match.volumeBytes;
    if (existing?.dataset.value === key && existing.parentElement === target) continue;
    existing?.remove();
    const row = document.createElement('div');
    row.className = 'vbx-shard-storage';
    row.dataset.value = key;
    const text = document.createElement('span');
    const size = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
    text.textContent = 'Storage ' + formatSize(match.usedBytes / 2 ** 20);
    row.append(text);
    if (Number.isSafeInteger(match.volumeBytes) && match.volumeBytes > 0) {
      const bar = document.createElement('progress');
      bar.max = match.volumeBytes;
      bar.value = Math.min(match.usedBytes, match.volumeBytes);
      bar.setAttribute('aria-label', 'Share of the backing volume used by ' + name);
      const share = document.createElement('span');
      share.textContent = size.format(match.usedBytes / match.volumeBytes * 100) + '% of volume';
      row.append(bar, share);
    }
    target.append(row);
  }
}

let refreshingShards = false;
setInterval(async () => {
  if (document.hidden || !storageAuthorization || refreshingShards) return;
  refreshingShards = true;
  const authorization = storageAuthorization;
  try {
    const sample = await readJson(storageUrl, false, AbortSignal.timeout(5000), authorization);
    if (sample && authorization === storageAuthorization) shardSnapshot = sample;
  } catch {
    // The previous sample is usable until it ages out.
  } finally {
    refreshingShards = false;
    syncShardMeters();
  }
}, 60000);

function mountOverviewStats(anchor, overview) {
  const section = document.createElement('section');
  section.className = 'vbx-overview-stats';
  section.setAttribute('aria-labelledby', 'vbx-overview-title');
  section.innerHTML = `
    <header>
      <h2 id="vbx-overview-title">Storage &amp; backups</h2>
      <div>
        <button type="button" data-action="refresh">Refresh</button>
        <button type="button" data-action="details">Server details</button>
      </div>
    </header>
    <dl>
      <div data-card="system"><dt>System volume free</dt><dd data-stat="system">—</dd><small data-note="system"></small>
        <progress max="100" data-progress="system" aria-label="System volume used" hidden></progress></div>
      <div data-card="archive"><dt>Archive volume free</dt><dd data-stat="archive">—</dd><small data-note="archive"></small>
        <progress max="100" data-progress="archive" aria-label="Archive volume used" hidden></progress></div>
      <div data-card="backup"><dt>Last recorded backup</dt><dd data-stat="backup">—</dd><small data-note="backup"></small></div>
    </dl>
    <p role="status">Loading storage sample…</p>
  `;
  const refresh = section.querySelector('[data-action="refresh"]');
  const message = section.querySelector('[role="status"]');
  const controller = new AbortController();
  const row = document.createElement('div');
  row.className = 'sp-meter vbx-host-storage';
  row.innerHTML = `
    <span class="sp-meter-label">Storage</span>
    <div class="sp-meter-bar" role="meter" aria-label="System volume used" aria-valuemin="0" aria-valuemax="100">
      <div class="sp-meter-fill"></div>
    </div>
    <span class="sp-meter-val">—</span>
  `;
  const bar = row.querySelector('[role="meter"]');
  const fill = bar.firstElementChild;
  const percentText = row.querySelector('.sp-meter-val');
  const sampledTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  const gib = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 });
  let host;
  let refreshFailed = false;
  const gibibytes = bytes => gib.format(bytes / 2 ** 30) + ' GiB';
  section.querySelector('[data-action="details"]').addEventListener('click', () => launcher.click());

  function syncStorageBar() {
    const card = [...overview.querySelectorAll('.ov-spire')].find(candidate =>
      candidate.querySelector('.sp-name')?.textContent.trim() === host);
    const meters = card?.querySelector('.sp-meters');
    if (meters && row.parentElement !== meters) meters.append(row);
    if (!meters && row.parentElement) row.remove();
  }

  function setVolume(key, volume) {
    const value = section.querySelector('[data-stat="' + key + '"]');
    const note = section.querySelector('[data-note="' + key + '"]');
    const track = section.querySelector('[data-progress="' + key + '"]');
    const used = volume?.usedBytes;
    const total = volume?.totalBytes;
    if (!Number.isSafeInteger(used) || !Number.isSafeInteger(total) || total <= 0 || used < 0 || used > total) {
      value.textContent = '—';
      delete value.dataset.level;
      note.textContent = 'Capacity unavailable';
      track.hidden = true;
      if (key === 'system') {
        bar.hidden = true;
        percentText.textContent = '—';
      }
      return;
    }
    const percent = used / total * 100;
    const rounded = Math.round(percent);
    const level = percent >= 95 ? 'critical' : percent >= 80 ? 'warning' : 'normal';
    value.textContent = gibibytes(total - used);
    value.dataset.level = level;
    note.textContent = gibibytes(used) + ' used of ' + gibibytes(total);
    track.value = percent;
    track.dataset.level = level;
    track.hidden = false;
    if (key === 'system') {
      bar.hidden = false;
      bar.setAttribute('aria-valuenow', String(rounded));
      row.dataset.level = level;
      fill.style.width = percent + '%';
      percentText.textContent = rounded + '%';
    }
  }

  function render(sample) {
    const sampledAt = sample?.sampledAt;
    const backup = section.querySelector('[data-stat="backup"]');
    const backupNote = section.querySelector('[data-note="backup"]');
    const age = Date.now() / 1000 - sampledAt;
    const fresh = Number.isSafeInteger(sampledAt) && age >= -45 && age <= 300;
    host = typeof sample?.host === 'string' ? sample.host : host;
    setVolume('system', fresh ? sample.volumes?.system : null);
    setVolume('archive', fresh ? sample.volumes?.archive : null);
    const backupAt = sample?.lastBackupAt;
    const hasBackup = fresh && Number.isSafeInteger(backupAt) && backupAt > 0 && backupAt <= sampledAt;
    const hours = hasBackup ? Math.max(0, Math.floor((Date.now() / 1000 - backupAt) / 3600)) : null;
    backup.textContent = hasBackup ? (hours < 1 ? '<1 hour ago' : hours + (hours === 1 ? ' hour ago' : ' hours ago')) : '—';
    backupNote.textContent = hasBackup ? sampledTime.format(backupAt * 1000) : 'Backup evidence unavailable';
    if (fresh) {
      message.textContent = (refreshFailed ? 'Refresh failed · Last sample ' : 'Sampled ')
        + sampledTime.format(sampledAt * 1000) + ' · ' + (host || 'AMP host');
    } else {
      message.textContent = 'Storage sample unavailable or out of date.';
    }
    syncStorageBar();
  }

  let lastSample;
  async function load() {
    if (refresh.disabled) return;
    refresh.disabled = true;
    try {
      const sample = await readJson('/amp-tools/storage.json', false, controller.signal);
      refreshFailed = !sample;
      if (sample) lastSample = sample;
    } catch {
      refreshFailed = true;
    } finally {
      if (!controller.signal.aborted) render(lastSample);
      refresh.disabled = false;
    }
  }

  refresh.addEventListener('click', load);
  anchor.after(section);
  load();
  const timer = setInterval(() => {
    if (!document.hidden) load();
  }, 60000);
  return {
    syncStorageBar,
    remove() {
      clearInterval(timer);
      controller.abort();
      row.remove();
      section.remove();
    },
  };
}

// AMP renders its signed-in header asynchronously and can replace it on navigation.
let overviewAnchor;
let monitor;
function syncLauncher() {
  const header = document.querySelector('.top-strip');
  if (header && launcher.parentElement !== header) header.append(launcher);
  if (!header) {
    storageAuthorization = undefined;
    shardSnapshot = undefined;
    if (dialog.open) dialog.close();
  }
  const overview = header && document.querySelector('amp-overview');
  const nextAnchor = overview && (overview.querySelector('.ov-top') ?? overview.querySelector('.ov-header'));
  if (nextAnchor !== overviewAnchor) {
    monitor?.remove();
    overviewAnchor = nextAnchor;
    monitor = nextAnchor ? mountOverviewStats(nextAnchor, overview) : undefined;
  }
  monitor?.syncStorageBar();
  syncShardMeters();
}
new MutationObserver(syncLauncher).observe(document.body, { childList: true, subtree: true });
syncLauncher();
