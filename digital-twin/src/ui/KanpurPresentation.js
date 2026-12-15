import './kanpur-presentation.css';

export function presentationHref(query = '') {
  const params = new URLSearchParams(query);
  params.set('demo', '1');
  return '?' + params;
}

export function mountKanpurPresentation(params) {
  document.body.classList.add('is-kanpur-presentation');
  const nav = document.querySelector('.topnav');
  const site = params.get('traffic');
  const simulation = params.get('simulation');
  const selected = params.get('site') ?? (site === 'iitk-gate' ? 'kanpur-051' : 'kanpur-002');
  const survey = site === 'allenganj' && params.get('flows') === '1';
  const turns = survey && params.get('turns') === '1';
  const links = [
    ['Camera map', '', !site && !simulation],
    ['Allenganj', 'traffic=allenganj', site === 'allenganj' && !survey],
    ['IIT Gate', 'traffic=iitk-gate', site === 'iitk-gate'],
    ['Counts & PCU', 'traffic=allenganj&flows=1', survey && !turns],
    ['Turning movements', 'traffic=allenganj&flows=1&turns=1', turns],
    ['City simulation', 'simulation=kanpur', simulation === 'kanpur'],
    ['3D simulation', new URLSearchParams({ simulation: '3d', site: selected }), simulation === '3d'],
  ];
  nav.replaceChildren(...links.map(([label, query, active]) => {
    const link = document.createElement('a');
    link.className = 'navbtn';
    link.textContent = label;
    link.href = presentationHref(query);
    if (active) link.setAttribute('aria-current', 'page');
    return link;
  }));
  const reset = document.createElement('a');
  reset.className = 'navbtn kanpur-reset';
  reset.textContent = 'Reset demo';
  reset.href = presentationHref();
  nav.append(reset);

  document.addEventListener('click', (event) => {
    const link = event.target.closest?.('a[href^="?"]');
    if (!link) return;
    const target = new URL(link.href).searchParams;
    if (!target.size || target.has('traffic') || target.has('simulation')) {
      link.href = presentationHref(target);
    }
  });
}
