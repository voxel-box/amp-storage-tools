const states = { online: 'Online', offline: 'Offline', unknown: 'Unknown' };
export const formatSize = mib => mib >= 1024
  ? (mib / 1024).toLocaleString(undefined, { maximumFractionDigits: 1 }) + ' GiB'
  : Math.round(mib).toLocaleString() + ' MiB';
const isUsage = value => Number.isFinite(value) && value >= 0;

export async function readJson(url, authenticated, signal, authorization) {
  const response = await fetch(url, {
    cache: 'no-store',
    credentials: authenticated ? 'include' : 'omit',
    headers: authorization ? { Authorization: authorization } : undefined,
    redirect: 'error',
    signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
  });
  return response.ok && response.status !== 204 ? await response.json() : null;
}

export function storageEntries(snapshot) {
  const age = Date.now() / 1000 - snapshot?.sampledAt;
  if (!Number.isSafeInteger(snapshot?.sampledAt) || age < -45 || age > 1800 || !Array.isArray(snapshot.servers)) {
    return [];
  }
  return snapshot.servers.filter(entry =>
    typeof entry?.name === 'string' && Number.isSafeInteger(entry.usedBytes) && entry.usedBytes >= 0);
}

function addStorageRows(rows, snapshot) {
  const byName = new Map(rows.map(row => [row.name, row]));
  for (const entry of storageEntries(snapshot)) {
    byName.set(entry.name, {
      ...byName.get(entry.name), name: entry.name, usedBytes: entry.usedBytes,
      volumeBytes: entry.volumeBytes, storageSampledAt: snapshot.sampledAt,
    });
  }
  return [...byName.values()];
}

function mergeServers(publicRows, ampRows) {
  const matches = new Map();
  for (const row of publicRows) {
    if (typeof row?.name !== 'string') continue;
    matches.set(row.name, matches.has(row.name) ? null : row);
  }
  const nativeRows = ampRows.filter(row =>
    typeof row?.id === 'string' && row.id && typeof row.displayName === 'string');
  const nameCounts = new Map();
  for (const row of nativeRows) {
    nameCounts.set(row.displayName, (nameCounts.get(row.displayName) ?? 0) + 1);
  }
  const result = nativeRows.map(row => ({
    ...(nameCounts.get(row.displayName) === 1 ? matches.get(row.displayName) : null),
    id: row.id,
    name: row.displayName,
    spireId: typeof row.spireId === 'string' ? row.spireId : null,
  }));
  const unmatched = publicRows.filter(row => typeof row?.name === 'string' && !nameCounts.has(row.name));
  return [...result, ...unmatched.map(({ name, state, players }) => ({ name, state, players }))];
}

function renderDisk(disk, badge, text, meter, warning) {
  if (!isUsage(disk?.sizeMb)) {
    text.textContent = 'Storage usage unavailable';
    return;
  }
  if (!isUsage(disk.limitMb) || disk.limitMb === 0) {
    text.textContent = formatSize(disk.sizeMb) + ' used · no server quota configured';
    return;
  }
  const percent = disk.sizeMb / disk.limitMb * 100;
  const critical = percent >= 95 || disk.limitLevel === 'Critical' || disk.limitLevel === 'Exceeded';
  const near = percent >= 80 || disk.limitLevel === 'Warning';
  const label = critical ? 'Storage critical' : near ? 'Storage nearing quota' : 'Storage';
  text.textContent = formatSize(disk.sizeMb) + ' of ' + formatSize(disk.limitMb)
    + ' server quota used (' + Math.round(percent) + '%)';
  meter.value = Math.min(percent, 100);
  meter.hidden = false;
  if (critical || near) {
    badge.textContent = label;
    badge.dataset.level = critical ? 'critical' : 'warning';
    warning();
  }
}

function renderServer(server, getAmpData, getHost, warning, hostWarning) {
  const item = document.createElement('li');
  const details = document.createElement('details');
  const summary = document.createElement('summary');
  const name = document.createElement('strong');
  const state = document.createElement('span');
  const badge = document.createElement('span');
  const hostBadge = document.createElement('span');
  const diskText = document.createElement('p');
  const measurement = document.createElement('p');
  const hostText = document.createElement('p');
  const meter = document.createElement('meter');
  const metrics = document.createElement('p');
  const players = document.createElement('p');

  name.textContent = server.name;
  badge.className = 'vbx-storage-warning';
  hostBadge.className = badge.className;
  state.className = 'server-state';
  item.dataset.state = Object.hasOwn(states, server.state) ? server.state : 'unknown';
  state.textContent = states[item.dataset.state];
  players.textContent = isUsage(server.players) ? 'Players connected: ' + server.players : 'Player count unavailable';
  diskText.textContent = server.id ? 'Checking AMP quota…' : '';
  if (Number.isSafeInteger(server.usedBytes)) {
    const bytes = document.createElement('strong');
    bytes.textContent = formatSize(server.usedBytes / 2 ** 20);
    measurement.append('Game files: ', bytes, ' on disk');
    const sampled = document.createElement('small');
    sampled.textContent = 'Measured ' + new Date(server.storageSampledAt * 1000).toLocaleString();
    sampled.className = 'vbx-storage-sampled';
    measurement.append(sampled);
    if (Number.isSafeInteger(server.volumeBytes) && server.volumeBytes > 0) {
      const share = document.createElement('progress');
      share.max = server.volumeBytes;
      share.value = Math.min(server.usedBytes, server.volumeBytes);
      share.setAttribute('aria-label', 'Share of the backing volume used by game files');
      const note = document.createElement('small');
      note.textContent = (server.usedBytes / server.volumeBytes * 100).toFixed(1) + '% of the backing volume';
      note.className = 'vbx-storage-sampled';
      measurement.append(share, note);
    }
  } else {
    measurement.textContent = 'Game file size unavailable.';
  }
  meter.max = 100;
  meter.low = 80;
  meter.high = 95;
  meter.optimum = 0;
  meter.hidden = true;
  meter.setAttribute('aria-label', 'Server storage quota used');
  summary.append(name, state, badge, hostBadge);
  if (server.spireId) hostText.textContent = 'Checking shared host disk…';
  details.append(summary, measurement, players, diskText, meter, hostText, metrics);
  item.append(details);

  if (server.id) {
    let checked = false;
    details.addEventListener('toggle', async () => {
      if (!details.open || checked) return;
      checked = true;
      metrics.textContent = 'Checking AMP runtime…';
      const runtime = await getAmpData(server.id, 'state', AbortSignal.timeout(5000));
      if (typeof runtime?.isRunning === 'boolean') {
        item.dataset.state = runtime.isRunning ? 'online' : 'offline';
        state.textContent = states[item.dataset.state];
      }
      const values = [];
      if (isUsage(runtime?.metrics?.cpuUsagePercent)) values.push('CPU ' + Math.round(runtime.metrics.cpuUsagePercent) + '%');
      if (isUsage(runtime?.metrics?.memoryUsageMB)) values.push('Memory ' + formatSize(runtime.metrics.memoryUsageMB));
      metrics.textContent = values.join(' · ') || 'Runtime metrics unavailable';
    });
  }

  return {
    item,
    async checkDisk() {
      if (!server.id) return;
      const [disk, host] = await Promise.all([
        getAmpData(server.id, 'disk'),
        server.spireId ? getHost(server.spireId) : null,
      ]);
      renderDisk(disk, badge, diskText, meter, warning);
      if (!server.spireId) return;
      const total = host?.platform?.totalDiskMb;
      const free = host?.platform?.freeDiskMb;
      if (!isUsage(total) || total === 0 || !isUsage(free) || free > total) {
        hostText.textContent = 'Shared host disk unavailable';
        return;
      }
      const percent = (total - free) / total * 100;
      hostText.textContent = 'Shared host disk: ' + formatSize(free) + ' free of ' + formatSize(total)
        + ' (' + Math.round(percent) + '% used)';
      if (percent >= 80) {
        hostBadge.dataset.level = percent >= 95 ? 'critical' : 'warning';
        hostBadge.textContent = percent >= 95 ? 'Host disk critical' : 'Host disk nearing capacity';
        hostWarning(server.spireId);
      }
    },
  };
}

export const serverStatus = {
  title: 'Server status',
  render({ statusUrl, ampOrigin, storageUrl, storageAccess, onStorageSnapshot }) {
    const view = document.createElement('section');
    view.innerHTML = '<header><h2>Server status</h2><button type="button">Refresh</button></header>'
      + '<p role="status"></p><p class="vbx-storage-summary" hidden></p><ul aria-label="Monitored servers"></ul>';
    const refresh = view.querySelector('header button');
    const message = view.querySelector('[role="status"]');
    const alerts = view.querySelector('.vbx-storage-summary');
    const servers = view.querySelector('ul');
    const access = document.createElement('form');
    access.className = 'vbx-storage-access';
    access.hidden = !storageUrl;
    access.innerHTML = '<label>Storage access code <input type="password" required autocomplete="off" maxlength="160"></label>'
      + '<button type="submit">Unlock</button><button type="button" hidden>Lock</button>';
    const input = access.querySelector('input');
    const inputLabel = access.querySelector('label');
    const unlock = access.querySelector('[type="submit"]');
    const lock = access.querySelector('[type="button"]');
    const rememberLabel = document.createElement('label');
    rememberLabel.className = 'vbx-storage-remember';
    const remember = document.createElement('input');
    remember.type = 'checkbox';
    rememberLabel.append(remember, ' Remember on this browser');
    if (storageUrl && storageAccess?.remember) access.append(rememberLabel);
    let verifiedAuthorization;
    const accessMessage = document.createElement('p');
    accessMessage.setAttribute('role', 'status');
    access.append(accessMessage);
    servers.before(access);
    async function load(rememberOnUnlock = false) {
      refresh.disabled = true;
      remember.disabled = true;
      message.textContent = 'Loading server status…';
      alerts.hidden = true;
      servers.replaceChildren();
      const signal = AbortSignal.timeout(30000);
      const getAmpData = (id, kind, requestSignal = signal) =>
        readJson(ampOrigin + '/api/shards/' + encodeURIComponent(id) + '/' + kind, true, requestSignal)
          .catch(() => null);
      const hosts = new Map();
      const getHost = id => {
        if (!hosts.has(id)) {
          hosts.set(id, readJson(ampOrigin + '/api/spires/' + encodeURIComponent(id) + '/state', true, signal)
            .catch(() => null));
        }
        return hosts.get(id);
      };
      try {
        const authorization = await storageAccess?.get();
        const [status, amp, storage] = await Promise.all([
          statusUrl ? readJson(statusUrl, false, signal).catch(() => null) : null,
          ampOrigin ? readJson(ampOrigin + '/api/shards?includeDeleted=false', true, signal).catch(() => null) : null,
          storageUrl && authorization ? readJson(storageUrl, false, signal, authorization).catch(() => null) : null,
        ]);
        onStorageSnapshot?.(storage);
        lock.hidden = !authorization;
        inputLabel.hidden = Boolean(storage);
        unlock.hidden = Boolean(storage);
        accessMessage.textContent = authorization && !storage ? 'Could not load storage. Check the access code and LAN connection.' : '';
        verifiedAuthorization = storage ? authorization : undefined;
        if (verifiedAuthorization && storageAccess?.remember) {
          try {
            if (rememberOnUnlock) await storageAccess.remember(verifiedAuthorization);
            remember.checked = (await storageAccess.getRemembered()) === verifiedAuthorization;
          } catch {
            accessMessage.textContent = 'Storage is unlocked. The browser could not remember the code.';
          }
        }
        const publicRows = status?.games?.servers;
        if (!Array.isArray(publicRows) && !Array.isArray(amp) && !Array.isArray(storage?.servers)) {
          message.textContent = !statusUrl && !authorization
            ? 'Unlock storage to see game file sizes.'
            : 'Server status unavailable. Try refreshing.';
          return;
        }
        const rows = addStorageRows(mergeServers(
          Array.isArray(publicRows) ? publicRows : [], Array.isArray(amp) ? amp : [],
        ), storage);
        let warningCount = 0;
        const hostWarnings = new Set();
        function showWarnings() {
          const notices = [];
          if (warningCount) notices.push(warningCount + (warningCount === 1 ? ' server quota warning' : ' server quota warnings'));
          if (hostWarnings.size) notices.push(hostWarnings.size + (hostWarnings.size === 1 ? ' host disk warning' : ' host disk warnings'));
          alerts.hidden = false;
          alerts.textContent = notices.join(' · ');
        }
        const cards = rows.map(row => renderServer(row, getAmpData, getHost, () => {
          warningCount++;
          showWarnings();
        }, id => {
          hostWarnings.add(id);
          showWarnings();
        }));
        servers.append(...cards.map(card => card.item));
        message.textContent = rows.length + (rows.length === 1 ? ' server' : ' servers')
          + (storageUrl && !storage ? ' · unlock to see game file sizes' : '');
        for (let index = 0; index < cards.length; index += 4) {
          await Promise.all(cards.slice(index, index + 4).map(card => card.checkDisk()));
        }
      } finally {
        refresh.disabled = false;
        remember.disabled = false;
      }
    }
    access.addEventListener('submit', async event => {
      event.preventDefault();
      if (refresh.disabled) return;
      const code = input.value;
      input.value = '';
      unlock.disabled = true;
      try {
        if (!/^[!-~]+$/.test(code)) {
          accessMessage.textContent = 'Enter the storage access code.';
          return;
        }
        await storageAccess.set('Basic ' + btoa('amp-storage:' + code));
        await load(remember.checked);
      } finally {
        unlock.disabled = false;
      }
    });
    lock.addEventListener('click', async () => {
      if (refresh.disabled) return;
      refresh.disabled = true;
      remember.disabled = true;
      try {
        await storageAccess.set(null);
        remember.checked = false;
        await load();
      } catch {
        accessMessage.textContent = 'Could not clear the storage code. Try locking again.';
      } finally {
        refresh.disabled = false;
        remember.disabled = false;
      }
    });
    remember.addEventListener('change', async () => {
      if (!verifiedAuthorization) return;
      refresh.disabled = true;
      remember.disabled = true;
      try {
        await storageAccess.set(verifiedAuthorization);
        await storageAccess.remember(remember.checked ? verifiedAuthorization : null);
      } catch {
        remember.checked = !remember.checked;
        accessMessage.textContent = 'Could not change how the browser remembers the code.';
      } finally {
        refresh.disabled = false;
        remember.disabled = false;
      }
    });
    refresh.addEventListener('click', () => load());
    load();
    return view;
  },
};
