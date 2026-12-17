"""Read the five product milestones from the corresponding public plan."""
from html import escape
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / 'docs'


def milestones(path):
    """Only plain text is allowed in this table, which is also published as HTML."""
    text = path.read_text()
    start, end = '<!-- product-milestones -->', '<!-- /product-milestones -->'
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError(f'Expected one product milestone table in {path}')
    table = text.partition(start)[2].partition(end)[0].strip().splitlines()
    if len(table) != 7 or table[1] != '| --- | --- | --- |':
        raise ValueError(f'Expected five milestones and three columns in {path}')
    for line in table[2:]:
        cells = [escape(cell.strip()) for cell in line.strip('|').split('|')]
        if len(cells) != 3 or not all(cells):
            raise ValueError(f'Missing goal, acceptance test or status in {path}: {line}')
        yield cells


def render(lang, plan):
    def t(en, zh):
        return en if lang == 'en' else zh

    items = milestones(DOCS / t('plan.md', 'plan.zh-CN.md'))
    rows = ''.join(f'''<li id="milestone-{i}">
          <div><h3>{title}</h3><p>{test}</p></div>
          <div class="oa-goal"><b>{t('Today', '现状')}</b><small>{status}</small></div>
        </li>''' for i, (title, test, status) in enumerate(items, 1))
    return f'''<p>{t('Our first test is whether a new user can correct a spoken request, confirm the model and check a solution without choosing a solver. Then we will test the optional path from a private experiment to a stable release.',
                    '先让第一次使用的人能纠正口述需求、确认模型、拿到方案并独立复验，全程无需选择求解器。再测试从私人实验、自愿投稿到维护者批准发布的全过程。')}</p>
      <ol class="oa-plan" aria-label="{t('Five product milestones', '五项产品里程碑')}">{rows}</ol>
      <p class="oa-foot">{t('A gain on one private problem can motivate a contribution. To assess the broader benefit we check all affected tracks and test unseen problems separately.',
                           '私人难题上的改进可以成为社区候选。判断它能否惠及更多人，要跑完受影响的全部赛道，还要另测未见题。')}
        <a href="#final-eval">{t('Full benchmark coverage', '查看全量终评进度')} ↑</a></p>
      <a href="{plan}">{t('Product plan, proof scope and technical tasks on GitHub', '在 GitHub 查看产品计划、证明范围和技术任务')} ↗</a>'''
