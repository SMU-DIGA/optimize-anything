(() => {
    'use strict';
    const english = document.documentElement.lang === 'en';
    const byId = id => document.getElementById(id);

    // The site used to be one page. Send its bookmarks to the page that now holds the section,
    // and round bookmarks to the detailed report in the same language.
    const aliases = new Map([
      ['roadmap', 'next'], ['research-plan', 'next'], ['mission', 'main'],
      ['commercial', 'gap'], ['impact', 'progress'],
      ['validation', 'benchmarks'], ['discrete', 'problems'], ['first-loop', 'example'],
      ['project', 'quickstart'], ['evidence', 'progress']
    ]);
    const elsewhere = byId('moved') ? JSON.parse(byId('moved').textContent) : {};
    function followBookmark() {
      let fragment = location.hash.slice(1);
      try { fragment = decodeURIComponent(fragment); } catch (error) { return; }
      const renamed = aliases.get(fragment);
      if (renamed) fragment = renamed;
      let target = '';
      if (byId(fragment)) {
        if (renamed) target = '#' + fragment;
      } else if (Object.hasOwn(elsewhere, fragment)) {
        target = document.querySelector(`#sections a[data-page="${elsewhere[fragment]}"]`).href;
      } else if (/^(round-\d+|round-times|stress-10|timing-chart|tracks|defaults(-v4)?|peer-times|objectives|prior-comparison|trajectory)$/.test(fragment)) {
        target = byId('full-report').href;
      }
      if (!target) return;
      const url = new URL(target, location.href);
      url.search = location.search;
      url.hash = fragment;
      location.replace(url.href);
    }
    // Detailed results stay closed until a link points into them.
    function reveal(node) {
      if (!node) return;
      const closed = node.closest('details:not([open])');
      for (let fold = node.closest('details'); fold; fold = fold.parentElement.closest('details')) fold.open = true;
      if (closed) node.scrollIntoView({behavior: 'instant'});
    }
    function openTarget() {
      followBookmark();
      try { reveal(byId(decodeURIComponent(location.hash.slice(1)))); } catch (error) { /* Not a valid address. */ }
    }
    window.addEventListener('hashchange', openTarget);
    openTarget();
    // A second click on the same link does not change the address.
    document.addEventListener('click', event => {
      const link = event.target.closest('a[href^="#"]');
      if (link) reveal(byId(link.hash.slice(1)));
    });

    const params = new URLSearchParams(location.search);
    const deadlines = [...document.querySelectorAll('input[name="deadline"]')];
    const restored = deadlines.find(input => input.value === params.get('deadline'));
    if (restored) { restored.checked = true; reveal(restored); }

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
    if (projects) {
      projects.addEventListener('change', showSelection);
      projects.disabled = false;
      showSelection();
    }

    // Each page carries only some of the interactive parts.
    const hours = byId('hours');
    const model = hours && JSON.parse(byId('example-model').textContent);
    const download = byId('save-example');
    const original = download?.getAttribute('href');
    const commands = byId('local-commands');
    const firstRun = commands?.textContent;
    const queryHours = params.get('hours');
    if (hours && /^(?:[4-7](?:\.5)?|8)$/.test(queryHours)) hours.value = queryHours;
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
      const saved = h === 5 ? 'production.json' : `production-${h}h.json`;
      download.href = h === 5 ? original : 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(model, null, 2));
      download.download = saved;
      // The commands below must solve the model shown here, so they name the file just offered.
      commands.textContent = h === 5 ? firstRun : firstRun
        .replace('examples/production.json', saved)
        .replaceAll('production.cert.json', saved.replace('.json', '.cert.json'));
      // The solver prints exact fractions such as 19/2.
      const objective = Number.isInteger(h) ? 4 + h : `${8 + 2 * h}/2`;
      const note = byId('local-model');
      const code = text => Object.assign(document.createElement('code'), {textContent: text});
      if (english) {
        note.replaceChildren(...(h === 5 ? ['These commands solve the 5-hour model in the repository.']
          : ['These commands solve the model you downloaded, ', code(saved), `, with ${h} machine hours. Move it into the `,
             code('optimize-anything'), ' folder first.']),
          ' The result should show ', code('objective'), ' as ', code(objective), `, which is ${cost} a day.`);
      } else {
        note.replaceChildren(...(h === 5 ? ['这组命令求解仓库自带的 5 小时模型，']
          : ['这组命令求解你下载的 ', code(saved), `（机器工时 ${h} 小时），请先把它放进 `,
             code('optimize-anything'), ' 目录。']),
          '输出的 ', code('objective'), ' 应为 ', code(objective), `，即每天 ${cost}。`);
      }
    }
    if (hours) {
      hours.addEventListener('input', showProduction);
      hours.parentElement.hidden = false;
      showProduction();
    }

    // Keep the current section, time limit and production example across translations.
    const alternate = document.querySelector('.language a:not([aria-current])');
    const sections = [...document.querySelectorAll('main section[id]')];
    const shown = node => node.getClientRects().length > 0;
    const landmarks = ['deadlines', 'example'].map(byId).filter(Boolean);
    const progress = byId('reading-progress');
    let reading = '';
    let scheduled = false;
    function update() {
      const extent = document.documentElement.scrollHeight - innerHeight;
      progress.style.width = (extent > 0 ? Math.min(100, Math.max(0, scrollY / extent * 100)) : 100) + '%';
      const threshold = Math.max(155, innerHeight / 4);
      const active = sections.filter(node => shown(node) && node.getBoundingClientRect().top <= threshold).pop();
      reading = active?.id || '';
      for (const node of landmarks) {
        const rect = node.getBoundingClientRect();
        if (rect.top <= threshold && rect.bottom > threshold) reading = node.id;
      }
      if (scrollY < 60) reading = '';
      scheduled = false;
    }
    function schedule() {
      if (!scheduled) { scheduled = true; requestAnimationFrame(update); }
    }
    function syncLink() {
      const url = new URL(alternate.href);
      url.search = '';
      if (hours && hours.valueAsNumber !== 5) url.searchParams.set('hours', hours.value);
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
