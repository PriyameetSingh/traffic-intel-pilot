import './traffic-site-launcher.css';

function validSite(site) {
  return site && /^[a-z0-9-]+$/.test(site.id) && typeof site.title === 'string' && site.title.trim();
}

export async function mountTrafficSiteLauncher({ baseUrl = 'data/traffic', fetchImpl = fetch } = {}) {
  const root = document.createElement('section');
  root.className = 'traffic-launcher';
  root.setAttribute('aria-label', 'Traffic junction replays');
  root.innerHTML = '<p class="traffic-launcher__eyebrow">LOCAL DIGITAL TWIN · PROPOSAL ANALYTICS</p><h1>Junction replays</h1><p>Choose a junction to inspect observed proposal tracks, calibrated movement and crossing analytics.</p><p data-status role="status">Loading junctions…</p><div class="traffic-launcher__sites" data-sites></div>';
  document.body.append(root);
  const status = root.querySelector('[data-status]');
  const sitesRoot = root.querySelector('[data-sites]');
  try {
    const response = await fetchImpl(`${baseUrl}/sites.json`, { cache: 'no-store' });
    if (!response.ok) throw new Error(`Junction registry returned HTTP ${response.status}`);
    const sites = await response.json();
    if (!Array.isArray(sites)) throw new TypeError('Junction registry must be an array');
    for (const site of sites.filter(validSite)) {
      const link = document.createElement('a');
      link.className = 'traffic-launcher__site';
      link.href = `?traffic=${encodeURIComponent(site.id)}`;
      const title = document.createElement('strong');
      title.textContent = site.title;
      const summary = document.createElement('span');
      summary.textContent = site.summary || 'Offline traffic replay';
      link.append(title, summary);
      sitesRoot.append(link);
    }
    status.textContent = sitesRoot.children.length ? 'Pick a junction to continue.' : 'No junction replays are configured.';
  } catch (error) {
    status.textContent = `Could not load junction replays: ${error.message}`;
  }
  return { dispose() { root.remove(); } };
}
