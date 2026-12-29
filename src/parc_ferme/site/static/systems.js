/* The lap cursor is an index into one real lap. Replay channels share distance, not time. */
function createSystemsWorkspace(D, esc, lift, route) {
  const root = document.getElementById('ws-systems');
  const el = id => document.getElementById('sys' + id);
  const { drivers, corners, scale, dx } = D.systems;
  const cache = new Map(), wheels = ['FL', 'FR', 'RL', 'RR'];
  const cyan = '#53d7f4', amber = '#ffac5d', lime = '#89ddaa', violet = '#be9aff';
  const fmt = (v, digits = 1) => Number.isFinite(v) ? v.toFixed(digits) : '—';
  const mid = (a, b) => a == null || b == null ? null : (a+b)/2;
  const scaled = (a, f) => a.map(v => v == null ? null : v/f);
  const band = (a, f) => a.map(row => scaled(row, f));
  const mean = ([a,b]) => a.map((v,i) => mid(v,b[i]));
  const range = (a, b, places = 1) => a == null || b == null ? '—' : fmt(a,places)+'–'+fmt(b,places);
  const clamp = f => Math.min(1,Math.max(0,f));
  const ramp = (v,max,hue=191) => v == null ? '#414449' : `hsl(${hue} 86% ${14+57*clamp(v/max)}%)`;
  const text = (id, v) => { el(id).textContent = v; };
  const time = t => Math.floor(t/60)+':'+(t%60).toFixed(3).padStart(6,'0');
  let lap, driver, code, mode, sim, load, grip, heat, rpm, x, data, index = null, token = 0, frame = 0;
  let original, simulating;
  let charts = [], moving = false, race, ggScale, ggX, mapPoints, mapIndex, visible = false;

  // One mirrored chassis. The upright, disc and tyre are separate so heat and load never share a colour.
  function carView() {
    const half = `<g id="sysHalf" stroke-linejoin="round">
      <path d="M0 12 Q-34 10 -83 23 L-82 46 L-52 44 -22 33 -8 37 H0" fill="url(#sysWing)" stroke="#808791"/>
      <path d="M-82 29 Q-38 19 -7 21 M-81 36 Q-46 32 -10 26 M-78 42 L-44 38 -12 31" fill="none" stroke="#101215" stroke-width="3"/>
      <path d="M-83 22 L-86 25 -86 48 -81 47 -80 20Z" fill="var(--team)"/>
      <path d="M-55 73 L-10 84 -12 90 -55 77Z M-56 107 L-14 93 -12 98 -55 111Z M-54 96 H-10 V99 H-54Z
        M-54 354 L-16 344 -15 352 -54 359Z M-52 367 L-19 364 -17 372 -51 372Z" stroke="#82888f" fill="#34383d"/>
      <path d="M-18 155 L-69 174 -72 315 -46 327 -40 391 H0 V155Z" stroke="#62676c" fill="url(#sysCarbon)"/>
      <path d="M-65 185 L-69 304 -59 319 M-59 190 L-63 294 -55 311 M-54 192 L-57 299" stroke="#484c51" fill="none"/>
      <path d="M0 12 Q-6 12 -7 24 L-13 100 Q-14 127 -20 159 L-19 242 -7 351 H0" fill="url(#sysBodywork)"/>
      <path d="M-6 24 L-12 99 -17 153 L-13 160 -6 94Z" fill="var(--team)"/>
      <path d="M-17 169 Q-45 164 -58 178 L-55 246 Q-48 276 -30 302 L-16 362 -3 342 -4 206Z" fill="url(#sysPod)" stroke="#a3abb1"/>
      <path d="M-53 181 Q-42 170 -23 175 L-26 186 -51 192Z" fill="#060708" stroke="#656a70"/>
      <path d="M-55 203 Q-42 267 -21 292 L-15 357 -26 306 Q-60 258 -55 203" fill="var(--team)"/>
      <path d="M-19 163 L-38 155 -38 152 -18 156Z" fill="#a2a9b0"/>
      <rect x="-50" y="149" width="18" height="8" rx="3" fill="var(--team)" stroke="#8c939a"/>
      <path d="M-28 218 L-45 227 M-27 224 L-43 233 M-26 230 L-42 239 M-25 236 L-40 245 M-24 242 L-38 251 M-23 248 L-36 257" stroke="#141619" stroke-width="3"/>
      <path d="M0 216 L-21 227 Q-19 261 -10 292 L-6 362 H0" fill="url(#sysBodywork)"/>
      <path d="M-11 235 L-4 332 -2 349 -3 237" fill="var(--team)"/>
      <path d="M-6 370 L-8 405 -17 405 -12 372Z" fill="#787f86"/>
      <path d="M0 396 L-53 392 -56 432 H0" fill="url(#sysWing)" stroke="#92989e"/>
      <path d="M-54 404 L0 407 M-55 424 H0" stroke="#080a0d" stroke-width="3"/>
      <path d="M-53 390 L-57 390 -59 434 -53 434Z" fill="var(--team)"/></g>`;
    const body = `<defs>
      <linearGradient id="sysWing" x2="0" y2="1"><stop stop-color="#959da6"/><stop offset=".46" stop-color="#30343b"/><stop offset="1" stop-color="#555d68"/></linearGradient>
      <linearGradient id="sysBodywork"><stop stop-color="#2c323b"/><stop offset=".55" stop-color="#b5bfc9"/><stop offset="1" stop-color="#656e79"/></linearGradient>
      <linearGradient id="sysPod"><stop stop-color="#17191e"/><stop offset=".32" stop-color="#5c636a"/><stop offset=".57" stop-color="#9da7b1"/><stop offset="1" stop-color="#2a2e36"/></linearGradient>
      <pattern id="sysCarbon" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="4" fill="#12151a"/><path d="M0 2L2 0 M2 4L4 2" stroke="#262930"/></pattern>
      ${half}</defs>
      <g transform="translate(260 0)">
        <path d="M0 0V450 M-210 90H210 M-210 359H210" stroke="#22282d" stroke-dasharray="3 6"/>
        <use href="#sysHalf"/><use href="#sysHalf" transform="scale(-1 1)"/>
        <path d="M0 148 Q-24 152 -17 191 L-13 216 H13 L17 191 Q24 152 0 148" fill="#08090b" stroke="#898f96"/>
        <ellipse cy="193" rx="11" ry="13" fill="var(--team)" stroke="white"/>
        <path d="M-9 188Q0 181 9 188" stroke="#08090b" stroke-width="5"/>
        <path d="M-17 200 Q-33 147 0 161 Q33 147 17 200 M0 162V149" stroke="#ced6dc" stroke-width="4" fill="none"/>
        <path d="M-12 212L0 222 12 212 9 225H-9Z" stroke="#979fa7" fill="#0a0b0d"/>
        <text y="419" text-anchor="middle" font-size="11" letter-spacing="3" fill="white">${esc(code)}</text>
      </g>`;
    el('Car').innerHTML = body + wheels.map((w,j) => {
      const left = j%2 === 0, front = j < 2, y = front ? 90 : 359, cx = left ? 189 : 331;
      const tx = left ? 137 : 383, width = front ? 28 : 34;
      return `<g transform="translate(${cx} ${y})">
        <rect id="sysTyre${w}" x="${-width/2}" y="-31" width="${width}" height="62" rx="6" stroke="#a5b4bf"/>
        <path d="M-10 -24 V24 M10 -24 V24 M-6 -29 V29 M6 -29 V29" stroke="#000" opacity=".22" pointer-events="none"/>
        <rect id="sysDisc${w}" x="${left ? 17 : -24}" y="-17" width="7" height="34" rx="3" fill="#414449" stroke="#81868a">
          <title>${front ? 'Front axle heat' : 'Rear disc heat unavailable'}</title></rect></g>
        <g transform="translate(${tx} ${y})" text-anchor="${left?'end':'start'}">
          <path d="M${left?9:-9} 0h${left?19:-19}" stroke="#788289"/>
          <text y="-10" class="sys-wheel">${w}</text><text y="14" id="sysBand${w}" class="sys-band"></text>
        </g>`;
    }).join('');
    const readings = [['Speed','Speed','km/h','Measured'],['Gear','Gear','','Measured'],['RPM','Engine','rpm','Measured'],
      ['GripValue','Grip used','%',simulating?'Replay g':'Derived'],['DiscValue','Front discs','MJ','Model'],['Mass','Fuel at start','kg','Estimate'],
      ['Battery','Battery Δ','MJ','Model']];
    el('Readouts').innerHTML = readings.map(([id,name,unit,source]) =>
      `<div class="sys-reading"><div>${name}<span class="sys-tag">${source}</span></div>
       <output id="sys${id}" class="${id==='Battery'?'sim':''}"></output> <small>${unit}</small></div>`).join('');
  }

  // The same values on the study's car, in 3D. The flat drawing shows until the model has loaded, and stays if it can't.
  const DARK_CAR = { body:'#25282d', wings:'#2e3237', suspension:'#1b1d20' };
  const HUBS = { FL:[.75,-.04], FR:[-.75,-.04], RL:[.71,-3.44], RR:[-.71,-3.44] };  // left of centre and ahead, m
  let car3d = null, pins = null;
  function showCar(view) {
    el('CarStage').dataset.view = view;
    el('CarCredit').hidden = view !== '3d';
    el('CarView').querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.value===view));
  }
  function startCar3d() {
    if (car3d) return;
    const button = el('CarView').querySelector('[value="3d"]');
    button.disabled = true;
    car3d = createCar3d(el('Car3d'), {view:'wheels', alt:'The car in 3D, tyres coloured by load and front wheels by brake heat',
      zoom:false, loaded:()=>{button.disabled = false; showCar('3d');},
      failed:reason=>{button.disabled = true; button.title = reason; showCar('flat');}});
    pins = Object.fromEntries(wheels.map(w=>{
      const pin = document.createElement('div'), [across,along] = HUBS[w];
      pin.className = 'sys-pin';
      pin.slot = 'hotspot-'+w;
      pin.dataset.position = `${across}m 0.78m ${along}m`;
      pin.dataset.normal = `${Math.sign(across)*.35}m 0.94m 0m`;  // hides the far pair when seen from the side
      pin.dataset.visibilityAttribute = 'visible';
      pin.innerHTML = `<small>${w}</small><span></span>`;
      car3d.element.append(pin);
      return [w,pin.lastElementChild];
    }));
  }

  function drawGG() {
    const extent = Math.max(4, ...lap.ring.hi.map((v,i) => (v+Math.abs(lap.ring.x[i]))/scale.g),
      ...lap.ax.map(v=>Math.abs(v)/scale.g), ...lap.ay.map(v=>Math.abs(v)/scale.g));
    ggScale = 100/Math.ceil(extent);
    ggX = value => value*ggScale/scale.g;
    let path = '', pen = 'M', axes = '';
    lap.ax.forEach((a,i) => {
      if (a == null || lap.ay[i] == null) { pen = 'M'; return; }
      path += pen+ggX(a).toFixed(2)+' '+(-ggX(lap.ay[i])).toFixed(2);
      pen = 'L';
    });
    for (let g=-Math.floor(extent); g<=extent; g++) {
      const p = g*ggScale;
      axes += `<path stroke="${g ? '#24282b':'#606871'}" d="M${p} -100V100 M-100 ${p}H100"/>
        ${g && g%2===0 ? `<text x="${p}" y="112">${g}</text><text x="-113" y="${3-p}">${g}</text>` : ''}`;
    }
    el('GG').setAttribute('viewBox','-128 -110 244 241');
    el('GG').innerHTML = `<g fill="#aeb8c1" font-size="10" text-anchor="middle">${axes}
      <text y="128">Longitudinal · g</text><text transform="rotate(-90)" y="-121">Lateral · g</text></g>
      <circle id="sysRing" fill="none" stroke="#53d7f4" opacity=".19"/>
      <path d="${path}" stroke="#c0c8cf" opacity=".75" stroke-width="1.1" fill="none"/>
      <circle id="sysGDot" r="4.5" fill="#53d7f4" stroke="white" stroke-width="1.5"/>`;
  }

  function mapView() {
    const {x:mx, y:my} = D.map, n = mx.length;
    mapIndex = i => Math.round(x[i]/D.L*n)%n;
    mapPoints = mx.map((a,i) => [a,my[i]]);
    const minX = Math.min(...mx), minY = Math.min(...my);
    el('Map').setAttribute('viewBox',[minX-70,minY-70,Math.max(...mx)-minX+140,Math.max(...my)-minY+140].join(' '));
    const key = el('MapChannel').value;
    const [values,low,high,unit] = {
      speed:[lap.ch.v,80,330,' km/h'],gear:[lap.ch.gear,1,8,''],brake:[lap.ch.brk.map(b=>b==null?null:+(b>=50)),0,1,''],
      grip:[mean(grip),0,Math.ceil(Math.max(100,...mean(grip))/10)*10,'%'],heat:[mean(heat),0,2.5,' MJ']
    }[key];
    const colour = v => v == null ? '#494e54' : `hsl(${211-188*clamp((v-low)/(high-low))} 90% 61%)`;
    el('MapKey').innerHTML = key==='brake' ? '<span>Off</span><i class="binary"></i><span>On</span>' :
      `<span>${low}${unit}</span><i></i><span>${high}${unit}</span>`;
    el('Map').innerHTML = mapPoints.map(([a,b],j) => {
      const i = Math.min(x.length-1,Math.round(j/n*D.L/dx)), [c,d] = mapPoints[(j+1)%n];
      return `<path d="M${a} ${b}L${c} ${d}" stroke="${colour(values[i])}" stroke-width="19" stroke-linecap="round"/>`;
    }).join('') + `<circle id="sysPosition" r="26" stroke="white" fill="#050505" stroke-width="12"/>`;
    el('Map').onpointerdown = e => {
      const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(el('Map').getScreenCTM().inverse());
      const distances = mapPoints.map(([a,b])=>Math.hypot(a-p.x,b-p.y));
      stop();
      seek(Math.round(distances.indexOf(Math.min(...distances))*D.L/n/dx));
    };
  }

  function seek(i) {
    if (!visible) return;
    index = i = Math.max(0,Math.min(lap.ch.t.length-1,i));
    el('Scrub').value = i;
    const x0 = x[i], c = D.corners.reduce((a,b) => Math.abs(a.x-x0)<Math.abs(b.x-x0)?a:b);
    const zone = lap.zones.find(z => z.x0<=x0 && z.x1>=x0);
    const turn = zone?.corner ?? (Math.abs(c.x-x0)<140 ? c.n : null);
    const brake = lap.ch.brk[i], pedal = lap.ch.thr[i];
    const phase = brake==null || pedal==null ? 'No pedal data' : brake>=50 ? 'Braking' : pedal<5 ? 'Lift' : 'Throttle '+pedal+'%';
    text('Clock',time(lap.ch.t[i]/1000));
    text('Location',`${Math.round(x0)} m · ${turn?'Turn '+turn+' · ':''}${phase}`);
    el('Scrub').setAttribute('aria-valuetext',el('Location').textContent);
    const heatColour = ramp(data.heat[i],2.5,23), values = {'wheel-front':heatColour, 'wheel-rear':ramp(null)};
    wheels.forEach((w,j)=>{
      const a = load[j][0][i], b = load[j][1][i], tyre = el('Tyre'+w);
      const colour = values['tyre-'+w] = ramp(mid(a,b),8);
      const reading = a==null?'—':b<=0?'Lifts':a<=0?'Lifts–'+fmt(b):range(a,b);
      tyre.setAttribute('fill',colour);
      tyre.dataset.v = range(a,b,2)+' kN';
      tyre.dataset.l = w+' wheel load · model';
      text('Band'+w,reading);
      pins[w].textContent = reading;
      if (j<2) {
        const disc = el('Disc'+w);
        disc.setAttribute('fill',heatColour);
        disc.dataset.v = range(heat[0][i],heat[1][i],2)+' MJ';
        disc.dataset.l = 'Front axle · model';
      }
    });
    car3d.paint(DARK_CAR,values);
    text('Speed',lap.ch.v[i] ?? '—'); text('Gear',lap.ch.gear[i] ?? '—'); text('RPM',rpm[i] ?? '—');
    text('GripValue',fmt(data.grip[i],0)); text('DiscValue',fmt(data.heat[i],2));
    text('Mass',fmt(lap.fuel_kg)); text('Battery',fmt(sim.soc[i]/100,2));
    el('GripValue').dataset.v = range(grip[0][i],grip[1][i])+'%';
    el('GripValue').dataset.l = 'Whole car · derived';
    el('DiscValue').dataset.v = range(heat[0][i],heat[1][i],2)+' MJ';
    el('DiscValue').dataset.l = 'Stored front heat · model';
    const ring = el('Ring'), lo = ggX(lap.ring.lo[i]), hi = ggX(lap.ring.hi[i]);
    ring.setAttribute('cx',ggX(lap.ring.x[i])); ring.setAttribute('r',(hi+lo)/2);
    ring.setAttribute('stroke-width',hi-lo);
    const a = lap.ax[i], b = lap.ay[i], dot = el('GDot');
    dot.setAttribute('visibility',a==null||b==null?'hidden':'visible');
    dot.setAttribute('cx',ggX(a)); dot.setAttribute('cy',-ggX(b));
    el('GValues').innerHTML = `Longitudinal<b>${a==null?'—':fmt(a/scale.g,2)} g</b>Lateral<b>${b==null?'—':fmt(b/scale.g,2)} g</b>`;
    const [mx,my] = mapPoints[mapIndex(i)];
    el('Position').setAttribute('cx',mx); el('Position').setAttribute('cy',my);
    moving = true;
    for (const {u,read} of charts) {
      if (!read) continue;
      u.setCursor({left:u.valToPos(x0,'x'),top:8},false);
      read(i);
    }
    moving = false;
    el('Zones').querySelectorAll('tr').forEach((tr,j)=>tr.classList.toggle('active',zone===lap.zones[j]));
  }

  function stop() {
    cancelAnimationFrame(frame);
    frame = 0;
    text('Play','▶ Play');
  }
  function play() {
    if (frame) return stop();
    if (index===x.length-1) seek(0);
    const time0 = performance.now()-lap.ch.t[index];
    text('Play','Ⅱ Pause');
    function advance(now) {
      if (root.hidden || document.hidden) return stop();
      let next = index;
      while (next+1<x.length && lap.ch.t[next+1]<=now-time0) next++;
      if (next!==index) seek(next);
      if (now-time0>=lap.time*1000) stop();
      else frame = requestAnimationFrame(advance);
    }
    frame = requestAnimationFrame(advance);
  }

  function plot(parent, title, series, opts={}) {
    const box = document.createElement('div');
    box.className = 'sys-plot';
    el(parent).append(box);
    box.innerHTML = `<div class="sys-caption"><span>${esc(title)}</span><output></output></div><div></div>`;
    const out = box.querySelector('output'), canvas = box.lastElementChild;
    const read = i => {
      if (i == null) return;
      const label = opts.race ? 'L'+race[i].lap+' · ' : '';
      out.textContent = label+series.map(({values,name,places=1}) => {
        const val = Array.isArray(values[0]) ? range(values[0][i],values[1][i],places) : fmt(values[i],places);
        return (name ? name+' ' : '')+val;
      }).join('  /  ');
    };
    const columns = [opts.race ? race.map(r=>r.lap) : x], lines = [{}], bands = [];
    for (const {values,colour,dash} of series) {
      const bounds = Array.isArray(values[0]);
      if (bounds) bands.push({series:[lines.length,lines.length+1],fill:colour+'49'});
      for (const y of bounds?[values[1],values[0]]:[values]) {
        columns.push(y);
        lines.push({stroke:colour,width:bounds?1:1.5,dash:dash?[7,5]:[],points:{show:!!opts.race,size:3.5}});
      }
    }
    const axis = {stroke:'#9a9fa6',grid:{stroke:'#1b1e20'},ticks:{show:false},font:'10px "Martian Mono",monospace'};
    const size = {width:Math.max(120,canvas.clientWidth),height:opts.height||125};
    const marker = u => {
      const {ctx,bbox} = u;
      ctx.save();
      ctx.beginPath(); ctx.rect(bbox.left,bbox.top,bbox.width,bbox.height); ctx.clip();
      if (opts.zones) {
        ctx.fillStyle = '#ffac5d25';
        lap.zones.forEach(z=>{
          const left = u.valToPos(z.x0,'x',true);
          ctx.fillRect(left,bbox.top,u.valToPos(z.x1,'x',true)-left,bbox.height);
        });
      }
      ctx.fillStyle = '#ffffff97';
      if (opts.race) ctx.fillRect(u.valToPos(lap.lap,'x',true),bbox.top,1.5,bbox.height);
      if (opts.hundred) ctx.fillRect(bbox.left,u.valToPos(100,'y',true),bbox.width,1.5);
      ctx.restore();
    };
    const cursor = u => {
      // uPlot also fires during layout and for sync recipients. Only the active plot drives distance.
      if (moving || !visible || u.cursor.idx == null || u.cursor.left < 0 || !u.over.matches(':hover')) return;
      if (opts.race) read(u.cursor.idx);
      else if (!frame && u.cursor.idx!==index) seek(u.cursor.idx);
    };
    const scales = {x:{time:false}};
    if (opts.hundred) scales.y = {range:(_,a,b)=>[Math.min(95,a-3),Math.max(105,b+3)]};
    const u = new uPlot({...size,scales,series:lines,bands,legend:{show:false},padding:[9,16,0,0],
      axes:[{...axis,size:23,space:68,values:(_,ticks)=>ticks.map(v=>opts.race?'L'+v:v+' m')},
        {...axis,size:44,side:3,space:28}],
      cursor:{drag:{x:false,y:false},points:{show:false},...(opts.race?{}:{sync:{key:'sys'}})},
      hooks:{draw:[marker],setCursor:[cursor]}},columns,canvas);
    charts.push({parent,box,u,read:opts.race?null:read});
    if (opts.race) read(race.findIndex(r=>r.lap===lap.lap));
    else u.over.addEventListener('pointerleave',()=>seek(index));
  }

  function drawTrend() {
    const n = el('Corner').value;
    const values = [0,1].map(j=>race.map(r=>r.grip?.[n]?.[j] == null ? null : r.grip[n][j]*100/scale.grip));
    for (const chart of charts.filter(c=>c.parent==='Trend')) chart.u.destroy();
    charts = charts.filter(c=>c.parent!=='Trend');
    el('Trend').replaceChildren();
    plot('Trend','Grip at Turn '+n+' · %', [{values,colour:cyan}], {race:true,hundred:true,height:165});
  }

  function plots() {
    for (const c of charts) { c.u.destroy(); c.box.remove(); }
    charts = [];
    if (original.simMotion) plot('Wheels','Longitudinal · g',[
      {name:'Est',values:scaled(original.ax,scale.g),colour:cyan,places:2},
      {name:'Sim',values:scaled(original.simMotion.ax,scale.g),colour:violet,dash:true,places:2}
    ],{zones:true,height:150});
    const names = ['Front left','Front right','Rear left','Rear right'];
    wheels.forEach((w,j) => plot('Wheels',names[j]+' · kN',[{values:load[j],colour:cyan}],{height:110}));
    plot('Heat','Front heat · MJ',[{values:heat,colour:amber,places:2}],{zones:true,height:156});
    const peaks = [0,1].map(j=>race.map(r=>r.heat?r.heat[j]/scale.heat:null));
    const replay = race.map(r=>r.stint==null ? null : D.barcelona.trends?.[code]?.[r.lap]?.peak_mj??null);
    plot('Peak','Peak heat · MJ',[{values:peaks,colour:amber,places:2},{name:'Sim',values:replay,colour:violet,
      dash:true,places:2}],{race:true,height:154});
    plot('Grip','Grip used · %',[{values:grip,colour:cyan}],{hundred:true,height:174});
    drawTrend();
    plot('Engine','Gear · measured',[{values:lap.ch.gear,colour:cyan,places:0}],{height:95});
    plot('Engine','Engine RPM · measured',[{values:rpm,colour:cyan,places:0}],{height:95});
    plot('Fuel','Start fuel · kg · estimate',[{values:race.map(r=>r.fuel_kg??null),colour:amber}],{race:true});
    plot('Energy','Relative charge · MJ · model',[{values:scaled(sim.soc,100),colour:violet,dash:true,places:2}]);
    plot('Energy','Power · kW · model',[{name:'Deploy',values:sim.dep,colour:violet,dash:true,places:0},
      {name:'Harvest',values:sim.reg,colour:lime,dash:true,places:0}]);
  }

  function describe() {
    const replay = D.barcelona.replays[code][mode];
    const row = driver.stint.find(r=>r.lap===lap.lap);
    const alt = mode==='fastest' ? 'typical':'fastest';
    const available = driver.laps[alt].heat[0].some(Number.isFinite);
    el('Support').hidden = !!row?.heat;
    const missing = original.ax.filter((v,i)=>v==null && lap.ch.brk[i]>=50).length;
    const gaps = missing ? 'Telemetry acceleration is missing at '+missing+' braking '+(missing===1?'point.':'points.') :
      'There is a gap during braking.';
    text('Support','Front-disc heat unavailable. '+gaps+' Missing work also affects later heat.'+
      (available ? ' Select the '+alt+' lap for a complete heat trace.' : ''));
    el('MapChannel').querySelector('[value="heat"]').disabled = !row?.heat;
    if (!row?.heat && el('MapChannel').value==='heat') el('MapChannel').value='speed';
    const age = replay.age+' '+(replay.age===1?'lap':'laps');
    text('LapInfo',`L${lap.lap} · ${time(lap.time)} · ${replay.compound} · ${age} on tyres`);
    text('Carry',row?.heat ? (row.carry ? 'Heat carries from the previous lap in this stint.' :
      'Heat starts from a repeating lap because there is no continuous prior lap.') :
      'Heat unavailable. At least one braking sample lacks a supported acceleration estimate.');
    text('TeamFit',`${driver.team} · fitted grip coefficient ${range(driver.mu[0],driver.mu[2],2)} · corner downforce area ${range(driver.cla[0],driver.cla[2],2)} m².`);
    el('Zones').innerHTML = lap.zones.map(z=>`<tr><td><button class="link">${z.corner?'T'+z.corner:'Brake'}</button></td>
      <td class="n">${z.x0}–${z.x1}</td><td class="n">${range(...z.work,2)}</td>
      <td class="n">${range(...z.friction,2)}</td></tr>`).join('') ||
      '<tr><td colspan="4">No supported braking windows</td></tr>';
    el('Zones').querySelectorAll('tr').forEach((tr,j)=>{
      if (lap.zones[j]) tr.onclick=()=>{stop();seek(Math.round(lap.zones[j].x0/dx));};
    });
  }

  async function draw(selected, kind, source='telemetry', distance=null, requestedLap=null) {
    const request = ++token;
    stop();
    visible = false;
    code = drivers.includes(selected) ? selected : drivers[0];
    mode = kind==='typical'?'typical':'fastest';
    el('Driver').value = code;
    el('Lap').querySelectorAll('button').forEach(b=>{
      b.classList.toggle('on',b.value===mode);
      b.setAttribute('aria-pressed',b.value===mode);
    });
    root.style.setProperty('--team',lift(D.cars[code].colour));
    text('LapInfo','');
    el('Coverage').hidden = true;
    el('Scenario').hidden = true;
    text('Status','Loading…');
    el('Body').hidden = true;
    el('Status').hidden = false;
    try {
      if (!cache.has(code)) cache.set(code,fetch(`systems/${encodeURIComponent(code)}.json?v=${encodeURIComponent(D.version)}`)
        .then(r=>{ if(!r.ok) throw new Error('Driver file unavailable'); return r.json(); }));
      const result = await cache.get(code);
      if (request!==token) return;
      driver = result;
      original = driver.laps[mode];
      if (requestedLap != null && requestedLap !== original.lap) {
        text('Coverage','Lap '+requestedLap+' has no Car systems view. Showing '+code+'’s '+mode+
          ' lap '+original.lap+'.');
        el('Coverage').hidden = false;
      }
      simulating = source==='sim' && !!original.simMotion;
      lap = simulating ? {...original,...original.simMotion} : original;
      el('AxControl').hidden = el('AxNote').hidden = !original.simMotion;
      el('Ax').value = simulating ? 'sim' : 'telemetry';
      el('Scenario').hidden = !simulating;
      text('GTag',simulating ? 'Replay longitudinal · g' : 'Derived · g');
      sim = D.barcelona.replays[code][mode].ch;
      x = lap.ch.t.map((_,i)=>i*dx);
      grip = band(lap.grip,scale.grip/100);
      heat = band(lap.heat,scale.heat);
      load = wheels.map((_,j)=>band([lap.load.lo[j],lap.load.hi[j]],scale.load));
      rpm = lap.ch.rpm.map(v=>v==null?null:v*10);
      data = {grip:mean(grip),heat:mean(heat)};
      race = [];
      for (const row of driver.stint) {
        const prev = race.at(-1);
        if (prev && (prev.stint!==row.stint || row.lap!==prev.lap+1)) race.push({lap:(prev.lap+row.lap)/2});
        race.push(row);
      }
    } catch {
      if (request===token) {
        cache.delete(code);
        text('Status','Car systems could not load for '+code+'. Choose a driver or select a lap to retry.');
      }
      return;
    }
    if (root.hidden) return;
    el('Body').hidden = false;
    el('Status').hidden = true;
    el('Scrub').max = x.length-1;
    startCar3d(); carView(); drawGG(); describe(); mapView(); plots();
    visible = true;
    // Start at the first supported braking application. Keep distance when switching laps or drivers.
    if (distance != null) index = Math.round(distance/dx);
    if (index == null) {
      const first = lap.zones[0];
      const centre = first ? (first.x0+first.x1)/2 : 0;
      const valid = x.map((v,i)=>lap.ax[i]==null ? Infinity : Math.abs(v-centre));
      index = valid.indexOf(Math.min(...valid));
    }
    seek(index);
  }
  draw.stop = stop;
  draw.distance = () => visible && index != null ? index*dx : null;
  function change(selected, kind) {
    const source = el('Ax').value;
    route(selected,kind,source);
    draw(selected,kind,source);
  }
  el('Driver').onchange = e => change(e.target.value,mode);
  el('Ax').onchange = () => change(code,mode);
  el('Lap').querySelectorAll('button').forEach(b=>b.onclick=()=>change(code,b.value));
  el('CarView').querySelectorAll('button').forEach(b=>b.onclick=()=>showCar(b.value));
  el('MapChannel').onchange = ()=>{mapView();seek(index);};
  el('Corner').innerHTML = corners.map(n=>`<option value="${n}">Turn ${n}</option>`).join('');
  el('Corner').onchange = drawTrend;
  el('Scrub').oninput = e => {stop();seek(+e.target.value);};
  el('Play').onclick = play;
  new ResizeObserver(()=>{
    if (root.hidden || !visible) return;
    for (const {u,box} of charts) {
      if (box.clientWidth!==u.width) u.setSize({width:box.clientWidth,height:u.height});
    }
    seek(index);
  }).observe(el('Body'));
  return draw;
}
