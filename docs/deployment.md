# Publish the project website on GitHub Pages

**English** · [简体中文](deployment.zh-CN.md) · [Project overview](../README.md) · [Pages workflow](../.github/workflows/pages.yml)

The static site has English and Chinese editions of the project pages and RSI report. The home page presents the vision, the method and how to try it. Evaluation, the RSI log, the solver comparison and the plan each have their own page. The browser updates the interactive production example using the exact formula for this one model. The solver and certificate checker run on the user's machine. Publishing the site requires no AI key, Rust server or custom domain. For CLI downloads, see the separate [binary release procedure](releasing.en.md).

## Before making the repository public

- Review all branches and tags, commit author information, code, configuration, issues, Actions logs, artifacts and release attachments. Historical commits can contain personal email addresses. GitHub also makes Actions history and logs visible when a repository becomes public. See [GitHub's visibility guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility).
- Review your intended license and redistribution rights for third-party inputs. The workspace declares MIT in [Cargo.toml](../Cargo.toml). Check any example or certificate for data you cannot share. A certificate can include the full model.
- Keep credentials, real customer models, saved sessions and private recordings out of the repository. The site generator copies a short list of files, but **every tracked file is accessible in a public repository**, even when absent from the site.

## Enable deployment

1. With the appropriate organization permissions, open [Settings → General](https://github.com/SMU-DIGA/optimize-anything/settings). In **Danger Zone → Change repository visibility**, select the public option and complete GitHub’s confirmation when ready. Skip this step if the repository is already public. An organization owner may restrict visibility changes.
2. Open [Settings → Pages](https://github.com/SMU-DIGA/optimize-anything/settings/pages). Under **Build and deployment → Source**, choose **GitHub Actions**. Use the workflow included in this repository. You can skip the suggested templates. Configuring the publishing source requires admin or maintainer access. See [GitHub's publishing instructions](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site).
3. Make sure the [workflow](../.github/workflows/pages.yml) and both language editions are on `main`. Relevant pushes build the site and deploy automatically once the repository is public. While it is private, pushes only build the site. If the commit was pushed before publication or before Pages was enabled, open [Actions → Publish GitHub Pages](https://github.com/SMU-DIGA/optimize-anything/actions/workflows/pages.yml), click **Run workflow**, choose `main` and run it. This manual action requests deployment even for a private repository.
4. Check the `build` and `deploy` jobs. If the `github-pages` environment requires a review, an authorized reviewer must approve it. Use the published URL on the successful deployment, then open the site in a signed-out browser. Test the language switch, model download, chart and both reports.

The [default project URLs](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) below assume this repository keeps its owner and name and uses no custom domain.

| Page | English | 简体中文 |
| --- | --- | --- |
| Home | [Default](https://smu-diga.github.io/optimize-anything/) | [中文首页](https://smu-diga.github.io/optimize-anything/zh.html) |
| Evaluation | [Scorecard and time limits](https://smu-diga.github.io/optimize-anything/evaluation.html) | [评测](https://smu-diga.github.io/optimize-anything/evaluation.zh.html) |
| RSI log | [Rounds](https://smu-diga.github.io/optimize-anything/rsi-log.html) | [RSI 日志](https://smu-diga.github.io/optimize-anything/rsi-log.zh.html) |
| Solver comparison | [HiGHS and COPT](https://smu-diga.github.io/optimize-anything/solvers.html) | [求解器对照](https://smu-diga.github.io/optimize-anything/solvers.zh.html) |
| Plan | [Milestones](https://smu-diga.github.io/optimize-anything/roadmap.html) | [计划](https://smu-diga.github.io/optimize-anything/roadmap.zh.html) |
| Experiment report | [RSI report](https://smu-diga.github.io/optimize-anything/docs/rsi.html) | [中文报告](https://smu-diga.github.io/optimize-anything/docs/rsi.zh.html) |

**Existing `gh-pages` branch.** It contains a generated snapshot. The new workflow publishes a fresh artifact from `main` without updating that branch. Selecting **Deploy from a branch → gh-pages → /(root)** will serve the snapshot. To see the current design and future updates from `main`, use **GitHub Actions**. The repository root and `docs/` are source directories and do not contain the assembled site.

## Preview and update

Use Python 3.11+ with the standard library. Run from the repository root. The output directory must be empty or new. The example uses a temporary directory and a loopback server so only your machine can access the preview.

```sh
python3 tools/rsi/html_report.py --check
python3 tools/rsi/html_report_en.py --check
python3 tests/public_docs_smoke.py PublicDocs.test_document_pairs PublicDocs.test_site PublicDocs.test_public_benchmarks PublicDocs.test_quality_time
preview=$(mktemp -d)
python3 tools/project_page.py --check --site "$preview/optimize-anything"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$preview"
```

Open [the local preview](http://127.0.0.1:8000/optimize-anything/) and press Ctrl+C to stop. To run the additional quickstart replay, first build `oa` using the [README](../README.md) and then run `python3 tests/public_docs_smoke.py`.

- **Project pages.** Section 06 on the plan page reads the two plain-text tables marked `product-milestones` and `solver-milestones` in the [English](plan.md) and [Chinese](plan.zh-CN.md) plans. The first chapter of the home page uses the [knapsack model](../examples/knapsack.json) for a browser-only example. The [site builder](../tools/project_page.py) and [shared components](../tools/project/) generate the remaining content. Edit CSS and JavaScript in [docs/project/](project/). Rebuilding overwrites the `.html` and `.zh-CN.html` files of the five pages `index`, `evaluation`, `rsi-log`, `solvers` and `roadmap`. A script on the home page sends anchors of the former single page to the right page.
- **RSI report.** Update the [English](../tools/rsi/reports/report_template.en.html) and [Chinese](../tools/rsi/reports/report_template.html) templates and the [report components](../tools/rsi/reports/). The local files `docs/rsi.en.html` and `docs/rsi.html` become `docs/rsi.html` and `docs/rsi.zh.html` on Pages, respectively.
- Rebuild the checked-in HTML with the commands below. Review the changes and preview both languages before pushing. The workflow verifies the outputs and publishes only the files listed in the site builder.

```sh
python3 tools/rsi/html_report.py
python3 tools/rsi/html_report_en.py
python3 tools/project_page.py
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing settings or disabled Actions | Ask an organization owner to check your repository role, the organization’s Pages policy and allowed actions. |
| Build reports stale HTML | Regenerate the affected reports and project pages, then include the generated files in the same change. |
| Deployment denied or waiting | Verify the source is GitHub Actions, the ref is `main` and the environment permits it. Only the deploy job needs `pages: write` and `id-token: write`. See [GitHub's workflow requirements](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages). |
| Old design or 404 | Check the last successful deployment, the publishing source and the URL, including `/optimize-anything/`. Run the workflow manually if necessary. |
| Site works but the installer cannot download | Pages and GitHub Releases are independent. Check the [release assets](https://github.com/SMU-DIGA/optimize-anything/releases) or build from source. |
