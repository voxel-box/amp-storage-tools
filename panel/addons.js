import { serverStatus } from './popup.js';

const addons = [serverStatus];

export function mountAddons(container, options) {
  const hub = document.createElement('section');
  hub.className = 'vbx-addons';
  const heading = document.createElement('h1');
  heading.textContent = 'AMP Storage Tools';
  hub.append(heading);
  const view = document.createElement('div');
  if (addons.length > 1) {
    const picker = document.createElement('select');
    picker.setAttribute('aria-label', 'Add-on');
    for (const addon of addons) picker.add(new Option(addon.title, addon.id));
    picker.addEventListener('change', () => {
      view.replaceChildren(addons[picker.selectedIndex].render(options));
    });
    hub.append(picker);
  }
  view.append(addons[0].render(options));
  hub.append(view);
  if (options.panelUrl) {
    const link = document.createElement('a');
    link.className = 'panel-link';
    link.href = options.panelUrl;
    link.target = '_blank';
    link.rel = 'noopener';
    link.textContent = 'Open AMP 3 ↗';
    hub.append(link);
  }
  container.append(hub);
}
