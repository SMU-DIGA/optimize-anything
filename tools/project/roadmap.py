"""Read separate user and solver milestones from the corresponding public plan."""
from html import escape
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / 'docs'


def milestones(path, group, count):
    """Only plain text is allowed in this table, which is also published as HTML."""
    text = path.read_text()
    start, end = f'<!-- {group}-milestones -->', f'<!-- /{group}-milestones -->'
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError(f'Expected one {group} milestone table in {path}')
    table = text.partition(start)[2].partition(end)[0].strip().splitlines()
    if len(table) != count + 2 or table[1] != '| --- | --- | --- |':
        raise ValueError(f'Expected {count} {group} milestones and three columns in {path}')
    for line in table[2:]:
        cells = [escape(cell.strip()) for cell in line.strip('|').split('|')]
        if len(cells) != 3 or not all(cells):
            raise ValueError(f'Missing goal, acceptance test or status in {path}: {line}')
        yield cells


def render(lang, plan):
    def t(en, zh):
        return en if lang == 'en' else zh

    path = DOCS / t('plan.md', 'plan.zh-CN.md')

    def group(key, label, count, start):
        rows = ''.join(f'''<li id="milestone-{i}">
          <div><h4>{title}</h4><p>{test}</p></div>
          <div class="oa-goal"><b>{t('Today', '现状')}</b><small>{status}</small></div>
        </li>''' for i, (title, test, status) in enumerate(milestones(path, key, count), start))
        return f'''<h3 class="oa-plan-heading" id="{key}-milestones">{label}</h3>
      <ol class="oa-plan" aria-labelledby="{key}-milestones">{rows}</ol>'''

    return f'''<p>{t('We test the assistant and the update process separately. Can a first-time user get a verified plan? Can maintainers trace an algorithm from experiment to release?',
                    '两组目标分别验收。第一次使用的人能否独立拿到并核验方案？维护者能否追溯一个算法从实验到发布的每一步？')}</p>
      {group('product', t('A · Using the assistant', 'A · 日常使用'), 2, 1)}
      {group('solver', t('B · Updating the solver', 'B · 求解器更新'), 3, 3)}
      <p class="oa-foot">{t('To assess broader benefits, we evaluate every affected track in full and test unseen problems separately.',
                           '评估算法能否惠及更多人，要跑完受影响的全部赛道，还要另测未见题。')}
        <a href="#final-eval">{t('Full benchmark coverage', '查看全量终评进度')} ↑</a></p>
      <a href="{plan}">{t('Product plan, proof scope and technical tasks on GitHub', '在 GitHub 查看产品计划、证明范围和技术任务')} ↗</a>'''
