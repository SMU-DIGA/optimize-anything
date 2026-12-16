'use strict';

(() => {
  const dashboard = document.getElementById('oa-dashboard');
  const cases = dashboard.querySelector('#cases');
  const select = dashboard.querySelector('#pick');
  const search = dashboard.querySelector('#search');
  const rows = Array.from(dashboard.querySelectorAll('#cases [data-tags]'));
  const table = dashboard.querySelector('.ledger');
  const count = dashboard.querySelector('#count');

  function filterModels() {
    const name = search.value.trim().toLowerCase();
    let matches = 0;
    for (const row of rows) {
      const group = !select.value || row.dataset.tags.split(' ').includes(select.value);
      row.hidden = !group || !row.dataset.name.toLowerCase().includes(name);
      if (!row.hidden) matches++;
    }
    count.textContent = matches + ' / ' + rows.length;
    dashboard.querySelector('#empty').hidden = matches !== 0;
    table.scrollTop = table.scrollLeft = 0;
  }

  select.addEventListener('change', filterModels);
  search.addEventListener('input', filterModels);
  dashboard.querySelector('#clear').addEventListener('click', () => {
    select.value = search.value = '';
    filterModels();
    search.focus();
  });
  for (const button of dashboard.querySelectorAll('[data-pick]')) {
    button.addEventListener('click', () => {
      search.value = '';
      select.value = button.dataset.pick;
      filterModels();
      if (cases instanceof HTMLDetailsElement) cases.open = true;
      select.focus({preventScroll: true});
      cases.scrollIntoView({block: 'start'});
    });
  }

  const plots = dashboard.querySelectorAll('.batch-bars button');
  for (const choice of plots) {
    choice.addEventListener('click', () => {
      for (const item of plots) item.setAttribute('aria-pressed', String(item === choice));
      dashboard.querySelector('#batch-detail').textContent = choice.getAttribute('aria-label');
    });
  }

  const tabs = dashboard.querySelectorAll('[data-panel]');
  for (const tab of tabs) {
    tab.addEventListener('click', () => {
      for (const other of tabs) {
        other.setAttribute('aria-pressed', String(tab === other));
        dashboard.querySelector('#' + other.getAttribute('aria-controls')).hidden = tab !== other;
      }
    });
  }
  filterModels();
})();
