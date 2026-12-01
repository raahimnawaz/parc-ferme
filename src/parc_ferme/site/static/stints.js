/* The measured corner and brake tables share a driver and a confirmed tyre set. */
function createStintWorkspace(sets) {
  const get = id => document.getElementById(id);
  const driver = get('stintDriver'), stint = get('stintSet'), lap = get('brakeLap');
  const traffic = get('phaseTraffic'), fuel = get('brakeFuel');
  const selected = () => sets[driver.value][stint.value];
  const signed = (v, digits) => v == null ? '—' : (v > 0 ? '+' : '') + v.toFixed(digits);
  const range = (lo, hi) => lo == null || hi == null || hi < lo ? '—' : lo.toFixed(3) + '–' + hi.toFixed(3);

  function showRows(id, rows, columns, empty) {
    const body = get(id);
    body.replaceChildren();
    if (!rows.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = columns;
      cell.textContent = empty;
      return;
    }
    for (const values of rows) {
      const row = body.insertRow();
      values.forEach((v, i) => {
        const cell = row.insertCell();
        if (i) cell.className = 'n';
        cell.textContent = v;
      });
    }
  }

  function showPhases() {
    const rows = (selected().changes[traffic.value] || []).map(
      ([corner, early, late, earlySplit, lateSplit, total, entry, exit, minimum]) =>
        ['T' + corner, early + '/' + late, earlySplit + '/' + lateSplit,
         signed(total, 3), signed(entry, 3), signed(exit, 3), signed(minimum, 1)]);
    showRows('phaseRows', rows, 7, 'No comparable corner passages on this set.');
  }

  function showBrakes() {
    const timing = selected().laps[lap.value];
    const kg = fuel.value === 'declining' ? timing.fuel : 20;
    get('brakeContext').textContent = driver.value + ' · lap ' + lap.value + ' · tyre age ' + timing.age +
      ' laps · ' + kg.toFixed(1) + ' kg assumed fuel';
    const rows = (timing[fuel.value] || []).map(([corner, lo, hi, frictionLo, frictionHi, interrupted]) =>
      [corner == null ? 'Unassigned' : 'T' + corner, range(lo, hi), range(frictionLo, frictionHi),
       interrupted ? 'Gap at edge' : 'Continuous']);
    showRows('brakeRows', rows, 4, 'No supported braking windows on this lap.');
  }

  function selectStint() {
    const numbers = Object.keys(selected().laps).sort((a, b) => a - b);
    lap.replaceChildren(...numbers.map(n => new Option(n, n)));
    if (driver.value === 'HAM' && numbers.includes('44')) lap.value = '44';
    showPhases();
    showBrakes();
  }

  function selectDriver() {
    const tyreSets = sets[driver.value];
    const numbers = Object.keys(tyreSets).sort((a, b) => a - b);
    stint.replaceChildren(...numbers.map(n => new Option(n + ' · ' + tyreSets[n].compound, n)));
    if (driver.value === 'HAM' && tyreSets['4']) stint.value = '4';
    selectStint();
  }

  driver.addEventListener('change', selectDriver);
  stint.addEventListener('change', selectStint);
  traffic.addEventListener('change', showPhases);
  lap.addEventListener('change', showBrakes);
  fuel.addEventListener('change', showBrakes);
  if (sets.HAM) driver.value = 'HAM';
  selectDriver();
}
