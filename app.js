(() => {
  const navButtons = [...document.querySelectorAll('.nav-item')];
  const views = [...document.querySelectorAll('.view')];
  const crumb = document.getElementById('crumb-current');
  const titleByView = Object.fromEntries(navButtons.map(button => [button.dataset.view, button.textContent.trim()]));

  function showView(name) {
    const target = document.getElementById(`view-${name}`);
    if (!target) return;
    views.forEach(view => view.classList.toggle('active', view === target));
    navButtons.forEach(button => {
      const active = button.dataset.view === name;
      button.classList.toggle('active', active);
      button.setAttribute('aria-current', active ? 'page' : 'false');
    });
    crumb.textContent = titleByView[name] || 'Overview';
    history.replaceState(null, '', `#${name}`);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  navButtons.forEach(button => button.addEventListener('click', () => showView(button.dataset.view)));
  document.querySelectorAll('[data-open]').forEach(button => button.addEventListener('click', () => showView(button.dataset.open)));
  const initialView = location.hash.slice(1);
  if (initialView && document.getElementById(`view-${initialView}`)) showView(initialView);

  const rangeLabels = { '1m': '· past 1 minute', '5m': '· past 5 minutes', '1h': '· past 1 hour', '6h': '· past 6 hours' };
  const rangeCaption = document.getElementById('range-caption');
  document.querySelectorAll('[data-range]').forEach(button => button.addEventListener('click', () => {
    document.querySelectorAll('[data-range]').forEach(item => item.classList.toggle('selected', item === button));
    rangeCaption.textContent = rangeLabels[button.dataset.range];
  }));

  // Topic and search controls are intentionally transparent: until a verified event
  // feed exists, they do not synthesize or imply that event records are available.
  const topicButtons = [...document.querySelectorAll('[data-topic]')];
  topicButtons.forEach(button => button.addEventListener('click', () => {
    topicButtons.forEach(item => item.classList.toggle('selected', item === button));
    const search = document.getElementById('event-search');
    if (search.value) search.dispatchEvent(new Event('input', { bubbles: true }));
  }));
  document.getElementById('event-search').addEventListener('input', event => {
    const row = document.querySelector('#event-table .empty-row');
    if (row) row.dataset.query = event.target.value.trim();
  });

  const now = new Date();
  document.getElementById('today-chip').textContent = `NBA · ${new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' }).format(now)} UTC`;
})();
