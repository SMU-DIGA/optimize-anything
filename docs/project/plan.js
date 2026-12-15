(() => {
    'use strict';
    document.getElementById('print-button').hidden = false;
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
      group.hidden = false;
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
    // On 4 <= h <= 8 both resource constraints bind. Their sum bounds
    // profit by 4+h, attained at (h-4, 8-h) in the original box.
    const byId = id => document.getElementById(id);
    const menu = byId('menu');
    const mast = document.querySelector('.mast');
    function toggleMenu(open) {
      mast.classList.toggle('expanded', open);
      menu.setAttribute('aria-expanded', String(open));
    }
    menu.hidden = false;
    mast.classList.add('interactive');
    menu.addEventListener('click', () => toggleMenu(!mast.classList.contains('expanded')));
    document.addEventListener('click', event => {
      if (mast.classList.contains('expanded') && !menu.contains(event.target)) toggleMenu(false);
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && mast.classList.contains('expanded')) {
        toggleMenu(false);
        menu.focus();
      }
    });
    const hours = byId('hours');
    const model = JSON.parse(byId('example-model').textContent);
    const download = byId('save-example');
    const original = download.getAttribute('href');
    const queryHours = new URLSearchParams(location.search).get('hours');
    if (/^(?:[4-7](?:\.5)?|8)$/.test(queryHours)) hours.value = queryHours;
    function showProduction() {
      const h = hours.valueAsNumber;
      const x = h - 4, y = 8 - h, px = 40 + 92 * x, py = 214 - 48 * y;
      const cost = '¥' + ((4 + h) * 1000).toLocaleString('en-US');
      const region = `M40 214H${46*h+40}L${px} ${py}L40 22Z`;
      byId('feasible').setAttribute('d', region);
      byId('stripes').setAttribute('d', region);
      byId('machine').setAttribute('d', `M${40+46*x} 22L${40+46*h} 214`);
      byId('projection').setAttribute('d', `M40 ${py}H${px}V214`);
      byId('best').setAttribute('transform', `translate(${px} ${py})`);
      const coords = byId('coords');
      coords.textContent = `(${x}, ${y})`;
      coords.setAttribute('x', x >= 3 ? '-16' : '18');
      coords.setAttribute('y', x >= 3 ? '-23' : x === 0 ? '18' : '-6');
      coords.setAttribute('text-anchor', x >= 3 ? 'end' : 'start');
      byId('mix').textContent = english ? `A ${x} t · B ${y} t` : `甲 ${x} 吨 · 乙 ${y} 吨`;
      byId('daily').textContent = cost;
      byId('hour-value').textContent = h + ' h';
      hours.setAttribute('aria-valuetext', english ? h + ' hours' : h + ' 小时');
      byId('hours-constraint').textContent = '2x + y ≤ ' + h;
      byId('plot-label').textContent = english
        ? `A and B output in tonnes. The maximum occurs at A = ${x} and B = ${y}.`
        : `横轴为甲的吨数，纵轴为乙的吨数。甲 ${x} 吨、乙 ${y} 吨时利润最大。`;
      byId('proof-equation').textContent = `3x + 2y ≤ 4 + ${h} = ${4+h}`;
      byId('proof-sum').textContent = `3x + 2y = (x + y) + (2x + y) ≤ 4 + ${h} = ${4+h}`;
      byId('proof-text').textContent = english
        ? `At ${h} hours, x = ${x} and y = ${y} use both resources fully. The profit reaches the upper bound of ${cost}, so no feasible plan does better.`
        : `机器可用 ${h} 小时时，甲 ${x} 吨、乙 ${y} 吨正好用完两种资源，利润达到 ${cost} 的上界，因此没有更好的可行方案。`;
      model.constraints[1].rhs = String(h);
      download.href = h === 5 ? original : 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(model, null, 2));
      download.download = h === 5 ? 'production.json' : `production-${h}h.json`;
      byId('custom-command').textContent = `./target/debug/oa solve ${download.download} --output plan-proof.json`;
    }
    hours.addEventListener('input', showProduction);
    hours.parentElement.hidden = false;
    showProduction();

    const copy = byId('copy-run');
    const copyLabel = copy.textContent;
    let resetCopy;
    copy.hidden = false;
    copy.addEventListener('click', async () => {
      const code = byId('run-commands');
      try {
        await navigator.clipboard.writeText(code.textContent);
        copy.textContent = english ? 'Copied' : '已复制';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copy.textContent = english ? 'Selected · Ctrl/Cmd+C' : '已选中 · Ctrl/Cmd+C';
      }
      clearTimeout(resetCopy);
      resetCopy = setTimeout(() => { copy.textContent = copyLabel; }, 2600);
    });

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
      if (!target) return;
      // A result may live inside both a chapter and a tab panel.
      const panel = target.closest('[role="tabpanel"]');
      if (panel) byId(panel.getAttribute('aria-labelledby')).click();
      for (let parent = target.closest('details'); parent; parent = parent.parentElement.closest('details')) {
        parent.open = true;
      }
      if (panel || target.closest('details')) target.scrollIntoView({behavior: 'instant'});
    }
    window.addEventListener('hashchange', followDeepLink);
    // A second visit to an unchanged fragment fires no hashchange event.
    document.addEventListener('click', event => {
      const link = event.target.closest('a[href^="#"]');
      if (link && link.hash === location.hash) followDeepLink();
    });
    const links = Array.from(document.querySelectorAll('.mast nav a'));
    const sections = links.map(link => document.querySelector(link.getAttribute('href')));
    const progress = document.getElementById('reading-progress');
    const readingAnchors = [...document.querySelectorAll('#deadlines, #round-times, #peer-times, #trajectory, #discrete, #cvrp, [data-group="validation"][role="tabpanel"], .oa-chapter > .section[id], .oa-chapter > #idea, #stress-10, #prior-comparison, #objectives, #example, #first-loop, #proof-example, #proof-replay, #guarantee-levels, #candidate-review, #defaults-v4, #defaults, #earlier, #matched-netlib, #matched-method')];
    let readingPosition = '';
    let scheduled = false;
    const update = () => {
      const extent = document.documentElement.scrollHeight - window.innerHeight;
      progress.style.width = (extent > 0 ? Math.min(100, Math.max(0, window.scrollY / extent * 100)) : 100) + '%';
      let active;
      // Keep a section active when the browser centers a shorter translated chart.
      const threshold = Math.max(150, Math.min(260, window.innerHeight / 4));
      sections.forEach(section => { if (section.getBoundingClientRect().top <= threshold) active = section; });
      // Keep the reading position from the last frame. Focusing a sticky
      // language link can scroll the document before its click handler runs.
      readingPosition = active?.id || '';
      for (const node of readingAnchors) {
        if (node.matches('details:not([open])')) continue;
        const rect = node.getBoundingClientRect();
        if (rect.top <= 150 && rect.bottom > 80) readingPosition = node.id;
      }
      if (window.scrollY < 120) readingPosition = location.hash === '#problems' ? 'problems' : '';
      links.forEach(link => {
        const chosen = !!active && link.getAttribute('href') === '#' + active.id;
        link.classList.toggle('active', chosen);
        if (chosen) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      });
      scheduled = false;
    };
    // Preserve the current section, active results tab and task view across translations.
    const alternatives = document.querySelectorAll('.language a:not([aria-current])');
    const params = new URLSearchParams(location.search);
    const validationTabs = [...document.querySelectorAll('[data-tab-group="validation"] [role="tab"]')];
    validationTabs.find(tab => tab.dataset.panel === params.get('sweep'))?.click();
    const deadlines = [...document.querySelectorAll('input[name="deadline"]')];
    const restored = deadlines.find(input => input.value === params.get('deadline'));
    if (restored) restored.checked = true;
    const metrics = [...document.querySelectorAll('input[name="trajectory"]')];
    const chosenMetric = metrics.find(input => input.id === 'oa-' + params.get('metric'));
    if (chosenMetric) chosenMetric.checked = true;
    if (params.get('metric') === 'matches' || params.get('archive') === 'matches') {
      byId('oa-hits').checked = true;
      byId('prior-comparison').open = true;
    }
    const trial = byId('tab-idea-trial');
    if (params.get('idea') === 'trial') trial.click();
    const witnesses = [...document.querySelectorAll('input[name="witness"]')];
    const restoredWitness = witnesses.find(input => input.id === params.get('point'));
    if (restoredWitness) restoredWitness.checked = true;
    const costTabs = Array.from(document.querySelectorAll('[data-tab-group="cost"] [role="tab"]'));
    costTabs.find(tab => tab.dataset.panel === params.get('workload'))?.click();
    const size = document.querySelector('#size-limit');
    const counts = size.dataset.counts.split(',').map(Number);
    const dot = document.querySelector('.fit-plot i');
    const readout = document.querySelector('.fit-tools output');
    const targets = document.querySelectorAll('.capacity-gap [data-target]');
    function showCapacity() {
      const i = size.valueAsNumber;
      const n = 64 * 2 ** i;
      const variables = n.toLocaleString('en-US');
      const rows = (n * 2).toLocaleString('en-US');
      const mode = english ? (i ? 'Hypothetical' : 'Current') : (i ? '假设' : '当前');
      const message = mode + ' · ' + variables + ' × ' + rows + ' → ' + counts[i] + ' / 240';
      readout.textContent = message;
      targets.forEach(el => { el.textContent = Math.max(0, Number(el.dataset.target) - counts[i]); });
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
    const families = [...document.querySelectorAll('#problems details')];
    const expanded = new Set(params.getAll('family'));
    families.forEach(item => { if (expanded.has(item.id)) item.open = true; });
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
      const budget = deadlines.find(input => input.checked);
      if (budget && !budget.defaultChecked) url.searchParams.set('deadline', budget.value);
      const metric = metrics.find(input => input.checked);
      if (metric !== metrics[0]) url.searchParams.set('metric', metric.id.slice(3));
      if (byId('prior-comparison').open && byId('oa-hits').checked) url.searchParams.set('archive', 'matches');
      if (filter !== 'all') url.searchParams.set('filter', filter);
      if (size.valueAsNumber) url.searchParams.set('size', size.value);
      const sweep = validationTabs.find(tab => tab.getAttribute('aria-selected') === 'true').dataset.panel;
      if (sweep !== validationTabs[0].dataset.panel) url.searchParams.set('sweep', sweep);
      const workload = costTabs.find(tab => tab.getAttribute('aria-selected') === 'true').dataset.panel;
      if (workload !== 'cost-all') url.searchParams.set('workload', workload);
      const opened = tasks.flatMap((task, i) => task.open ? [i] : []);
      if (opened.length) url.searchParams.set('open', opened.join(','));
      families.forEach(item => { if (item.open) url.searchParams.append('family', item.id); });
      if (hours.valueAsNumber !== 5) url.searchParams.set('hours', hours.value);
      if (trial.getAttribute('aria-selected') === 'true') url.searchParams.set('idea', 'trial');
      const witness = witnesses.find(input => input.checked);
      if (witness && !witness.defaultChecked) url.searchParams.set('point', witness.id);
      let id = readingPosition;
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
