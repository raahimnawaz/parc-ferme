/* The study's car in 3D, shared by the CFD and Car systems tabs. The viewer script and the model load the first
   time a tab asks for them. Pages paint the parts by the material names scripts/cfd_car.py gives them. */
const createCar3d = (() => {
  // Each view: camera orbit at 11 m, and the width and height (m) to keep in frame from there, with room for
  // perspective. The field of view is set from the stage's shape, so phones and wide screens both fit the car.
  const VIEWS = { overview: ['-35deg 70deg', 4.8, 2.6], front: ['0deg 88deg', 2.6, 1.5],
    side: ['-90deg 90deg', 5.6, 1.1], rear: ['180deg 85deg', 2.6, 1.7], top: ['-90deg 0deg', 5.6, 2.0],
    floor: ['-90deg 180deg', 5.6, 2.0], wheels: ['-28deg 48deg', 3.6, 3.9] };
  // A value's colour is mostly self-lit so it matches its key. The scene lights upward faces about 2.7 times over.
  const GLOW = .62, LIT = .14;
  // The air moves by sliding a picture of streaks along its lines, this many times slower than real. STREAK and SHEET
  // are the milliseconds of flow the picture covers each way, as in scripts/cfd_car.py. It ends at STEADY, where every
  // line has streaks, or sits at STILL, where every line is solid.
  const SLOWER = 40, STREAK = 18, SHEET = 200, STEADY = .9, STILL = 2;
  const pen = document.createElement('canvas').getContext('2d');
  const linear = colour => {  // any CSS colour as glTF's 0–1 linear values
    pen.fillStyle = colour;
    return [1, 3, 5].map(k => (parseInt(pen.fillStyle.slice(k, k + 2), 16) / 255) ** 2.2);
  };
  let script = null;
  const loadViewer = ({ viewer, integrity }) => script ??= new Promise((done, broken) => {
    document.head.append(Object.assign(document.createElement('script'), { type: 'module', src: viewer, integrity,
      crossOrigin: 'anonymous', onload: done, onerror: broken }));
  });

  return (stage, { view, alt, zoom = true, status = () => {}, loaded = () => {}, turned = () => {}, failed }) => {
    const car = document.createElement('model-viewer');
    let aimed = view, painted = [{}, {}], flowing = false, parts = null, own = null, broken = false;
    let picture = null, moving = false, seen = false, blown = 0, frame = 0;  // blown: milliseconds of flow so far
    const shown = {};

    function aim(key) {
      // model-viewer applies field-of-view to the stage's shorter side; keep the car within 80% of both sides
      const [orbit, w, h] = VIEWS[key], W = stage.clientWidth || 16, H = stage.clientHeight || 10;
      const s = Math.min(W, H);
      const fov = 2 * Math.atan(Math.max(w * s / W, h * s / H) / (0.8 * 2 * 11)) * 180 / Math.PI;
      aimed = key;
      car.setAttribute('camera-orbit', `${orbit} 11m`);
      car.setAttribute('field-of-view', `${fov.toFixed(1)}deg`);
    }
    // Surfaces are lit. Values are mostly self-lit. Parts named in neither keep the model's own colour.
    function paint(surfaces = {}, values = {}) {
      painted = [surfaces, values];
      if (!parts) return;
      for (const material of parts) {
        const { name } = material, value = values[name], colour = value ?? surfaces[name];
        const key = `${colour} ${value != null}`;
        if (shown[name] === key) continue;
        const rgb = colour && linear(colour);
        material.pbrMetallicRoughness.setBaseColorFactor(
          rgb ? [...rgb.map(c => value ? c * LIT : c), 1] : own[name]);
        if (value || shown[name]?.endsWith('true')) material.setEmissiveFactor(value ? rgb.map(c => c * GLOW) : [0, 0, 0]);
        shown[name] = key;
      }
    }
    // The air is the model's one animation: no size at its start, full size from 1 s. Each time it is shown, the wind
    // comes in from the nose again.
    function air(on) {
      flowing = on;
      blown = 0;
      if (parts) car.currentTime = on ? 1.5 : 0;
      run();
    }
    // Start or stop the streaks. Lines whose streaks haven't started are solid.
    function blow(on) {
      moving = on;
      run();
    }
    function slide() {
      picture?.setOffset(blown || moving ? { u: -(blown / STREAK % 1), v: Math.min(blown / SHEET, STEADY) }
        : { u: 0, v: STILL });
    }
    function run() {
      cancelAnimationFrame(frame);
      slide();
      if (!flowing || !moving || !seen || !picture) return;
      let last = null;
      frame = requestAnimationFrame(function step(now) {
        blown += (now - (last ?? now)) / SLOWER;
        last = now;
        slide();
        frame = requestAnimationFrame(step);
      });
    }
    function fail(reason) {
      if (broken) return;
      broken = true;
      car.remove();
      failed(reason);
    }

    if (!document.createElement('canvas').getContext('webgl2')) {
      fail('The 3D viewer needs WebGL 2, which this browser lacks.');
      return { element: car, aim, paint, air, blow };
    }
    // The camera aims at the middle of the car.
    const attributes = { src: stage.dataset.src, alt, 'camera-target': '0m 0.48m -1.47m', 'camera-controls': '',
      'animation-name': 'air',
      'touch-action': 'pan-y', 'interaction-prompt': 'none', 'min-camera-orbit': 'auto 0deg auto',
      'max-camera-orbit': 'auto 180deg auto', 'min-field-of-view': '4deg', 'max-field-of-view': '70deg',
      'shadow-intensity': '0', ...(zoom ? {} : { 'disable-zoom': '' }) };
    Object.entries(attributes).forEach(([k, v]) => car.setAttribute(k, v));
    aim(view);
    car.addEventListener('progress', e => {
      const p = e.detail.totalProgress;
      if (!broken) status(p < 1 ? `Loading the 3D model · ${Math.round(100 * p)}%` : '');
    });
    car.addEventListener('load', () => {
      if (broken) return;
      // The viewer can't repaint the air's lines. It lists their material twice: by name, and as "Default".
      parts = car.model.materials.filter(m => m.name !== 'air' && m.name !== 'Default');
      own = Object.fromEntries(parts.map(m => [m.name, [...m.pbrMetallicRoughness.baseColorFactor]]));
      paint(...painted);
      air(flowing);
      const wind = car.model.materials.find(m => m.name === 'air');
      wind.ensureLoaded().then(() => {
        picture = wind.pbrMetallicRoughness.baseColorTexture.texture.sampler;
        run();
      });
      status('');
      loaded();
    });
    car.addEventListener('error', () => fail('The 3D model could not be loaded.'));
    car.addEventListener('camera-change', e => {
      if (e.detail.source !== 'user-interaction') return;
      aimed = null;
      turned();
    });
    new ResizeObserver(() => { if (aimed && stage.clientWidth) aim(aimed); }).observe(stage);
    new IntersectionObserver(changes => {  // the air rests while it is off the screen
      seen = changes.at(-1).isIntersecting;
      run();
    }).observe(stage);
    stage.append(car);
    status('Loading the 3D viewer…');
    loadViewer(stage.dataset).catch(() => fail('The 3D viewer could not be loaded.'));
    return { element: car, aim, paint, air, blow };
  };
})();
