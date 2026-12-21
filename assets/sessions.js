(() => {
  const form = document.querySelector('.filters');
  const fold = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
  const entries = [...document.querySelectorAll('#sessions li')].map(row => ({
    row, name: fold(row.querySelector('.event-name').textContent + ' ' + row.dataset.circuit)
  }));
  const url = new URL(location.href);
  const fields = ['q', 'year', 'circuit', 'kind'];
  for (const name of fields) {
    const field = form.elements[name];
    field.value = url.searchParams.get(name) || '';
    if (!field.value) field.value = '';
  }
  const update = () => {
    const data = new FormData(form);
    const terms = fold(data.get('q')).split(/\s+/);
    let count = 0;
    for (const {row, name} of entries) {
      row.hidden = !terms.every(term => name.includes(term)) ||
        ['year','circuit','kind'].some(key => data.get(key) && row.dataset[key] !== data.get(key));
      if (!row.hidden) count++;
    }
    document.getElementById('resultCount').textContent = count+' session'+(count===1?'':'s');
    document.getElementById('noResults').hidden = count > 0;
    const current = new URL(location.href);
    for (const name of fields) {
      if (data.get(name)) current.searchParams.set(name, data.get(name));
      else current.searchParams.delete(name);
    }
    history.replaceState(null, '', current);
  };
  form.addEventListener('input', update);
  form.addEventListener('submit', event => {event.preventDefault(); update();});
  form.addEventListener('reset', event => {
    event.preventDefault();
    for (const name of fields) form.elements[name].value = '';
    update();
  });
  update();
})();
