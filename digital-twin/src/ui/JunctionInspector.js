import { estimateJunction, formatSimulatedTime } from '../controllers/CityTrafficSimulation.js';

const number = value => value.toLocaleString('en-IN');

export function junctionInspector(sidebar, mix, open) {
  const root = document.createElement('section');
  root.className = 'kt-inspector kt-key';
  root.hidden = true;
  root.innerHTML = `
    <h3>Junction intelligence</h3>
    <h2 data-name></h2>
    <p data-location></p>
    <p data-evidence></p>
    <div class="kt-actions">
      <button data-video-link>Open recording</button>
      <button data-survey-link>Survey & PCU</button>
    </div>
    <div class="kt-estimate">
      <small>SIMULATED · <span data-hour></span></small>
      <div><strong data-volume></strong> passages / hour</div>
      <p data-ratio></p>
      <div data-profile aria-label="Hourly simulated demand"></div>
      <div class="kt-ticks"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
      <details><summary>Modeled vehicle mix</summary><div data-breakdown></div>
        <p>Shared class proportions from four UVH runs. Each volume is illustrative.</p>
      </details>
      <button data-explore>Explore on map</button>
    </div>`;
  sidebar.append(root);
  const el = name => root.querySelector('[data-'+name+']');
  let current;
  el('video-link').onclick = () => open(current.observed_replay);
  el('survey-link').onclick = () => open('count');
  el('explore').onclick = () => open('city',current);
  return (site, mode, minute) => {
    root.hidden = !site;
    if (!site) return;
    const id = site.observed_replay;
    if (current?.id !== site.id) {
      current = site;
      el('name').textContent = site.name;
      el('location').textContent = site.lat.toFixed(5)+'° N  ·  '+site.lon.toFixed(5)+'° E';
      el('evidence').textContent = id === 'allenganj' ? '3 recorded views · Provisional survey available'
        : id === 'iitk-gate' ? 'BOX2 recording · No directional survey' : 'Registered site · No recording or survey';
      const hourly = Array.from({length:24}, (_,h) => estimateJunction(site,mix,h*60).flow_per_hour);
      const peak = Math.max(...hourly);
      el('profile').replaceChildren(...hourly.map((value,h) => {
        const bar = document.createElement('i');
        bar.title = formatSimulatedTime(h*60)+' · '+number(value)+' / h';
        bar.style.height = (value/peak*100)+'%';
        return bar;
      }));
    }
    el('video-link').hidden = !id || mode === id;
    el('survey-link').hidden = id !== 'allenganj' || ['count','pcu','turns'].includes(mode);
    el('explore').hidden = mode === 'city';
    const estimate = estimateJunction(site,mix,minute);
    el('hour').textContent = formatSimulatedTime(minute);
    el('volume').textContent = number(estimate.flow_per_hour);
    el('ratio').textContent = Math.round(estimate.load_ratio*100)+'% of assumed capacity';
    Array.from(el('profile').children).forEach((bar,i) => bar.classList.toggle('current', i===Math.floor(minute/60)));
    el('breakdown').replaceChildren(...estimate.class_volumes.map(entry => {
      const row = document.createElement('div');
      row.textContent = entry.label;
      const total = document.createElement('b');
      total.textContent = number(entry.volume);
      row.append(total);
      return row;
    }));
  };
}
