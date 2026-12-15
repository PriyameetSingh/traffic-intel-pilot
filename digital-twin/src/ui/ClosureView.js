import { Color, Group } from 'three';
import { block, closureScenario, nearbyImpact } from '../controllers/ClosureScenario.js';
import { CityVehicleLayer } from '../layers/CityVehicleLayer.js';
import { estimateJunction, formatSimulatedTime } from '../controllers/CityTrafficSimulation.js';

export function closureView(engine, sidebar, site, mix, neighbors) {
  const panel = document.createElement('section');
  panel.className = 'kt-key kt-closure';
  panel.hidden = true;
  panel.innerHTML = `
    <small>WHAT IF · SIMULATED</small>
    <h2>Allenganj road closure</h2>
    <select data-road aria-label="Road to close">
      <option value="0">Direct road · west block</option>
      <option value="1">Side streets · west block</option>
    </select>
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
      <tr><th data-direct>Selected</th><td></td><td></td></tr>
      <tr><th style="color:#6bd7ff">Alternate</th><td></td><td></td></tr>
      <tr><th>Unserved</th><td>0</td><td></td></tr>
    </tbody></table>
    <p data-result aria-live="polite"></p>
    <div class="kt-capacity">Alternate load <output data-utilization></output>
      <meter data-util min="0" max="1" low=".7" high=".9" optimum=".4"></meter>
    </div>
    <h3>Nearby junctions · assumed split</h3>
    <div data-neighbors></div>
    <p>What if diverted traffic split equally between the two nearest sites? Routes unverified.</p>
    <details><summary>Scenario assumptions</summary>
    Half of simulated Allenganj demand uses this block. The initial split is 60% direct and 40% side streets.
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
  layer.roads.material.depthTest = false;
  layer.roads.renderOrder = 90;
  const colors = layer.roads.geometry.attributes.instanceColorStart.data;
  let closed = false;
  function render() {
    const minute = Number(get('hour-input').value);
    const capacity = Number(get('capacity').value);
    const baseline = estimateJunction(site,mix,minute);
    const road = Number(get('road').value);
    const min = Math.ceil(closureScenario(baseline.flow_per_hour,false,600,road===1).alternate/25)*25;
    get('capacity').min = Math.max(200,min);
    const limit = Math.max(min,capacity);
    get('capacity').value = limit;
    const s = closureScenario(baseline.flow_per_hour,closed,limit,road===1);
    get('before').setAttribute('aria-pressed',String(!closed));
    get('close-road').setAttribute('aria-pressed',String(closed));
    get('hour').textContent = formatSimulatedTime(minute);
    get('limit').textContent = limit;
    get('direct').textContent = closed ? 'Closed' : 'Selected';
    get('utilization').textContent = Math.round(s.alternate*100/limit)+'% → '+Math.round(s.servedAlternate*100/limit)+'%';
    get('util').value = s.servedAlternate/limit;
    const impact = nearbyImpact(s.diverted, neighbors.map(n => estimateJunction(n,mix,minute)));
    get('neighbors').replaceChildren(...impact.map(({name,before,after}) => {
      const row = document.createElement('div');
      const value = document.createElement('b');
      value.textContent = before+' → '+after;
      row.append(name.toLowerCase().replace(' chauraha',''),value);
      return row;
    }));
    get('direct').style.color = closed ? '#ff797e' : '#56eaba';
    const values = [s.direct,s.servedDirect,s.alternate,s.servedAlternate,0,s.unserved];
    panel.querySelectorAll('td').forEach((td,i) => td.textContent = values[i]);
    get('result').textContent = closed
      ? s.diverted+' diverted / h · '+s.unserved+' unserved / h'
      : s.demand+' passages / h · '+(limit-s.alternate)+' spare on alternate';
    layer.paths.forEach((p,index) => {
      const i = index !== road;
      const flow = i ? s.servedAlternate : s.servedDirect;
      p.count = flow ? Math.max(1, Math.round(flow/90)) : 0;
      p.speed = i ? 7-4*(s.servedAlternate/limit) : 7;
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
      get('road').value = '0';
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
