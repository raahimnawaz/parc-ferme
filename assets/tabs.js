/* The section and tab rows, and the phone's tab picker. The server writes the buttons; every page with tabs uses this. */
const createTabs = () => {
  const views = [...document.querySelectorAll('.ws-tabs button')];
  const sections = [...document.querySelectorAll('.sections button')];
  const picker = document.getElementById('workspacePicker'), remembered = new Map();
  const find = key => views.find(view => view.dataset.ws === key);
  for (const section of sections) {
    const key = section.dataset.group;
    remembered.set(key, views.find(view => view.dataset.group === key));
    section.onclick = () => remembered.get(key).click();
  }
  picker.onchange = () => find(picker.value).click();
  return {
    views,
    has: key => !!find(key),
    planned: key => 'planned' in find(key).dataset,
    select(key) {
      const active = find(key), { group } = active.dataset;
      remembered.set(group, active);
      sections.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.group === group)));
      for (const view of views) {
        view.hidden = view.dataset.group !== group;
        view.setAttribute('aria-selected', String(view === active));
      }
      picker.replaceChildren(...views.filter(view => !view.hidden).map(view => new Option(view.textContent, view.dataset.ws)));
      picker.value = key;
      const row = active.parentElement;
      row.scrollLeft += active.getBoundingClientRect().left - row.getBoundingClientRect().left
        - (row.clientWidth - active.offsetWidth) / 2;
    }
  };
};
