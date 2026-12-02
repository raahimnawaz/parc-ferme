function createRaceTimeline(D, { select, escape, viewBox, outline }) {
  const el = id => document.getElementById(id);
  const driver = el('timelineDriver'), picker = el('timelineLap');
  const overview = el('raceOverview'), detail = el('raceLapDetail');
  const chart = el('raceChart'), map = el('raceLapMap');
  const maps = new Map();
  const clock = t => t == null ? 'Untimed' : Math.floor(t / 60) + ':' + (t % 60).toFixed(3).padStart(6, '0');
  const tags = r => [r.pitIn && 'Pit in', r.pitOut && 'Pit out', r.phase, r.lap === 1 && 'Race start'].filter(Boolean);
  const band = r => r.phase ? '#ffcc52' : r.pitIn || r.pitOut ? '#bfa2fb' : '#76d8cf';
  const speedColours = ['#a88af4', '#63a2e9', '#63d9ca', '#e0ef9d'];
  let code, number, generation = 0;

  function drawChart(rows) {
    const w = Math.max(chart.clientWidth, 260), h = 205, left = 40, right = 14, top = 13, bottom = 28;
    const timed = rows.filter(r => r.time != null);
    if (!timed.length) { chart.textContent = 'No completed lap times.'; return; }
    const end = rows.at(-1).lap;
    const low = Math.floor(Math.min(...timed.map(r => r.time))/5)*5;
    const high = Math.max(low+5, Math.ceil(Math.max(...timed.map(r => r.time))/5)*5);
    const dx = (w-left-right)/end;
    const x = n => left+(n-.5)*dx, y = t => top+(high-t)/(high-low)*(h-top-bottom);
    const markup = [];
    for (let tick = 0; tick <= 4; tick++) {
      const t = low+(high-low)*tick/4;
      markup.push(`<path d="M${left} ${y(t)}H${w-right}" stroke="#29292c"/><text x="${left-7}" y="${y(t)+4}" text-anchor="end">${Number(t.toFixed(1))}</text>`);
    }
    const every = w < 520 ? 20 : 10;
    for (const n of [1, ...Array.from({length:Math.floor((end-1)/every)}, (_,i) => (i+1)*every), end]) {
      if (n !== end && end-n < (w < 520 ? 7 : 3)) continue;
      markup.push(`<text x="${x(n)}" y="${h-5}" text-anchor="middle">L${n}</text>`);
    }
    let line = '', previous;
    for (const r of rows) {
      if (r.phase) markup.push(`<rect x="${x(r.lap)-dx/2}" y="${top}" width="${dx}" height="${h-top-bottom}" fill="#ffcc52" opacity=".11"/>`);
      if (r.time == null) { previous = null; continue; }
      line += (previous === r.lap-1 ? 'L' : 'M') + x(r.lap) + ' ' + y(r.time);
      previous = r.lap;
    }
    markup.push(`<path d="${line}" fill="none" stroke="#78858a" stroke-width="1.25"/>`);
    for (const r of rows) {
      if (r.time != null) markup.push(`<circle cx="${x(r.lap)}" cy="${y(r.time)}" r="${r.pitIn || r.pitOut ? 4.5 : 3}" fill="${band(r)}" stroke="${r.pitIn || r.pitOut ? '#bfa2fb' : '#131315'}"/>`);
      const label = ['Lap '+r.lap, clock(r.time), ...tags(r)].join(' · ');
      markup.push(`<rect class="race-hit" data-number="${r.lap}" x="${x(r.lap)-dx/2}" y="${top}" width="${dx}" height="${h-top}" fill="transparent"><title>${escape(label)}</title></rect>`);
    }
    chart.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Recorded lap times for ${escape(code)}">${markup.join('')}</svg>`;
  }

  function showOverview(rows) {
    el('raceDriverName').textContent = D.cars[code].name;
    const timed = rows.filter(r => r.time != null);
    const best = timed.length ? timed.reduce((a,b) => a.time <= b.time ? a : b) : null;
    el('raceStats').textContent = [D.cars[code].team, rows.length+' recorded laps',
      best && 'Fastest '+clock(best.time)+' on lap '+best.lap].filter(Boolean).join(' · ');
    drawChart(rows);
    const groups = [];
    for (const r of rows) {
      if (groups.at(-1)?.stint === r.stint) groups.at(-1).end = r.lap;
      else groups.push({stint:r.stint, compound:r.compound, start:r.lap, end:r.lap});
    }
    const sets = groups.map(g => {
      const s = document.createElement('span');
      s.className = 'race-set'; s.dataset.compound = g.compound;
      s.textContent = (g.compound || 'Unknown').toLowerCase()+' · L'+g.start+'–'+g.end;
      return s;
    });
    el('raceSets').replaceChildren(...sets);
    const events = rows.filter(r => r.phase || r.pitIn).map(r => {
      const a = document.createElement('button');
      a.textContent = 'Lap '+r.lap+' · '+tags(r).join(' · ')+(r.phase ? ' · '+r.neutralSeconds.toFixed(1)+' s under race control' : '');
      a.onclick = () => select(code, r.lap); return a;
    });
    el('raceEvents').replaceChildren(...(events.length ? events : ['No pit or race-control events recorded.']));
  }

  function baseMap() {
    map.setAttribute('viewBox', viewBox);
    map.innerHTML = `<path d="${outline}" fill="none" stroke="#36383c" stroke-width="20" stroke-linejoin="round"/>`+
      D.map.corners.map(c => `<text x="${c.lx}" y="${c.ly}" text-anchor="middle" fill="#bdbdc6" font-size="43">${escape(c.label)}</text>`).join('');
  }

  async function showLap(r, serial) {
    el('raceLapTitle').textContent = code+' · Lap '+r.lap;
    el('raceLapMeta').textContent = [D.cars[code].name, r.compound && r.compound.toLowerCase()+' tyres',
      r.age != null && 'Tyre age '+r.age+' laps', ...tags(r),
      r.phase && r.neutralSeconds.toFixed(1)+' s under race control'].filter(Boolean).join(' · ');
    el('raceLapTimes').innerHTML = [['Lap',clock(r.time)], ...r.sectors.map((t,i) => ['Sector '+(i+1),t == null ? '—' : t.toFixed(3)+' s'])]
      .map(([label,value]) => `<div><span>${label}</span><b>${value}</b></div>`).join('');
    const link = el('raceReplayLink'), match = D.barcelona?.replays[code]?.fastest;
    link.hidden = match?.lap !== r.lap;
    if (!link.hidden) link.href = '#'+new URLSearchParams({ws:'lap',a:code,b:Object.keys(D.cars).find(c => c !== code),lap:'fastest',sim:'1'});
    baseMap();
    el('raceMapLegend').replaceChildren();
    const status = el('raceMapStatus');
    status.textContent = 'Loading recorded positions…';
    if (!maps.has(code)) {
      const req = fetch('laps/'+encodeURIComponent(code)+'.json?v='+encodeURIComponent(D.version)).then(resp => {
        if (!resp.ok) throw new Error('Lap data unavailable');
        return resp.json();
      });
      maps.set(code, req);
    }
    const source = code;
    try {
      const traces = await maps.get(source);
      if (serial !== generation) return;
      const tr = traces[r.lap];
      if (!tr) { status.textContent = 'Circuit outline only. This lap has no timed position trace.'; return; }
      const breaks = new Set(tr.breaks);
      let paths = '';
      for (let i=1; i<tr.x.length; i++) {
        if (breaks.has(i)) continue;
        const speed = tr.speed[i], colour = speed == null ? '#74777d' : speedColours[Number(speed>=150)+Number(speed>=225)+Number(speed>=300)];
        paths += `<path d="M${tr.x[i-1]} ${tr.y[i-1]}L${tr.x[i]} ${tr.y[i]}" stroke="${colour}" stroke-width="12" stroke-linecap="round"><title>${(tr.ms[i]/1000).toFixed(1)} s · ${speed == null ? 'speed unavailable' : speed+' km/h'}</title></path>`;
      }
      map.insertAdjacentHTML('beforeend', paths);
      el('raceMapLegend').innerHTML = ['<150','150–224','225–299','≥300 km/h'].map((s,i) =>
        `<span><i style="background:${speedColours[i]}"></i>${escape(s)}</span>`).join('');
      status.textContent = 'Recorded position and speed. Gaps in position coverage leave the circuit outline visible.';
    } catch {
      maps.delete(source);
      if (serial === generation) status.textContent = 'Lap positions could not be loaded. Reopen the lap to retry.';
    }
  }

  function draw(selected, lap) {
    code = selected; number = lap; generation++;
    const rows = D.timeline[code];
    driver.value = code;
    picker.replaceChildren(new Option('Pick a lap', ''), ...rows.map(r => new Option('Lap '+r.lap+' · '+clock(r.time), r.lap)));
    const r = rows.find(row => row.lap === number);
    picker.value = r ? String(r.lap) : '';
    detail.hidden = !r; overview.hidden = Boolean(r);
    if (r) showLap(r, generation); else showOverview(rows);
  }
  chart.onclick = e => { const hit = e.target.closest('[data-number]'); if (hit) select(code, +hit.dataset.number); };
  driver.onchange = () => select(driver.value, null);
  picker.onchange = () => select(code, +picker.value || null);
  el('raceBack').onclick = () => { select(code, null); picker.focus(); };
  new ResizeObserver(() => { if (code && !overview.hidden && chart.clientWidth) drawChart(D.timeline[code]); }).observe(chart);
  return draw;
}
