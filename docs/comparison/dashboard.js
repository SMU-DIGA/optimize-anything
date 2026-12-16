'use strict';

const select = document.querySelector('#pick');
const search = document.querySelector('#search');
const rows = Array.from(document.querySelectorAll('#cases [data-tags]'));
const table = document.querySelector('.ledger');
const count = document.querySelector('#count');

function filterModels() {
  const name = search.value.trim().toLowerCase();
  let matches = 0;
  for (const row of rows) {
    const group = !select.value || row.dataset.tags.split(' ').includes(select.value);
    row.hidden = !group || !row.dataset.name.toLowerCase().includes(name);
    if (!row.hidden) matches++;
  }
  count.textContent = matches + ' / ' + rows.length;
  document.querySelector('#empty').hidden = matches !== 0;
  table.scrollTop = table.scrollLeft = 0;
}

select.addEventListener('change', filterModels);
search.addEventListener('input', filterModels);
document.querySelector('#clear').addEventListener('click', () => {
  select.value = search.value = '';
  filterModels();
  search.focus();
});
for (const button of document.querySelectorAll('[data-pick]')) {
  button.addEventListener('click', () => {
    search.value = '';
    select.value = button.dataset.pick;
    filterModels();
    select.focus({preventScroll: true});
    document.querySelector('#cases').scrollIntoView();
  });
}

const tabs = document.querySelectorAll('[data-panel]');
for (const tab of tabs) {
  tab.addEventListener('click', () => {
    for (const other of tabs) {
      other.setAttribute('aria-pressed', String(tab === other));
      document.getElementById(other.getAttribute('aria-controls')).hidden = tab !== other;
    }
  });
}
filterModels();
