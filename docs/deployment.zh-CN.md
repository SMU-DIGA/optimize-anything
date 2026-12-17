# 将项目网站部署到 GitHub Pages

[English](deployment.md) · **简体中文** · [项目介绍](../README.zh-CN.md) · [部署工作流](../.github/workflows/pages.yml)

静态网站的项目页面和 RSI 报告均有中英文两版。首页介绍愿景、方法和试用方式。评测、RSI 日志、求解器对照和计划各占一页。生产计划交互示例由浏览器根据该模型的精确公式响应工时变化。求解器和证书检查器在用户本机运行。部署网站无需 AI 密钥、Rust 服务器或自定义域名。要让用户直接下载命令行程序，另看[二进制发布流程](releasing.md)。

## 公开仓库前

- 检查所有分支和标签、提交作者信息、代码、配置、议题、Actions 日志、构建产物和发布附件。历史提交可能包含个人邮箱。仓库转为公开后，Actions 历史和日志也会公开。详见 [GitHub 的可见性说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)。
- 确认项目采用的许可和第三方输入的再分发条件。[Cargo.toml](../Cargo.toml) 中的工作区声明为 MIT。示例和证书也要检查，证书可能包含完整数学模型。
- 凭据、真实客户模型、保存的会话和私人录音应留在仓库之外。站点生成器只复制明确列出的文件，但**公开仓库中的所有跟踪文件都能被访问**，即使网站没有展示它们。

## 第一次部署

1. 使用具备相应权限的账号进入 [Settings → General](https://github.com/SMU-DIGA/optimize-anything/settings)。在 **Danger Zone → Change repository visibility** 中选择公开选项，准备好后按 GitHub 提示确认。仓库已经公开时跳过此步。组织所有者可以限制可见性修改权限。
2. 进入 [Settings → Pages](https://github.com/SMU-DIGA/optimize-anything/settings/pages)。在 **Build and deployment → Source** 选择 **GitHub Actions**。本仓库已提供工作流，可以跳过 GitHub 推荐的模板。配置发布来源需要管理员或维护者权限。参见 [GitHub 发布来源设置](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)。
3. 确认 [部署工作流](../.github/workflows/pages.yml)和双语文件已推送至 `main`。仓库私有时，推送相关改动只构建站点。公开后，推送相关改动会自动构建并部署。如果先推送再公开或开启 Pages，请进入 [Actions → Publish GitHub Pages](https://github.com/SMU-DIGA/optimize-anything/actions/workflows/pages.yml)，点击 **Run workflow**，选择 `main` 并运行。手动运行即使在私有仓库也会请求部署。
4. 查看 `build` 和 `deploy` 两项任务。如果 `github-pages` 环境配置了审核规则，需要由有权审核的成员批准。部署成功后打开任务提供的网址，用未登录浏览器检查语言切换、模型下载、图表和两份报告。

仓库保留现有组织名与项目名、不绑定自定义域名时，预计使用以下 [GitHub Pages 项目地址](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)。

| 页面 | English | 简体中文 |
| --- | --- | --- |
| 项目主页 | [默认英文首页](https://smu-diga.github.io/optimize-anything/) | [中文首页](https://smu-diga.github.io/optimize-anything/zh.html) |
| 评测 | [Evaluation](https://smu-diga.github.io/optimize-anything/evaluation.html) | [记分卡与时限](https://smu-diga.github.io/optimize-anything/evaluation.zh.html) |
| RSI 日志 | [RSI log](https://smu-diga.github.io/optimize-anything/rsi-log.html) | [逐轮实验](https://smu-diga.github.io/optimize-anything/rsi-log.zh.html) |
| 求解器对照 | [Solver comparison](https://smu-diga.github.io/optimize-anything/solvers.html) | [HiGHS 与 COPT](https://smu-diga.github.io/optimize-anything/solvers.zh.html) |
| 计划 | [Plan](https://smu-diga.github.io/optimize-anything/roadmap.html) | [里程碑](https://smu-diga.github.io/optimize-anything/roadmap.zh.html) |
| 实验报告 | [英文报告](https://smu-diga.github.io/optimize-anything/docs/rsi.html) | [中文报告](https://smu-diga.github.io/optimize-anything/docs/rsi.zh.html) |

**已有的 `gh-pages` 分支**保存了之前生成的快照。新工作流从 `main` 生成文件并直接发布，不会改写该分支。若选择 **Deploy from a branch → gh-pages → /(root)**，展示的是快照。要发布精修版并随 `main` 自动更新，请选 **GitHub Actions**。仓库根目录和 `docs/` 都是源码目录，不包含组装好的站点。

## 本机预览与更新

使用 Python 3.11 或更新版本，仅依赖标准库。在仓库根目录运行以下命令。输出目录必须为空或尚未创建。示例使用临时目录和本机环回地址，预览仅供本机访问。

```sh
python3 tools/rsi/html_report.py --check
python3 tools/rsi/html_report_en.py --check
python3 tests/public_docs_smoke.py PublicDocs.test_document_pairs PublicDocs.test_site PublicDocs.test_public_benchmarks PublicDocs.test_quality_time
preview=$(mktemp -d)
python3 tools/project_page.py --check --site "$preview/optimize-anything"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$preview"
```

打开[本机预览](http://127.0.0.1:8000/optimize-anything/)，完成后按 Ctrl+C 停止。如需额外核对首次求解和证书复验，先按[项目说明](../README.zh-CN.md)构建 `oa`，再运行 `python3 tests/public_docs_smoke.py`。

- **项目页面。** 计划页的 06 节直接读取[英文计划](plan.md)和[中文计划](plan.zh-CN.md)中 `product-milestones` 和 `solver-milestones` 标记的两张纯文本表格。01A 节的选择示例对应[背包模型](../examples/knapsack.json)，在浏览器内计算。[站点生成器](../tools/project_page.py)和[共用组件](../tools/project/)生成其余正文。在 [docs/project/](project/) 中修改 CSS 和 JavaScript。重新生成时会覆盖 `index`、`evaluation`、`rsi-log`、`solvers` 和 `roadmap` 五个页面的 `.html` 与 `.zh-CN.html` 文件。旧的单页锚点由首页的脚本转到对应页面。
- **RSI 报告。** 维护[英文模板](../tools/rsi/reports/report_template.en.html)、[中文模板](../tools/rsi/reports/report_template.html)和[报告组件](../tools/rsi/reports/)。本地英文报告 `docs/rsi.en.html` 发布为 `docs/rsi.html`，本地中文报告 `docs/rsi.html` 发布为 `docs/rsi.zh.html`。
- 用以下命令重新生成仓库中的 HTML，推送前检查差异并预览两种语言的页面。工作流会校验生成结果，再按站点生成器的文件清单打包发布。

```sh
python3 tools/rsi/html_report.py
python3 tools/rsi/html_report_en.py
python3 tools/project_page.py
```

## 常见问题

| 现象 | 检查方法 |
| --- | --- |
| 看不到设置，或无法使用 Actions | 请组织所有者检查仓库角色、组织的 Pages 策略和允许使用的 Actions。 |
| 构建报告 HTML 过期 | 重新生成对应报告和项目页，把输出文件一起提交。 |
| 部署被拒或等待审核 | 确认来源为 GitHub Actions、分支为 `main`、部署环境允许该分支。仅部署任务需要 `pages: write` 与 `id-token: write`。参见 [GitHub 工作流要求](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)。 |
| 显示旧页面或 404 | 核对最近一次成功部署、发布来源和网址中的 `/optimize-anything/` 路径。必要时手动运行工作流。 |
| 站点可访问，但安装器下载失败 | 网页部署和二进制发布相互独立。检查[发布附件](https://github.com/SMU-DIGA/optimize-anything/releases)或直接从源码构建。 |
