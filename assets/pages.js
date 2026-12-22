/* Tabs on pages with no session behind them: the season, and races not built yet. */
(() => {
  const tabs = createTabs();
  const landing = tabs.views.find(view => view.getAttribute('aria-selected') === 'true').dataset.ws;
  function show() {
    const asked = new URLSearchParams(location.hash.slice(1)).get('ws');
    const key = tabs.has(asked) ? asked : landing;
    tabs.select(key);
    document.querySelectorAll('.ws').forEach(panel => { panel.hidden = panel.id !== 'ws-' + key; });
  }
  tabs.views.forEach(view => view.addEventListener('click', () => {
    history.pushState(null, '', '#ws=' + view.dataset.ws);
    show();
    scrollTo(0, 0);
  }));
  addEventListener('hashchange', show);
  addEventListener('popstate', show);
  show();
})();
