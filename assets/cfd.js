/* The Car page: the study's car, with the air moving round it from our own run. */
(() => {
  const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
  // The scene's light lifts these greys to white without losing the car's shape.
  const WHITE_CAR = { body: '#a6abb1', wings: '#a6abb1', suspension: '#34373c', 'wheel-front': '#4a4e55',
    'wheel-rear': '#4a4e55', 'tyre-FL': '#2b2e33', 'tyre-FR': '#2b2e33', 'tyre-RL': '#2b2e33', 'tyre-RR': '#2b2e33' };
  const stage = $('#cfdStage'), status = $('#cfdStatus'), render = $('#cfdRender');
  const cams = $$('#cfdCams button'), modes = $$('[data-cfd-view]');
  const cfd = createCar3d(stage, { view: 'overview', alt: '3D model of the car from the study',
    status: text => { status.textContent = text; },
    turned: () => cams.forEach(b => b.classList.remove('on')),
    failed: reason => {
      [...modes, ...cams].forEach(b => { b.disabled = true; });
      status.textContent = `${reason} Showing the study’s flow render instead.`;
      render.src = render.dataset.src;
      render.hidden = false;
      stage.hidden = $('#cfdKey').hidden = true;
    } });
  modes.forEach(b => { b.onclick = () => {
    const flow = b.dataset.cfdView === 'flow';
    modes.forEach(x => x.classList.toggle('on', x === b));
    $('#cfdKey').hidden = !flow;
    cfd.element.alt = '3D model of the car from the study' + (flow ? ', with air flowing round it' : '');
    cfd.paint(flow ? WHITE_CAR : {});
    cfd.air(flow);
  }; });
  cams.forEach(b => { b.onclick = () => {
    cams.forEach(x => x.classList.toggle('on', x === b));
    cfd.aim(b.dataset.cam);
  }; });
  // The air moves, unless the visitor's system asks for less motion.
  const play = $('#cfdPlay');
  let blowing = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  const blow = () => {
    play.textContent = blowing ? 'Ⅱ Pause' : '▶ Play';
    cfd.blow(blowing);
  };
  play.onclick = () => {
    blowing = !blowing;
    blow();
  };
  blow();
})();
