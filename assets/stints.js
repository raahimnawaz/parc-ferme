/* The strip follows the recorded tyre sets. The S6/S7 samples cover only supported green laps. */
function createStintWorkspace(D, esc, lift) {
  const get = id => document.getElementById(id);
  const driver = get('stintDriver'), stint = get('stintSet'), lap = get('brakeLap');
  const traffic = get('phaseTraffic'), fuel = get('brakeFuel');
  const study = () => D.barcelona.sets[driver.value]?.[stint.value];
  const compoundColours = {SOFT: 'var(--s1)', MEDIUM: 'var(--s3)', HARD: 'var(--ink)',
    INTERMEDIATE: 'var(--zone)', WET: 'var(--s2)'};
  const signed = (v, digits) => v == null ? '—' : (v > 0 ? '+' : '') + v.toFixed(digits);
  const validRange = (lo, hi) => Number.isFinite(lo) && Number.isFinite(hi) && hi >= lo;
  const range = (lo, hi, digits = 3) => validRange(lo, hi) ? lo.toFixed(digits)+'–'+hi.toFixed(digits) : '—';
  const median = xs => {
    const v = xs.slice().sort((a,b) => a-b);
    return (v[Math.floor((v.length-1)/2)] + v[Math.floor(v.length/2)])/2;
  };
  let sets = new Map(), rows = [], green = [];
  const plot = get('stintPacePlot'), wearPlot = get('wearPlot'), heatPlot = get('heatPlot');

  function showRows(id, cells, columns, empty) {
    const body = get(id);
    body.replaceChildren();
    if (!cells.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = columns;
      cell.textContent = empty;
    }
    for (const values of cells) {
      const row = body.insertRow();
      values.forEach((v, i) => {
        const cell = row.insertCell();
        if (i) cell.className = 'n';
        cell.textContent = v;
      });
    }
  }

  function drawMap(ranges) {
    const m = D.map, width = 500, pad = 18;
    const xmin = Math.min(...m.x), ymin = Math.min(...m.y);
    const scale = (width-2*pad)/(Math.max(...m.x)-xmin);
    const px = x => pad+(x-xmin)*scale, py = y => 28+(y-ymin)*scale;
    const height = py(Math.max(...m.y))+25;
    const map = get('stintBrakeMap');
    map.setAttribute('viewBox', '0 0 '+width+' '+height);
    const path = m.x.map((x,i) => (i ? 'L' : 'M')+px(x).toFixed(1)+' '+py(m.y[i]).toFixed(1)).join('')+'Z';
    let svg = '<path d="'+path+'" fill="none" stroke="#777" stroke-width="3.5" stroke-linejoin="round"/>';
    for (const c of m.corners.filter(c => c.number === 7 || c.number === 10)) {
      const x = px(c.x), y = py(c.y), colour = c.number === 7 ? 'var(--t7)' : 'var(--t10)';
      const sample = ranges.find(r => r.n === c.number);
      const radius = sample && !sample.reason ? 9*Math.sqrt(Math.max(0,sample.lo)) : 0;
      const labelX = x+(c.number === 7 ? -29 : 22), labelY = y+28;
      svg += `<g><path d="M${x} ${y} L${labelX} ${labelY-5}" stroke="${colour}" stroke-width="1.5"/>
        <circle cx="${x}" cy="${y}" r="${radius}" fill="${colour}" opacity=".38"/>
        <circle cx="${x}" cy="${y}" r="3" stroke="${colour}" fill="${radius ? colour : 'var(--panel)'}"/>
        <rect x="${labelX-18}" y="${labelY-10}" width="36" height="20" rx="3" fill="var(--panel)"/>
        <text x="${labelX}" y="${labelY+5}" text-anchor="middle" fill="${colour}" font-size="15">T${c.number}</text></g>`;
    }
    map.innerHTML = svg;
  }

  function showPhases() {
    const changes = study()?.changes?.[traffic.value] || [];
    showRows('phaseRows', changes.map(([corner, early, late, earlySplit, lateSplit, total, entry, exit, minimum]) =>
      ['T'+corner, early+'/'+late, earlySplit+'/'+lateSplit, signed(total,3), signed(entry,3), signed(exit,3),
       signed(minimum,1)]), 7, 'No comparable corner passages on this set.');
    const corners = [5, 6, 10, 12];
    const times = corners.map(n => changes.find(row => row[0] === n)?.[5]);
    const limit = Math.max(.001, ...times.filter(Number.isFinite).map(Math.abs));
    const bars = get('phaseBars');
    if (!times.some(Number.isFinite)) {
      bars.textContent = 'Too few comparable passages for this traffic selection.';
      return;
    }
    bars.innerHTML = corners.map((n,i) => {
      const t = times[i], barWidth = Number.isFinite(t) ? Math.abs(t)/limit*50 : 0;
      return `<div class="phase-row"><span>T${n}</span><div class="phase-track" aria-hidden="true">
        <i class="${t < 0 ? 'gain' : 'loss'}" style="left:${t < 0 ? 50-barWidth : 50}%;width:${barWidth}%"></i></div>
        <b>${Number.isFinite(t) ? signed(t,3)+' s' : 'No data'}</b></div>`;
    }).join('');
  }

  function showBrakes() {
    const timing = study()?.laps?.[lap.value], record = rows.find(r => r.lap === +lap.value);
    const windows = timing?.[fuel.value] || [];
    const kg = fuel.value === 'fixed_20' ? 20 : timing?.fuel;
    const info = [driver.value+' · lap '+lap.value, record?.phase, record?.pitIn && 'Pit in',
      record?.pitOut && 'Pit out', record?.age != null && 'Tyre age '+record.age+' laps',
      Number.isFinite(kg) && kg.toFixed(1)+' kg assumed fuel'];
    get('brakeContext').textContent = info.filter(Boolean).join(' · ');
    showRows('brakeRows', windows.map(([corner, lo, hi, frictionLo, frictionHi, interrupted]) =>
      [corner == null ? 'Unassigned' : 'T'+corner, range(lo,hi), range(frictionLo,frictionHi),
       interrupted ? 'Gap at edge' : 'Continuous']), 4, 'No supported braking windows on this lap.');
    const ranges = [7,10].map(n => {
      const found = windows.filter(w => w[0] === n);
      if (found.length !== 1) return {n, reason: found.length ? 'Split window' : 'No sample'};
      const [,lo,hi,flo,fhi,interrupted] = found[0];
      if (interrupted) return {n, reason: 'Gap at edge'};
      if (!validRange(lo,hi) || !validRange(flo,fhi)) return {n, reason: 'Bounds unavailable'};
      return {n,lo,hi};
    });
    drawMap(ranges);
    const [a,b] = ranges;
    const verdict = a.reason || b.reason ? 'Incomplete comparison' :
      b.lo > a.hi ? 'T10 required more energy' : a.lo > b.hi ? 'T7 required more energy' : 'Energy ranges overlap';
    get('brakeVerdict').textContent = verdict;
    const max = Math.ceil(Math.max(1,...ranges.map(r => r.hi || 0))*2)/2;
    get('brakeRanges').innerHTML = ranges.map(r => {
      const band = r.reason ? '' : `<i class="energy-band" style="left:${100*r.lo/max}%;width:${100*(r.hi-r.lo)/max}%"></i>`;
      return `<div class="energy-row t${r.n}"><b>T${r.n}</b><div class="energy-track" aria-hidden="true">${band}</div>
        <span>${r.reason || range(r.lo,r.hi,2)+' MJ'}</span></div>`;
    }).join('') + `<div class="energy-axis"><span>0</span><span>${max.toFixed(1)} MJ</span></div>`;
  }

  const sharedToggle = get('sharedPaceToggle');
  function drawPace() {
    if (!plot.clientWidth || !rows.length) return;
    const width = plot.clientWidth, height = 151, left = 44, right = width-12, top = 12, bottom = height-28;
    if (!green.length) { plot.textContent = 'No green lap timing on this set.'; return; }
    const first = rows[0].lap, last = rows.at(-1).lap;
    const forecast = D.barcelona.forecast?.[driver.value] || {};
    const traces = [[forecast, 'forecast-trace', 'var(--s3)', '5 3']];
    if (sharedToggle?.checked) traces.push([D.barcelona.sharedForecast[driver.value] || {}, 'shared-trace', 'var(--s2)', '2 4']);
    const times = green.map(r => r.time);
    for (const [values] of traces) times.push(...green.map(r => values[r.lap]).filter(Number.isFinite));
    const lo = Math.floor(2*Math.min(...times))/2, hi = Math.max(lo+.5, Math.ceil(2*Math.max(...times))/2);
    const x = n => last === first ? (left+right)/2 : left+(n-first)/(last-first)*(right-left);
    const y = t => bottom-(t-lo)/(hi-lo)*(bottom-top);
    const parts = [];
    // Keep neutralised periods on the race-lap axis; they do not enter the pace curve or medians.
    const periods = [];
    for (const r of rows.filter(r => r.phase)) {
      const previous = periods.at(-1);
      if (previous && previous.phase === r.phase && previous.end === r.lap-1) previous.end = r.lap;
      else periods.push({start:r.lap, end:r.lap, phase:r.phase});
    }
    const half = (right-left)/Math.max(1,last-first)/2;
    for (const p of periods) {
      const x0 = Math.max(left,x(p.start)-half), x1 = Math.min(right,x(p.end)+half);
      parts.push(`<rect x="${x0}" y="${top}" width="${x1-x0}" height="${bottom-top}" fill="var(--s3)" opacity=".13"/>`);
      if (x1-x0 >= 29) parts.push(`<text class="period-label" x="${(x0+x1)/2}" y="${top+10}" text-anchor="middle">${esc(p.phase)}</text>`);
    }
    for (const v of [lo, (hi+lo)/2, hi]) {
      parts.push(`<path d="M${left} ${y(v)}H${right}" stroke="var(--line)"/><text x="${left-6}" y="${y(v)+4}" text-anchor="end">${Number(v.toFixed(2))}</text>`);
    }
    for (const n of [...new Set([first, Math.round((first+last)/2), last])]) {
      parts.push(`<text x="${x(n)}" y="${height-4}" text-anchor="middle">L${n}</text>`);
    }
    const third = Math.floor(green.length/3);
    if (third >= 3) {
      for (const group of [green.slice(0,third),green.slice(-third)]) {
        const level = y(median(group.map(r => r.time)));
        parts.push(`<path d="M${x(group[0].lap)} ${level} H${x(group.at(-1).lap)}" stroke="var(--ink2)" stroke-dasharray="3 4"/>`);
      }
    }
    let trace = '', previous;
    for (const r of green) {
      trace += (r.lap === previous+1 ? 'L' : 'M')+x(r.lap)+' '+y(r.time);
      previous = r.lap;
    }
    parts.push(`<path d="${trace}" fill="none" stroke="var(--driver-trace)" stroke-width="2"/>`);
    for (const r of green) {
      parts.push(`<circle cx="${x(r.lap)}" cy="${y(r.time)}" r="3" fill="var(--driver-trace)"/>`);
      if (r.lap === +lap.value) parts.push(`<circle cx="${x(r.lap)}" cy="${y(r.time)}" r="6" fill="none" stroke="#fff" stroke-width="2"/>`);
    }
    for (const [values, cls, colour, dash] of traces) {
      const modelled = green.filter(r => Number.isFinite(values[r.lap]));
      if (!modelled.length) continue;
      let path = '', prior;
      for (const r of modelled) {
        path += (r.lap === prior+1 ? 'L' : 'M')+x(r.lap)+' '+y(values[r.lap]);
        // A short horizontal mark makes isolated supported laps visible too.
        path += 'h0.2';
        prior = r.lap;
      }
      parts.push(`<path class="${cls}" d="${path}" fill="none" stroke="${colour}" stroke-width="2"
        stroke-dasharray="${dash}" stroke-linecap="round"/>`);
    }
    for (const r of green) {
      const step = (right-left)/Math.max(1,last-first);
      parts.push(`<rect data-pace-lap="${r.lap}" x="${x(r.lap)-step/2}" y="${top}" width="${step}" height="${bottom-top}" fill="transparent"><title>Lap ${r.lap} · ${r.time.toFixed(3)} s</title></rect>`);
    }
    plot.innerHTML = `<svg role="img" aria-label="Green lap times in seconds, recorded points and available pace forecasts" viewBox="0 0 ${width} ${height}">${parts.join('')}</svg>`;
  }

  function drawTrend(target, key, unit, label) {
    const width = target.clientWidth;
    if (!width || !rows.length) return;
    const points = D.barcelona.trends[driver.value] || {};
    const values = rows.map(r => points[r.lap]?.[key]).filter(Number.isFinite);
    if (!values.length) {
      target.textContent = 'No '+label.toLowerCase()+' estimate on this set.';
      return;
    }
    const left = 45, right = width-16, top = 12, bottom = 116, height = 147;
    const first = rows[0].lap, last = rows.at(-1).lap;
    const x = n => first === last ? (left+right)/2 : left+(n-first)*(right-left)/(last-first);
    const low = key === 'peak_mj' ? Math.min(...values) : 0, high = Math.max(...values);
    // Round the axis outwards and retain enough precision to see variation within a stint.
    const step = Math.pow(10,Math.floor(Math.log10(Math.max(high-low,.01))))/2;
    const lo = Math.floor(low/step)*step, hi = Math.max(lo+step,Math.ceil(high/step)*step);
    const y = v => bottom-(v-lo)*(bottom-top)/(hi-lo);
    const parts = [];
    for (const v of [hi,(hi+lo)/2,lo]) {
      parts.push(`<path d="M${left} ${y(v)}H${right}" stroke="var(--line)"/>
        <text x="${left-5}" y="${y(v)+4}" text-anchor="end">${Number(v.toFixed(3))}</text>`);
    }
    for (const n of new Set([first,Math.round((first+last)/2),last])) {
      parts.push(`<text x="${x(n)}" y="${height-7}" text-anchor="middle">L${n}</text>`);
    }
    const current = +lap.value;
    parts.push(`<path d="M${x(current)} ${top}V${bottom}" stroke="var(--key)" opacity=".8"/>`);
    let trace = '', previous;
    const dots = [], hits = [];
    const half = (right-left)/Math.max(1,last-first)/2;
    for (const r of rows) {
      const v = points[r.lap]?.[key];
      if (Number.isFinite(v)) {
        trace += (r.lap === previous+1 ? 'L' : 'M')+x(r.lap)+' '+y(v);
        previous = r.lap;
        const active = r.lap === current;
        dots.push(`<circle cx="${x(r.lap)}" cy="${y(v)}" r="${active ? 4.5 : 2.3}" fill="var(--trace)"
          ${active ? 'stroke="white" stroke-width="2"' : ''}/>`);
      }
      const x0 = Math.max(left-5,x(r.lap)-half), x1 = Math.min(right+5,x(r.lap)+half);
      const value = Number.isFinite(v) ? v.toFixed(key === 'peak_mj' ? 3 : 2)+unit : 'No estimate';
      hits.push(`<rect data-trend-lap="${r.lap}" x="${x0}" y="${top}" width="${x1-x0}" height="${bottom-top}"
        fill="transparent"><title>Lap ${r.lap} · ${value}</title></rect>`);
    }
    target.innerHTML = `<svg role="img" aria-label="${label} by race lap (${unit.trim()})" viewBox="0 0 ${width} ${height}">
      ${parts.join('')}<path d="${trace}" fill="none" stroke="var(--trace)" stroke-width="2" stroke-dasharray="5 3"/>
      ${dots.join('')}${hits.join('')}</svg>`;
  }

  const exitPlot = get('exitPlot'), exitRejoin = get('exitRejoin');
  function drawExit() {
    if (!exitPlot) return;
    const item = D.barcelona.pitExits?.[driver.value]?.[stint.value];
    get('exitVisual').hidden = !item?.laps;
    if (!item?.laps) {
      get('exitTitle').textContent = +stint.value === 1 ? 'Starting tyres' : 'Forecast unavailable';
      get('exitContext').textContent = item?.reason || (+stint.value === 1
        ? 'Choose a replacement set to see the forecast issued at its pit exit.' : 'No confirmed pit exit for this set.');
      return;
    }
    get('exitTitle').textContent = driver.value+' · '+(rows[0]?.compound || '')+' · out-lap '+item.first;
    const clock = new Date(item.cutoff).toISOString().slice(11,19)+' UTC';
    const rejoin = item.gap == null ? 'Rejoin gap unavailable. Using earlier traffic.' :
      'Rejoined an estimated '+item.gap.toFixed(1)+' s behind '+item.ahead+'.';
    get('exitContext').textContent = clock+' · '+rejoin+' Pace fit used '+item.training+' earlier training laps, '+
      item.compound_laps+' on this compound.';
    const pts = Object.entries(item.laps).map(([n,v]) => ({n:+n,...v})).filter(r => r.n > item.first);
    if (!pts.length) {
      get('exitVisual').hidden = true;
      get('exitContext').textContent += ' This set ended before a flying lap.';
      return;
    }
    const point = item.laps[lap.value];
    const showRejoin = exitRejoin.checked, radius = p => p.radius ?? item.radius ?? 0;
    const expected = p => showRejoin ? p.traffic : item.usual;
    get('exitSelected').textContent = point && +lap.value > item.first
      ? 'Lap '+lap.value+' · Forecast '+point.baseline.toFixed(3)+' s'+
        (point.actual == null ? ' · Outside the scored green laps' : ' · Recorded '+point.actual.toFixed(3)+' s')+
        (showRejoin ? ' · Rejoin '+point.pace.toFixed(3)+' s' : '')
      : 'Out-lap · The forecast covers subsequent flying laps.';
    const width = exitPlot.clientWidth;
    if (!width) return;
    const left = 42, right = width-14, top = 16, bottom = 139, height = 166;
    const first = pts[0].n, last = pts.at(-1).n;
    const x = n => last === first ? (left+right)/2 : left+(right-left)*(n-first)/(last-first);
    const times = pts.flatMap(p => [p.baseline-radius(p),p.baseline+radius(p),p.actual,showRejoin ? p.pace : null]).filter(Number.isFinite);
    const lo = Math.floor(Math.min(...times)*2)/2, hi = Math.max(lo+.5, Math.ceil(Math.max(...times)*2)/2);
    const y = v => bottom-(v-lo)/(hi-lo)*(bottom-top);
    const line = (a,key,offset=() => 0) => a.map((p,i) => (i?'L':'M')+x(p.n)+' '+y(p[key]+offset(p))).join(' ');
    const parts = [];
    for (const v of [lo,(lo+hi)/2,hi]) {
      parts.push(`<path d="M${left} ${y(v)}H${right}" stroke="var(--line)"/><text x="${left-5}" y="${y(v)+3}" text-anchor="end">${Number(v.toFixed(2))} s</text>`);
    }
    const upper = line(pts,'baseline',radius), lower = line([...pts].reverse(),'baseline',p => -radius(p)).replace('M','L');
    parts.push(`<path d="${upper} ${lower} Z" fill="var(--s3)" opacity=".15"/>`);
    if (showRejoin) parts.push(`<path class="exit-rejoin" d="${line(pts,'pace')}" fill="none" stroke="var(--s2)" stroke-width="2" stroke-dasharray="2 4"/>`);
    parts.push(`<path d="${line(pts,'baseline')}" fill="none" stroke="var(--s3)" stroke-width="2" stroke-dasharray="6 3"/>`);
    if (pts.length === 1) parts.push(`<circle cx="${x(first)}" cy="${y(pts[0].baseline)}" r="3" fill="var(--s3)"/>`);
    if (+lap.value >= first && +lap.value <= last) parts.push(`<path d="M${x(+lap.value)} ${top}V${bottom}" stroke="var(--ink2)" stroke-dasharray="2 3"/>`);
    for (const p of pts.filter(r => Number.isFinite(r.actual))) {
      parts.push(`<circle class="exit-actual" cx="${x(p.n)}" cy="${y(p.actual)}" r="3.5" fill="var(--driver-trace)"/>`);
    }
    for (const n of new Set([first,Math.round((first+last)/2),last])) {
      parts.push(`<text x="${x(n)}" y="${height-6}" text-anchor="middle">L${n}</text>`);
    }
    const step = (right-left)/Math.max(1,last-first);
    for (const p of pts) {
      const l = Math.max(left,x(p.n)-step/2), r = Math.min(right,x(p.n)+step/2);
      parts.push(`<rect data-exit-lap="${p.n}" x="${l}" y="${top}" width="${r-l}" height="${bottom-top}" fill="transparent"><title>Lap ${p.n} · forecast ${p.baseline.toFixed(3)} s</title></rect>`);
    }
    exitPlot.innerHTML = `<svg role="img" aria-label="Pit-exit forecast and recorded green lap times in seconds" viewBox="0 0 ${width} ${height}">${parts.join('')}</svg>`;
    get('exitTraffic').innerHTML = [[expected,'Expected'],[p => p.observed,'Observed']].map(([read,name]) =>
      '<div class="exit-traffic-row"><span>'+name+'</span><div>'+pts.map(p => {
        const value = read(p), known = Number.isFinite(value);
        const title = 'Lap '+p.n+' · '+name+' exposure '+(known ? (100*value).toFixed(0)+'%' : 'unavailable');
        return `<div data-exit-lap="${p.n}" title="${title}" aria-label="${title}" style="--intensity:${known ? .1+.9*value : 0}">${known ? '' : '–'}</div>`;
      }).join('')+'</div></div>').join('');
    if (point && +lap.value > item.first) {
      const fmt = v => Number.isFinite(v) ? Math.round(100*v)+'%' : 'unavailable';
      get('exitSelected').textContent += ' · Traffic exposure '+fmt(expected(point))+' expected / '+fmt(point.observed)+' observed';
    }
  }

  function drawCharts() {
    drawExit();
    drawPace();
    if (wearPlot) {
      drawTrend(wearPlot, 'grip_loss_pct', '%', 'Estimated grip loss');
      drawTrend(heatPlot, 'peak_mj', ' MJ', 'Simulated peak front-disc heat');
    }
  }

  function showTrendValues(row) {
    const point = D.barcelona.trends[driver.value]?.[row.lap];
    get('wearValue').textContent = Number.isFinite(point?.grip_loss_pct) ? point.grip_loss_pct.toFixed(2)+'%' : '—';
    const age = Number.isFinite(row.age) ? row.age+' lap'+(row.age === 1 ? '' : 's')+' on set' : 'Tyre age unavailable';
    const compound = (row.compound || '').toLowerCase();
    get('wearLap').textContent = ['Lap '+row.lap, compound, age].filter(Boolean).join(' · ');
    const supported = Number.isFinite(point?.peak_mj);
    get('heatValue').textContent = supported ? point.peak_mj.toFixed(3)+' MJ' : '—';
    const reason = [row.phase, row.pitIn && 'pit in', row.pitOut && 'pit out'].filter(Boolean).join(' · ');
    get('heatLap').textContent = 'Lap '+row.lap+' · '+(supported ? point.finish_mj.toFixed(3)+' MJ at finish'
      : 'No simulation · '+(reason || 'outside green replay sample'));
  }

  function selectLap() {
    const row = rows.find(r => r.lap === +lap.value);
    get('paceSelection').textContent = 'Lap '+lap.value+' · '+(row?.time != null ? row.time.toFixed(3)+' s' : 'No timing')+
      (row?.green ? ' · Green lap' : ' · Outside green pace sample');
    const forecast = D.barcelona.forecast?.[driver.value]?.[lap.value];
    if (row?.green && Number.isFinite(forecast)) {
      get('paceSelection').textContent += ' · Estimated compound pace '+forecast.toFixed(3)+' s';
    }
    const shared = D.barcelona.sharedForecast?.[driver.value]?.[lap.value];
    if (sharedToggle?.checked && row?.green && Number.isFinite(shared)) {
      get('paceSelection').textContent += ' · Shared-grip pace '+shared.toFixed(3)+' s';
    }
    const gaps = D.barcelona.cornerGaps?.[driver.value]?.[lap.value];
    if (get('trafficTurns')) {
      const covered = (gaps || []).filter(Number.isFinite);
      get('trafficLap').textContent = covered.length
        ? 'Lap '+lap.value+' · Within 2 s at '+covered.filter(v => v < 2).length+' of '+covered.length+' timed turns'
        : 'Lap '+lap.value+' · No supported traffic sample';
      get('trafficTurns').innerHTML = (gaps || []).map((v,i) =>
        `<div class="${Number.isFinite(v) && v < 2 ? 'close' : ''}"><span>T${i+1}</span>
          <b>${Number.isFinite(v) ? v.toFixed(2)+' s' : '—'}</b></div>`).join('');
    }
    if (wearPlot && row) showTrendValues(row);
    drawCharts();
    showBrakes();
  }

  function selectStint(preferredLap) {
    rows = sets.get(stint.value) || [];
    green = rows.filter(r => r.green && Number.isFinite(r.time));
    get('tyreStrip').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.value === stint.value)));
    lap.replaceChildren(...rows.map(r => new Option('Lap '+r.lap, r.lap)));
    const fastest = green.length ? green.reduce((a,b) => a.time <= b.time ? a : b).lap : undefined;
    const firstSample = Object.keys(study()?.laps || {})[0];
    lap.value = String(rows.some(r => r.lap === preferredLap) ? preferredLap : fastest ?? firstSample ?? rows[0]?.lap);
    const third = Math.floor(green.length/3);
    get('ws-stint').querySelector('.median-key').hidden = third < 3;
    get('ws-stint').querySelector('.period-key').hidden = !rows.some(r => r.phase);
    const figure = get('paceFigure'), caption = get('paceCaption');
    if (third >= 3) {
      const early = median(green.slice(0,third).map(r => r.time)), late = median(green.slice(-third).map(r => r.time));
      const diff = Math.round((late-early)*1000)/1000;
      figure.textContent = diff === 0 ? 'Steady pace' : Math.abs(diff).toFixed(Math.abs(diff) < .01 ? 3 : 2)+' s '+(diff > 0 ? 'slower' : 'faster');
      caption.textContent = 'First '+third+' green laps '+early.toFixed(2)+' s → last '+third+' '+late.toFixed(2)+' s (medians).';
    } else {
      figure.textContent = green.length+' green lap'+(green.length === 1 ? '' : 's');
      caption.textContent = 'Nine green laps are needed for an early-to-late comparison.';
    }
    showPhases();
    selectLap();
  }

  function selectDriver(preferredLap) {
    const code = driver.value;
    // Older debriefs contain only sampled set laps, without their race timing.
    const recorded = D.timeline?.[code] || Object.entries(D.barcelona.sets[code] || {}).flatMap(([n,s]) =>
      Object.entries(s.laps).map(([l,r]) => ({lap:+l, stint:+n, compound:s.compound, age:r.age})));
    sets = new Map();
    for (const r of recorded) {
      if (r.stint == null) continue;
      const key = String(r.stint);
      if (!sets.has(key)) sets.set(key, []);
      sets.get(key).push(r);
    }
    const car = D.cars[code];
    get('ws-stint').style.setProperty('--driver-trace', lift(car?.colour || '#ffffff'));
    get('stintSubtitle').textContent = [car?.name || code, car?.team].filter(Boolean).join(' · ');
    const strip = get('tyreStrip');
    strip.replaceChildren(); stint.replaceChildren();
    if (!sets.size) return;
    const entries = [...sets];
    for (const [key, group] of entries) {
      const start = group[0].lap, end = group.at(-1).lap, name = (group[0].compound || 'Unknown').toLowerCase();
      const label = 'Set '+key+' · '+name+' · L'+start+'–'+end;
      stint.add(new Option(key+' · '+name, key));
      const button = document.createElement('button');
      button.value = key; button.title = label; button.setAttribute('aria-label', label);
      button.style.flexGrow = end-start+1;
      button.style.setProperty('--compound', compoundColours[group[0].compound] || '#b4a4c4');
      button.innerHTML = `<span class="strip-label"><b>${esc(name[0].toUpperCase())}</b><span>${esc(name)}</span></span>
        <small>L${start}–${end}</small>`;
      strip.append(button);
    }
    const first = entries[0][1][0].lap, end = entries.at(-1)[1].at(-1).lap;
    get('tyreAxis').innerHTML = '<span>Lap '+first+'</span><span>Lap '+end+'</span>';
    get('stintSpan').textContent = sets.size+' tyre sets';
    const preferred = recorded.find(r => r.lap === preferredLap && r.stint != null);
    stint.value = preferred ? String(preferred.stint) : entries[0][0];
    selectStint(preferredLap);
  }

  for (const button of get('ws-stint').querySelectorAll('[data-medium-driver]')) {
    button.onclick = () => {
      driver.value = button.dataset.mediumDriver;
      selectDriver(Number(button.dataset.start));
      get('paceSelection').tabIndex = -1;
      get('paceSelection').focus({preventScroll:true});
      get('paceSelection').scrollIntoView({block:'center'});
    };
  }
  get('tyreStrip').onclick = e => {
    const button = e.target.closest('button');
    if (button) { stint.value = button.value; selectStint(); }
  };
  plot.onclick = e => {
    const hit = e.target.closest('[data-pace-lap]');
    if (hit) { lap.value = hit.dataset.paceLap; selectLap(); }
  };
  if (exitPlot) {
    exitRejoin.onchange = drawExit;
    get('earlyExit').onclick = () => {
      driver.value = 'HAM';
      const first = D.barcelona.pitExits.HAM[2].first;
      selectDriver(first+1);
    };
    for (const el of [exitPlot,get('exitTraffic')]) el.onclick = e => {
      const hit = e.target.closest('[data-exit-lap]');
      if (hit && rows.some(r => r.lap === +hit.dataset.exitLap)) {
        lap.value = hit.dataset.exitLap; selectLap();
      }
    };
  }
  if (sharedToggle) sharedToggle.onchange = selectLap;
  driver.onchange = () => selectDriver();
  stint.onchange = () => selectStint();
  lap.onchange = selectLap;
  traffic.onchange = showPhases;
  fuel.onchange = showBrakes;
  if (D.barcelona.sets.HAM) driver.value = 'HAM';
  selectDriver(driver.value === 'HAM' ? 44 : undefined);
  const observer = new ResizeObserver(drawCharts);
  observer.observe(plot);
  if (exitPlot) observer.observe(exitPlot);
  for (const chart of [wearPlot, heatPlot].filter(Boolean)) {
    observer.observe(chart);
    chart.onclick = e => {
      const hit = e.target.closest('[data-trend-lap]');
      if (hit) { lap.value = hit.dataset.trendLap; selectLap(); }
    };
  }
  return (code, number) => {
    if (code && D.barcelona.sets[code] && (driver.value !== code || number != null)) {
      driver.value = code;
      selectDriver(number);
    }
    drawCharts();
  };
}
