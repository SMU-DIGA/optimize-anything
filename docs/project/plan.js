(() => {
    'use strict';
    const english = document.documentElement.lang === 'en';
    const byId = id => document.getElementById(id);

    // Route older round bookmarks to the detailed report in the same language.
    const rounds = new Set(Array.from(document.querySelectorAll('a[data-round]'), link => link.hash.slice(1)));
    const moved = new Map([
      ['roadmap', 'next'], ['research-plan', 'next'], ['mission', 'main'],
      ['commercial', 'gap'], ['impact', 'progress'], ['evolution', 'progress'],
      ['validation', 'benchmarks'], ['discrete', 'problems'], ['first-loop', 'example'],
      ['project', 'quickstart'], ['evidence', 'progress']
    ]);
    function followBookmark() {
      const fragment = location.hash.slice(1);
      if (moved.has(fragment)) {
        location.replace('#' + moved.get(fragment));
      } else if (rounds.has(fragment) || /^(round-times|stress-10|timing-chart|tracks|defaults(-v4)?|peer-times|objectives|prior-comparison|trajectory)$/.test(fragment)) {
        const report = new URL(document.querySelector('[data-round]').href);
        report.hash = fragment;
        location.replace(report.href);
      }
    }
    window.addEventListener('hashchange', followBookmark);
    followBookmark();

    const params = new URLSearchParams(location.search);
    const deadlines = [...document.querySelectorAll('input[name="deadline"]')];
    const restored = deadlines.find(input => input.value === params.get('deadline'));
    if (restored) restored.checked = true;

    // Try selections in examples/knapsack.json without sending anything to a server.
    const projects = byId('project-choices');
    const result = byId('choice-result');
    function showSelection() {
      const picked = [...projects.querySelectorAll('input:checked')];
      const spent = picked.reduce((sum, item) => sum + Number(item.value), 0);
      const gain = picked.reduce((sum, item) => sum + Number(item.dataset.return), 0);
      const over = spent - 5;
      const gap = 16 - gain;
      result.dataset.state = over > 0 ? 'over' : gap ? 'feasible' : 'optimal';
      if (english) {
        const status = over > 0 ? `Over budget by ${over}` : gap ? `${gap} below optimum` : 'Proven optimal';
        result.textContent = `Cost ${spent} · Return ${gain} · ${status}`;
      } else {
        const status = over > 0 ? `超预算 ${over} 万元` : gap ? `比最优少 ${gap} 万元` : '已证明最优';
        result.textContent = `花费 ${spent} 万元 · 收益 ${gain} 万元 · ${status}`;
      }
    }
    projects.addEventListener('change', showSelection);
    projects.disabled = false;
    showSelection();

    const hours = byId('hours');
    const model = JSON.parse(byId('example-model').textContent);
    const download = byId('save-example');
    const original = download.getAttribute('href');
    const queryHours = params.get('hours');
    if (/^(?:[4-7](?:\.5)?|8)$/.test(queryHours)) hours.value = queryHours;
    // For 4 <= h <= 8 the two constraints bind at (h-4, 8-h), attaining 4+h.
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
      byId('ceiling').textContent = cost;
      byId('hour-value').textContent = h + ' h';
      hours.setAttribute('aria-valuetext', english ? h + ' hours' : h + ' 小时');
      byId('hours-constraint').textContent = '2x + y ≤ ' + h;
      byId('plot-label').textContent = english
        ? `A and B output in tonnes. The maximum occurs at A = ${x} and B = ${y}.`
        : `横轴为甲的吨数，纵轴为乙的吨数。甲 ${x} 吨、乙 ${y} 吨时利润最大。`;
      byId('proof-equation').textContent = `3x + 2y ≤ 4 + ${h} = ${4+h}`;
      model.constraints[1].rhs = String(h);
      download.href = h === 5 ? original : 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(model, null, 2));
      download.download = h === 5 ? 'production.json' : `production-${h}h.json`;
    }
    hours.addEventListener('input', showProduction);
    hours.parentElement.hidden = false;
    showProduction();

    // Keep the current section, time limit and production example across translations.
    const alternate = document.querySelector('.language a:not([aria-current])');
    const links = [...document.querySelectorAll('#sections a')];
    const sections = links.map(link => byId(link.hash.slice(1)));
    const progress = byId('reading-progress');
    let reading = '';
    let scheduled = false;
    function update() {
      const extent = document.documentElement.scrollHeight - innerHeight;
      progress.style.width = (extent > 0 ? Math.min(100, Math.max(0, scrollY / extent * 100)) : 100) + '%';
      const threshold = Math.max(155, innerHeight / 4);
      const active = sections.filter(node => node.getBoundingClientRect().top <= threshold).pop();
      reading = active?.id || '';
      for (const node of [byId('problems'), byId('deadlines'), byId('example')]) {
        const rect = node.getBoundingClientRect();
        if (rect.top <= threshold && rect.bottom > threshold) reading = node.id;
      }
      if (scrollY < 60) reading = location.hash === '#problems' ? 'problems' : '';
      if (scrollY >= extent - 1 && reading !== 'example') reading = 'quickstart';
      links.forEach((link, i) => {
        const selected = reading === 'example' || reading === 'quickstart' ? sections[i].id === 'quickstart' : sections[i] === active;
        if (selected) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      });
      scheduled = false;
    }
    function schedule() {
      if (!scheduled) { scheduled = true; requestAnimationFrame(update); }
    }
    function syncLink() {
      const url = new URL(alternate.href);
      url.search = '';
      if (hours.valueAsNumber !== 5) url.searchParams.set('hours', hours.value);
      const budget = deadlines.find(input => input.checked);
      if (budget && !budget.defaultChecked) url.searchParams.set('deadline', budget.value);
      url.hash = reading;
      alternate.href = url.href;
    }
    alternate.addEventListener('focus', syncLink);
    alternate.addEventListener('click', syncLink);
    window.addEventListener('scroll', schedule, {passive:true});
    window.addEventListener('resize', schedule);
    update();
})();
