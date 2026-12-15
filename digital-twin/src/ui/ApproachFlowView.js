import * as THREE from 'three';
import { makeProjector } from '../workers/geo-utils.js';
import { arms, summarize, combine } from '../controllers/ApproachFlows.js';
import './traffic-replay.css';
import './approach-flow.css';
import { vectors } from '../controllers/TurnScenarios.js';
import { turnPanel } from './TurnPanel.js';

// Pole-relative east/north offsets from build_allenganj_junction.py.
const colors = ['#22dfbd','#ff9945'];
const format = n => n.toLocaleString('en-IN', {maximumFractionDigits: 1});

function mapLayer(engine) {
  const pole = makeProjector(engine.cityConfig.origin)(80.324388,26.485343);
  const group = new THREE.Group();
  group.position.set(pole.x - 3.02, 1.5, pole.z - 5.99);
  engine.scene.add(group);
  const axes = vectors.map(([east,north])=>new THREE.Vector3(-east,0,north).normalize());
  const layers = axes.map((axis,i) => {
    const arrows = colors.map((color,j) => {
      const shape = new THREE.Shape();
      shape.moveTo(-.5,0);
      for (const [x,y] of [[.5,0],[.5,19],[1.1,19],[0,25],[-1.1,19],[-.5,19]]) shape.lineTo(x,y);
      const geometry = new THREE.ShapeGeometry(shape);
      geometry.rotateX(Math.PI/2);
      const mesh = new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({
        color, side:THREE.DoubleSide, depthTest:false, depthWrite:false, transparent:true, toneMapped:false,
      }));
      mesh.rotation.y = Math.atan2(axis.x,axis.z) + (j ? 0 : Math.PI);
      mesh.position.copy(axis).multiplyScalar(j ? 8 : 33);
      mesh.position.addScaledVector(new THREE.Vector3(axis.z,0,-axis.x), j ? 2.5 : -2.5);
      mesh.renderOrder = 150;
      group.add(mesh);
      return mesh;
    });
    const canvas = document.createElement('canvas');
    canvas.width=512; canvas.height=160;
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace=THREE.SRGBColorSpace;
    const label = new THREE.Sprite(new THREE.SpriteMaterial({
      map:texture, depthTest:false, depthWrite:false, toneMapped:false,
    }));
    label.position.copy(axis).multiplyScalar(48);
    label.position.y=4;
    label.scale.set(34,10.625,1);
    label.renderOrder=151;
    group.add(label);
    return (rows,active,route) => {
      const ctx=canvas.getContext('2d');
      ctx.clearRect(0,0,512,160);
      ctx.fillStyle='#102230';
      ctx.beginPath(); ctx.roundRect(0,0,512,160,24); ctx.fill();
      ctx.textAlign='center'; ctx.fillStyle='white'; ctx.font='bold 42px system-ui';
      ctx.fillText(arms[i],256,60,470);
      rows.forEach((r,j)=>{
        ctx.fillStyle=colors[j]; ctx.font='bold 46px system-ui';
        ctx.fillText((j?'OUT ':'IN ')+r.count+(r.unit ?? ''),128+256*j,127,234);
        arrows[j].scale.x=1+2*Math.sqrt(r.count/Math.max(...rows.map(x=>x.count),1));
        arrows[j].visible=r.count>0;
        arrows[j].material.opacity=route?(route[j]===i?1:.12):active?1:.25;
      });
      label.material.opacity=active?1:.55;
      texture.needsUpdate=true;
    };
  });
  const path=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshBasicMaterial({
    color:0xffdc68,depthTest:false,depthWrite:false,transparent:true,toneMapped:false,
  }));
  path.renderOrder=152;
  group.add(path);
  function draw(rows,arm,route,modeled) {
    layers.forEach((paint,i)=>paint(rows.filter(r=>r.arm===arms[i]),route?route.includes(i):!arm||arm===arms[i],route));
    path.visible=Boolean(modeled);
    if(modeled){
      const ends=route.map((index,j)=>{
        const a=axes[index];
        return a.clone().multiplyScalar(8).addScaledVector(new THREE.Vector3(a.z,0,-a.x),j?2.5:-2.5);
      });
      path.geometry.dispose();
      path.geometry=new THREE.TubeGeometry(new THREE.QuadraticBezierCurve3(ends[0],new THREE.Vector3(),ends[1]),24,.8,8);
    }
    engine.scheduler.markDirty();
  }
  draw.group = group;
  return draw;
}

export async function mountFlows(engine, baseUrl, { integrated = false } = {}) {
  const response=await fetch(baseUrl+'/flows.json');
  if(!response.ok) throw Error('Could not load the Allenganj survey');
  const data=await response.json();
  const root=document.createElement('section');
  root.className='traffic-replay approach-flow';
  root.innerHTML=`
    <div class="traffic-replay__notice">OFFLINE SURVEY · PROVISIONAL</div>
    <h2>Allenganj junction</h2>
    <p>9 December 2026 · IST · UVH26</p>
    <label>Survey interval<select data-window></select></label>
    <div class="turn-tabs"><button data-counts>Approach counts</button><button data-open>Turning movements</button></div>
    <section data-turns hidden></section>
    <section data-summary>
    <label>Approach<select data-arm><option value="">All approaches</option></select></label>
    <label>Map metric<select data-metric><option value="count">Directional counts</option><option value="pcu">Illustrative PCU</option></select></label>
    <label><input type="checkbox" data-show-mix checked> Vehicle mix</label>
    <div data-totals aria-live="polite"></div>
    <div data-arms></div>
    <p data-note></p>
    <label>Vehicle mix<select data-mix><option value="entry">Entering</option><option value="exit">Exiting</option></select></label>
    <div data-bars></div>
    <details><summary>How to read these numbers</summary>
    Arrow direction shows travel relative to the junction. Width compares directions within an approach.
    These are filtered camera proposals. One trip can appear on two approaches. PCU subtotals use illustrative factors and exclude unknowns. No missing time is extrapolated.
    <p data-method></p></details>
    </section>
    <footer><a href="?traffic=allenganj">Camera replay ↗</a> · <a href="?simulation=3d&site=kanpur-002">3D demo ↗</a></footer>`;
  const get=k=>root.querySelector('[data-'+k+']');
  const start=Date.parse('2026-12-09T13:00:00+05:30');
  const time=m=>'13:'+String(m).padStart(2,'0');
  for(const size of [30,15,5]){
    for(let m=0;m<30;m+=size) get('window').add(new Option(time(m)+' – '+time(m+size)+'  ·  '+size+' min',m+','+size));
  }
  arms.forEach(a=>get('arm').add(new Option(a,a)));
  const draw=mapLayer(engine);
  let showTurns=new URLSearchParams(location.search).get('turns')==='1', currentRows;
  const turns=turnPanel(root,data,(i,j,modeled)=>draw(currentRows,'',[i,j],modeled));
  get('open').onclick=()=>{showTurns=true;update();};
  get('counts').onclick=()=>{showTurns=false;update();};
  get('method').textContent=data.policy+' v'+data.version;
  function update(){
    const [offset,minutes]=get('window').value.split(',').map(Number);
    const rows=summarize(data.rows,start+offset*60000,minutes);
    currentRows=rows;
    get('turns').hidden=!showTurns;
    get('summary').hidden=showTurns;
    get('open').setAttribute('aria-pressed',String(showTurns));
    get('counts').setAttribute('aria-pressed',String(!showTurns));
    if(showTurns)return turns({start:start+offset*60000,minutes,rows});
    const arm=get('arm').value;
    const active=rows.filter(r=>!arm||r.arm===arm);
    const totals=['entry','exit'].map(m=>combine(active.filter(r=>r.movement===m)));
    const pcuMode=get('metric').value==='pcu';
    get('totals').innerHTML=totals.map((t,j)=>`<div><b>${j?'Exiting':'Entering'}</b><strong>${pcuMode ? format(t.pcu)+' PCU' : format(t.count)}</strong>${pcuMode ? format(t.count)+' vehicles' : format(t.pcu)+' PCU'}</div>`).join('');
    get('arms').innerHTML='<div><b>Approach'+(pcuMode?' · PCU':'')+'</b><b>In</b><b>Out</b></div>'+arms.map(a=>
      `<div style="opacity:${!arm||arm===a?1:.55}"><span>${a}</span>${rows.filter(r=>r.arm===a).map(r=>'<span>'+(pcuMode?format(r.pcu):r.count)+'</span>').join('')}</div>`).join('');
    const mix=totals[get('mix').value==='entry'?0:1];
    get('bars').hidden=!get('show-mix').checked;
    get('mix').parentElement.hidden=!get('show-mix').checked;
    get('bars').replaceChildren();
    for(const [label,n] of Object.entries(mix.classes).sort((a,b)=>b[1]-a[1])){
      const row=document.createElement('div');
      row.innerHTML='<span></span><meter></meter><b></b>';
      row.firstChild.textContent=label;
      row.lastChild.textContent=n;
      row.children[1].max=mix.count||1;
      row.children[1].value=n;
      get('bars').append(row);
    }
    get('note').textContent=(totals.some(t=>t.partial)?'Partial coverage. ':'')+'Illustrative PCU subtotals exclude '+totals[0].excluded+' entering and '+totals[1].excluded+' exiting vehicles.';
    draw(pcuMode ? rows.map(row => ({ ...row, count: Number(row.pcu.toFixed(1)), unit: ' PCU' })) : rows,arm);
  }
  root.addEventListener('change',update);
  update();
  document.body.append(root);
  if (integrated) {
    root.querySelector('footer').remove();
    root.querySelector('.turn-tabs').hidden = true;
    return {
      root,
      show(mode) {
        root.hidden = !mode;
        draw.group.visible = Boolean(mode);
        if (!mode) return;
        showTurns = mode === 'turns';
        if (!showTurns) get('metric').value = mode;
        update();
      },
    };
  }
  // Keep the junction centered in the unobstructed map area on resize.
  function frameMap() {
    const w = window.innerWidth, h = window.innerHeight;
    const panel = root.getBoundingClientRect();
    const mobile = w <= 700;
    engine.camera.setViewOffset(w, h, mobile ? 20 : (w - panel.left) / 2,
      mobile ? Math.max(0, (h - panel.top - 48) / 2) : 0, w, h);
    engine.scheduler.markDirty();
  }
  frameMap();
  window.addEventListener('resize', frameMap);
}
