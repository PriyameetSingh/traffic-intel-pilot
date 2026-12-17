// Presenter controls use the same layer switch as manual exploration.
export function mountPresenter(nav, visit) {
  const steps = [
    ['cameras','Camera network','Registry','The network covers Kanpur. Two junctions have recordings in this demonstration.'],
    ['city','Evening traffic','Simulation','Where might demand concentrate? Compare midday and evening on the same roads.'],
    ['allenganj','Allenganj replay','Recorded footage','Three cameras show the same junction. The 3D tracks are approximate reconstructions.'],
    ['count','Directional counts','Provisional','Compare vehicles entering and leaving each approach over two 15-minute intervals.'],
    ['pcu','Passenger car units','Illustrative','Weight the same vehicles by class to compare their estimated use of road space.'],
    ['closure','Road closure','Simulation','Close the road, then increase alternate capacity. How much demand can the detour absorb?'],
  ];
  const tools = document.createElement('div');
  tools.className = 'kt-presenter';
  tools.innerHTML = `
    <button class="navbtn" data-tour>Start tour</button>
    <button class="navbtn" data-prev hidden>‹ Back</button>
    <span data-step aria-live="polite" hidden></span>
    <button class="navbtn" data-next hidden>Next ›</button>
    <button class="navbtn" data-full>Full screen</button>`;
  nav.append(tools);
  const cue = document.createElement('aside');
  cue.className = 'kt-cue';
  cue.hidden = true;
  cue.innerHTML = '<small></small><p></p><div></div>';
  document.body.append(cue);
  const get = id => tools.querySelector('[data-'+id+']');
  let index = -1;
  function display(i) {
    index = i;
    const off = i < 0;
    document.body.classList.toggle('kt-touring', !off);
    cue.hidden = off;
    for (const id of ['prev','next','step']) get(id).hidden = off;
    get('tour').textContent = off ? 'Start tour' : 'End tour';
    if (off) return;
    cue.dataset.scene = steps[i][0];
    cue.querySelector('small').textContent = steps[i][2];
    cue.querySelector('p').textContent = steps[i][3];
    cue.querySelector('div').style.width = (i+1)*100/steps.length+'%';
    get('prev').disabled = i === 0;
    get('step').textContent = (i+1)+' / '+steps.length+'   ·   '+steps[i][1];
    get('next').textContent = i === steps.length-1 ? 'Finish' : 'Next ›';
  }
  function go(i) {
    if (i === steps.length) {
      display(-1);
      nav.querySelector('[data-mode="reset"]').click();
      return;
    }
    display(i);
    visit(steps[i][0]);
  }
  get('tour').onclick = () => index < 0 ? go(0) : display(-1);
  get('next').onclick = () => go(index+1);
  get('prev').onclick = () => go(index-1);
  document.addEventListener('keydown', event => {
    if (index < 0 || event.altKey || event.ctrlKey || event.metaKey || event.repeat ||
        event.target.closest('select,input,textarea,[contenteditable]')) return;
    if (event.key === 'ArrowRight') get('next').click();
    else if (event.key === 'ArrowLeft') get('prev').click();
    else if (event.key === 'Escape') display(-1);
    else return;
    event.preventDefault();
  });
  get('full').hidden = !document.fullscreenEnabled;
  get('full').onclick = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      get('full').textContent = 'Use F11';
    }
  };
  document.addEventListener('fullscreenchange', () => {
    get('full').textContent = document.fullscreenElement ? 'Exit full screen' : 'Full screen';
  });
  return mode => {
    if (index < 0) return;
    display(steps.findIndex(([id]) => id === mode));
  };
}
