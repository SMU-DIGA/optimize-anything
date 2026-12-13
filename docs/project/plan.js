(() => {
    'use strict';
    document.getElementById('print-button').addEventListener('click', () => window.print());
    let closedForPrint = [];
    window.addEventListener('beforeprint', () => {
      closedForPrint = Array.from(document.querySelectorAll('details:not([open])'));
      closedForPrint.forEach(detail => { detail.open = true; });
    });
    window.addEventListener('afterprint', () => {
      closedForPrint.forEach(detail => { detail.open = false; });
      closedForPrint = [];
    });
    document.querySelectorAll('[data-tab-group]').forEach(group => {
      const name = group.dataset.tabGroup;
      const tabs = Array.from(group.querySelectorAll('[role="tab"]'));
      const panels = Array.from(document.querySelectorAll('[data-group="' + name + '"]'));
      const select = tab => {
        tabs.forEach(item => {
          const active = item === tab;
          item.setAttribute('aria-selected', String(active));
          item.tabIndex = active ? 0 : -1;
        });
        panels.forEach(panel => { panel.hidden = panel.id !== tab.dataset.panel; });
      };
      tabs.forEach((tab, index) => {
        tab.addEventListener('click', () => select(tab));
        tab.addEventListener('keydown', event => {
          let next;
          if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
          if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
          if (event.key === 'Home') next = 0;
          if (event.key === 'End') next = tabs.length - 1;
          if (next !== undefined) { event.preventDefault(); select(tabs[next]); tabs[next].focus(); }
        });
      });
      select(tabs.find(tab => tab.getAttribute('aria-selected') === 'true') || tabs[0]);
    });
    const english = document.documentElement.lang === 'en';
    const filters = document.querySelector('#filters');
    const buttons = [...filters.querySelectorAll('[data-filter]')];
    const tasks = [...document.querySelectorAll('.task')];
    const expand = document.querySelector('#expand');
    const visibleTasks = () => tasks.filter(task => !task.hidden);
    function showAction() {
      expand.textContent = visibleTasks().every(task => task.open) ? (english ? 'Collapse all' : '全部收起') : (english ? 'Expand all' : '展开全部');
    }
    function filterTasks(value) {
      buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.filter === value)));
      tasks.forEach(task => { task.hidden = value !== 'all' && task.dataset.status !== value; });
      document.querySelectorAll('.task-group').forEach(group => {
        group.hidden = !group.querySelector('.task:not([hidden])');
      });
      filters.querySelector('.task-count').textContent = english
        ? 'Showing ' + visibleTasks().length + ' of ' + tasks.length
        : '显示 ' + visibleTasks().length + ' / ' + tasks.length + ' 项';
      showAction();
    }
    buttons.forEach(button => button.addEventListener('click', () => filterTasks(button.dataset.filter)));
    expand.addEventListener('click', () => {
      const shown = visibleTasks();
      const open = shown.some(task => !task.open);
      shown.forEach(task => { task.open = open; });
      showAction();
    });
    tasks.forEach(task => task.addEventListener('toggle', showAction));
    filters.hidden = false;
    filterTasks('all');
    function followDeepLink() {
      const target = document.getElementById(location.hash.slice(1));
      if (target && target.matches('details')) target.open = true;
      if (target && target.matches('[role="tabpanel"]')) {
        document.getElementById(target.getAttribute('aria-labelledby')).click();
        target.scrollIntoView();
      }
    }
    window.addEventListener('hashchange', followDeepLink);
    const links = Array.from(document.querySelectorAll('.rail nav a'));
    const sections = links.map(link => document.querySelector(link.getAttribute('href')));
    const progress = document.getElementById('reading-progress');
    let scheduled = false;
    const update = () => {
      const extent = document.documentElement.scrollHeight - window.innerHeight;
      progress.style.width = (extent > 0 ? Math.min(100, Math.max(0, window.scrollY / extent * 100)) : 100) + '%';
      let active = sections[0];
      sections.forEach(section => { if (section.getBoundingClientRect().top <= 150) active = section; });
      links.forEach(link => {
        const chosen = link.getAttribute('href') === '#' + active.id;
        link.classList.toggle('active', chosen);
        if (chosen) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      });
      scheduled = false;
    };
    // Preserve the current section, active results tab and task view across translations.
    const alternatives = document.querySelectorAll('.language a:not([aria-current])');
    const params = new URLSearchParams(location.search);
    const size = document.querySelector('#size-limit');
    const counts = size.dataset.counts.split(',').map(Number);
    const dot = document.querySelector('.fit-plot i');
    const readout = document.querySelector('.fit-tools output');
    function showCapacity() {
      const i = size.valueAsNumber;
      const n = 64 * 2 ** i;
      const variables = n.toLocaleString('en-US');
      const rows = (n * 2).toLocaleString('en-US');
      const mode = english ? (i ? 'Hypothetical' : 'Current') : (i ? '假设' : '当前');
      const message = mode + ' · ' + variables + ' × ' + rows + ' → ' + counts[i] + ' / 240';
      readout.textContent = message;
      size.setAttribute('aria-valuetext', message);
      dot.style.left = (100 * i / (counts.length - 1)) + '%';
      dot.style.bottom = (100 * counts[i] / 240) + '%';
    }
    if (/^(?:[0-9]|1[0-2])$/.test(params.get('size'))) size.value = params.get('size');
    size.addEventListener('input', showCapacity);
    showCapacity();
    size.parentElement.hidden = dot.hidden = false;
    if (buttons.some(b => b.dataset.filter === params.get('filter'))) filterTasks(params.get('filter'));
    for (const index of (params.get('open') || '').split(',')) {
      if (/^\d+$/.test(index) && tasks[index]) tasks[index].open = true;
    }
    showAction();
    const selected = document.getElementById(params.get('view'));
    if (selected && selected.getAttribute('role') === 'tabpanel') {
      document.getElementById(selected.getAttribute('aria-labelledby')).click();
    }
    followDeepLink();
    function syncLink(event) {
      const alt = event.currentTarget;
      const url = new URL(alt.getAttribute('href'), location.href);
      url.search = '';
      const filter = filters.querySelector('[aria-pressed=true]').dataset.filter;
      if (filter !== 'all') url.searchParams.set('filter', filter);
      if (size.valueAsNumber) url.searchParams.set('size', size.value);
      const opened = tasks.flatMap((task, i) => task.open ? [i] : []);
      if (opened.length) url.searchParams.set('open', opened.join(','));
      let id = window.scrollY < 120 ? '' : document.querySelector('.rail nav .active').hash.slice(1);
      const view = document.querySelector('[data-tab-group="results"] [aria-selected="true"]').dataset.panel;
      if (view !== 'coverage') url.searchParams.set('view', view);
      if (id === 'acceptance') id = view;
      url.hash = id;
      alt.href = url.href;
    }
    alternatives.forEach(alt => {
      alt.addEventListener('click', syncLink);
      alt.addEventListener('focus', syncLink);
    });
    const schedule = () => { if (!scheduled) { scheduled = true; requestAnimationFrame(update); } };
    window.addEventListener('scroll', schedule, {passive:true});
    window.addEventListener('resize', schedule);
    if (window.ResizeObserver) new ResizeObserver(schedule).observe(document.querySelector('main'));
    update();
  })();
