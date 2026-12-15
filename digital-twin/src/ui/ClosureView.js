import { Color, Group } from 'three';
import { block, closureScenario } from '../controllers/ClosureScenario.js';
import { CityVehicleLayer } from '../layers/CityVehicleLayer.js';
import { estimateJunction, formatSimulatedTime } from '../controllers/CityTrafficSimulation.js';

export function closureView(engine, sidebar, site, mix) {
  const panel = document.createElement('section');
  panel.className = 'kt-key kt-closure';
  panel.hidden = true;
  panel.innerHTML = `
    <small>WHAT IF · SIMULATED</small>
    <h2>Allenganj road closure</h2>
    <p>One block west of the junction</p>
    <div class="kt-actions">
      <button data-before>Open road</button>
      <button data-close-road>Close road</button>
    </div>
    <label>Demand at <output data-hour></output>
      <input data-hour-input type="range" min="0" max="1435" step="5" value="1080">
    </label>
    <label>Alternate capacity · <output data-limit></output> / h
      <input data-capacity type="range" min="200" max="600" step="25" value="350">
    </label>
    <table><thead><tr><th>Passages / h</th><th>Before</th><th>Now</th></tr></thead>
    <tbody>
      <tr><th data-direct>Direct</th><td></td><td></td></tr>
      <tr><th style="color:#6bd7ff">Alternate</th><td></td><td></td></tr>
      <tr><th>Unserved</th><td>0</td><td></td></tr>
    </tbody></table>
    <p data-result aria-live="polite"></p>
    <details><summary>Scenario assumptions</summary>
    Half of simulated Allenganj demand uses this block. The initial split is 60% direct and 40% alternate.
    Only spare alternate capacity can absorb displaced demand. Vehicles illustrate relative load.
    Street access and turning rules are unverified. This is not a routing recommendation.</details>`;
  sidebar.append(panel);
  const get = key => panel.querySelector('[data-'+key+']');
  const group = new Group();
  group.name = 'allenganj-closure';
  group.visible = false;
  engine.scene.add(group);
  const layer = new CityVehicleLayer(group,block.map(points => [2,points]),[{x:790,z:3908}],mix);
  layer.group.name = 'closure-vehicles';
  layer.roads.name = 'closure-routes';
  layer.roads.visible = true;
  layer.roads.material.linewidth = 9;
  layer.roads.renderOrder = 90;
  const colors = layer.roads.geometry.attributes.instanceColorStart.data;
  let closed = false;
  function render() {
    const minute = Number(get('hour-input').value);
    const capacity = Number(get('capacity').value);
    const baseline = estimateJunction(site,mix,minute);
    const s = closureScenario(baseline.flow_per_hour,closed,capacity);
    get('before').setAttribute('aria-pressed',String(!closed));
    get('close-road').setAttribute('aria-pressed',String(closed));
    get('hour').textContent = formatSimulatedTime(minute);
    get('limit').textContent = capacity;
    get('direct').textContent = closed ? 'Closed' : 'Direct';
    get('direct').style.color = closed ? '#ff797e' : '#56eaba';
    const values = [s.direct,s.servedDirect,s.alternate,s.servedAlternate,0,s.unserved];
    panel.querySelectorAll('td').forEach((td,i) => td.textContent = values[i]);
    get('result').textContent = closed
      ? s.diverted+' diverted / h · '+s.unserved+' unserved / h'
      : s.demand+' passages / h · '+(capacity-s.alternate)+' spare on alternate';
    layer.paths.forEach((p,i) => {
      const flow = i ? s.servedAlternate : s.servedDirect;
      p.count = flow ? Math.max(1, Math.round(flow/90)) : 0;
      p.speed = i ? 5 : 7;
      p.color = new Color(i ? 0x009bf5 : closed ? 0xe63443 : 0x00a875);
      for (let j=0; j<p.points.length-1; j++) {
        const offset = (p.segmentStart+j)*6;
        p.color.toArray(colors.array,offset);
        p.color.toArray(colors.array,offset+3);
      }
    });
    colors.needsUpdate = true;
    engine.scheduler.markDirty();
  }
  get('before').onclick = () => { closed = false; render(); };
  get('close-road').onclick = () => { closed = true; render(); };
  panel.oninput = render;
  return {
    hide() { group.visible = false; panel.hidden = true; },
    start() {
      panel.hidden = false;
      group.visible = true;
      closed = false;
      get('hour-input').value = '1080';
      get('capacity').value = '350';
      render();
      let last = performance.now();
      return engine.registerTween(() => {
        const now = performance.now();
        if (now-last < 1000/30) return false;
        layer.update((now-last)/1000,engine.camera,engine.cameraRig.getView().distance,innerHeight);
        last = now;
        return true;
      });
    },
  };
}
