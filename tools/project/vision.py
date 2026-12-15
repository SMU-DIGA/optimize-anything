"""What the project is building: three goals and the improvement loop, each with today's standing."""


def render(lang, card):
    def t(en, zh):
        return en if lang == 'en' else zh

    lp, mip = card['families']['lp'], card['families']['mip']
    measured = sum(any(c['state'] == 'full' for c in family['cells'].values()) for family in card['families'].values())
    solved = lp['peers']['engines']['highs']['optimal']
    versus = mip['cells']['peers']
    behind = versus['total'] - versus['done']
    if measured != 2 or solved <= lp['fresh'] or not behind:
        raise ValueError('Review the standing quoted beside each goal')
    goals = [
        (t('AI improves the solver', '由 AI 改进求解器'),
         t('AI proposes each change to the algorithms. People set the rules: which problems to test, what counts as evidence and who checks it.',
           '算法改动由 AI 提出。人只负责定规则：用哪些题来测，什么证据才算数，由谁来核验。'),
         t('All 21 rounds remain experimental.', '已完成 21 轮，成果都还是实验代码。')),
        (t('Every classic optimization problem', '覆盖各类经典优化问题'),
         t('Linear, mixed-integer, convex, nonconvex, combinatorial and black-box optimization, described and solved through one entry point.',
           '线性规划、混合整数规划、凸优化、非凸优化、组合优化和黑盒优化，都从同一个入口描述和求解。'),
         t(f'Only {measured} of the 6 families have at least one fully measured dimension.', f'6 类中有 {measured} 类至少测全了一个维度。')),
        (t('Better than expert-built solvers, and checkable', '超越专家开发的求解器，结果人人可验'),
         t('We compare solution quality and time with COPT, HiGHS and others on the same machine and limits. Every answer carries a certificate that a separate program checks without repeating the search.',
           '与 COPT、HiGHS 等求解器同机、同时限比较解的质量和耗时。每个结果都带证书，独立程序无需重新搜索就能核验。'),
         t(f'Within 10 seconds v16 proves {lp["fresh"]} of {lp["catalog"]} LPs optimal. HiGHS reports {solved} solved, with no proof. '
           f'On {behind} of {versus["total"]} integer programs a peer does better than v19.',
           f'10 秒内，v16 证明了 {lp["catalog"]} 道线性规划题中的 {lp["fresh"]} 道最优，HiGHS 报告解出 {solved} 道，但不带证明。'
           f'{versus["total"]} 道整数规划题中，有 {behind} 道对照求解器的结果比 v19 好。')),
    ]
    cards = ''.join(f'''<article><b aria-hidden="true">{i}</b><h3>{title}</h3><p>{body}</p>
          <p class="oa-now"><span>{t('Today', '现状')}</span>{today}</p></article>''' for i, (title, body, today) in enumerate(goals, 1))
    steps = [
        ('propose', t('Propose', '提出改动'),
         t('AI reads the last round’s feedback and proposes one change to an algorithm.', 'AI 读取上一轮的反馈，提出一项算法改动。')),
        ('evaluate', t('Evaluate', '全面评测'),
         t('The candidate runs on public problems from every family, beside COPT and HiGHS.', '候选算法在各类公开题上运行，COPT 和 HiGHS 同场。')),
        ('verify', t('Verify', '独立核验'),
         t('A fixed checker replays every solution and proof. A candidate cannot change it.', '固定的检查器复验每个解和证明，候选算法无权修改它。')),
        ('decide', t('Keep or reject', '保留或淘汰'),
         t('A change stays only if nothing gets weaker. Rejected changes are published too.', '任何一项都不退步才保留。落选的改动同样公开。')),
    ]
    loop = ''.join(f'''<div class="oa-step oa-{key}" role="listitem"><small>{i}</small><h3>{title}</h3><p>{body}</p></div>'''
                   for i, (key, title, body) in enumerate(steps, 1))
    return f'''<section id="vision" aria-labelledby="vision-title">
      <span class="oa-index">{t('01 / Goal', '01 / 目标')}</span>
      <h2 id="vision-title">{t('What are we building?', '我们想做什么？')}</h2>
      <p>{t('A solver that AI keeps improving. This is recursive self-improvement (RSI): each round proposes a change, measures it and feeds the result into the next round. We hold it to three goals.',
            '一个由 AI 不断改进的优化求解器。这个过程叫递归自我改进（RSI）：每一轮提出改动、接受评测，再把结果反馈给下一轮。我们为它定了三个目标。')}</p>
      <div class="oa-goals">{cards}</div>
      <div class="oa-loop-frame">
        <h3 id="loop-title">{t('How one round of RSI should run', '一轮 RSI 应该怎么走')}</h3>
        <div class="oa-loop" role="list" aria-labelledby="loop-title">{loop}</div>
        <p class="oa-return"><span aria-hidden="true">↺</span>{t('The evaluation goes back to step 1 as feedback. It decides what the next round works on, so it has to be complete. The next section shows how much it covers today.',
            '评测结果作为反馈回到第 1 步，决定下一轮改什么，所以评测必须全面。下一节是它目前的覆盖情况。')}</p>
      </div>
    </section>'''
