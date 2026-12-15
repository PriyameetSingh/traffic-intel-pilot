// Presenter controls use the same layer switch as manual exploration.
export function mountPresenter(nav, visit) {
  const steps = [
    ['cameras','Camera network'],
    ['allenganj','Allenganj replay'],
    ['count','Directional counts'],
    ['pcu','Passenger car units'],
    ['turns','Turning evidence'],
    ['iitk-gate','IIT Gate replay'],
    ['city','Evening demand'],
    ['closure','Road closure'],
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
  const get = id => tools.querySelector('[data-'+id+']');
  let index = -1;
  function display(i) {
    index = i;
    const off = i < 0;
    for (const id of ['prev','next','step']) get(id).hidden = off;
    get('tour').textContent = off ? 'Start tour' : 'End tour';
    if (off) return;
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
