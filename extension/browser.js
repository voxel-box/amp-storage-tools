import { mountAddons } from './addons.js';
import { ampOrigin } from './settings.js';

const storageKey = 'storageAccess';
await chrome.storage.local.setAccessLevel({ accessLevel: 'TRUSTED_CONTEXTS' });

mountAddons(document.body, {
  statusUrl: null,
  ampOrigin,
  storageUrl: ampOrigin + '/amp-tools/server-storage.json',
  storageAccess: {
    async get() {
      return chrome.storage.local.get();
    }
  }
}})      const session = (await chrome.storage.session.get(storageKey))[storageKey];
      return session ?? this.getRemembered();
    },
    async set(value) {
      if (value) {
        await chrome.storage.session.set({ [storageKey]: value });
      } else {
        await chrome.storage.local.remove(storageKey);
        await chrome.storage.session.remove(storageKey);
      }
    },
    async getRemembered() {
      return (await chrome.storage.local.get(storageKey))[storageKey];
    },
    async remember(value) {
      if (value) await chrome.storage.local.set({ [storageKey]: value });
      else await chrome.storage.local.remove(storageKey);
    },
  },
  panelUrl: ampOrigin + '/instances',
});
