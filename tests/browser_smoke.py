#!/usr/bin/env python3
"""Exercise the real UI against a separately started native or static server.

    OA_TEST_URL=http://127.0.0.1:8788 \
    OA_SCREENSHOT_DIR=/tmp/oa-browser-smoke python3 tests/browser_smoke.py

Requires Python Playwright and its Chromium browser. This script starts no server,
mocks no API, and uses a fresh browser context. Static mode additionally checks the
browser-local capability publication flow; native mode leaves shared demands alone.
"""
from __future__ import annotations

import json
import csv
import os
import re
from fractions import Fraction
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright


URL = os.environ.get("OA_TEST_URL", "http://127.0.0.1:8788")
OUTPUT = Path(os.environ.get("OA_SCREENSHOT_DIR", "/tmp/oa-browser-smoke"))
TIMEOUT = 45_000


def navigate(page: Page, view: str) -> None:
    page.locator(f'[data-view="{view}"]').click()
    expect(page.locator(f"#view-{view}")).to_be_visible()


def open_verification_details(page: Page, scope: str) -> None:
    """Expand the current report through its UI after every result re-render."""
    details = page.locator(f"{scope} details.verification-details")
    expect(details).to_be_visible(timeout=TIMEOUT)
    if details.get_attribute("open") is None:
        details.locator("summary").click()
    expect(details.locator(".check-item").first).to_be_visible()


def assert_objective(page: Page, expected: Fraction | int) -> None:
    """Read the displayed exact number, excluding its appended unit label."""
    number = page.locator("#result-content .objective-number")
    expect(number).to_be_visible(timeout=TIMEOUT)
    expect(page.locator("#solve-button")).to_be_enabled(timeout=TIMEOUT)
    text = number.text_content() or ""
    match = re.match(r"\s*([+-]?\d+(?:/\d+)?)", text)
    assert match, f"Missing exact numeric objective in UI: {text!r}"
    assert Fraction(match.group(1)) == expected, (text, str(expected))
    expect(page.locator("#result-content .result-status-row .badge.warning")).to_have_count(0)
    open_verification_details(page, "#result-content .verification-summary")
    expect(page.locator("#result-content .verification-summary .check-item").first).to_be_visible()
    expect(page.locator("#result-content .verification-summary .check-item.failed")).to_have_count(0)


def solve(page: Page, expected: Fraction | int) -> None:
    page.locator("#model-confirmed").check()
    page.locator("#solve-button").click()
    assert_objective(page, expected)


def assert_no_horizontal_overflow(page: Page, label: str) -> None:
    widths = page.evaluate("""() => ({
        viewport: document.documentElement.clientWidth,
        document: document.documentElement.scrollWidth,
        body: document.body.scrollWidth
    })""")
    assert widths["body"] <= widths["viewport"] + 1, (label, widths)
    assert widths["document"] <= widths["viewport"] + 1, (label, widths)


def screenshot(page: Page, name: str) -> None:
    page.screenshot(path=str(OUTPUT / f"{name}.png"), full_page=True)


def verify_export_and_tampering(page: Page) -> None:
    # Download the artifact through the result UI, then use its file import path.
    with page.expect_download() as event:
        page.get_by_role("button", name="导出模型与证据", exact=True).click()
    artifact = OUTPUT / "certificate-bundle.json"
    event.value.save_as(str(artifact))
    bundle = json.loads(artifact.read_text(encoding="utf-8"))
    assert bundle["schema_version"] == 1
    assert bundle["model"]["sense"] == "min"
    assert bundle["certificate"]["primal"] == ["2/3"]

    navigate(page, "verify")
    page.locator("#certificate-file").set_input_files(str(artifact))
    expect(page.locator("#certificate-json")).to_have_value(re.compile(r'"schema_version"'))
    page.locator("#verify-button").click()
    expect(page.locator("#verification-output")).to_contain_text("exact_optimal", timeout=TIMEOUT)
    expect(page.locator("#verification-output .badge.error")).to_have_count(0)
    open_verification_details(page, "#verification-output")
    expect(page.locator("#verification-output .check-item.failed")).to_have_count(0)

    # A primal point beyond the model's finite upper bound must be rejected.
    bundle["certificate"]["primal"][0] = "999"
    page.locator("#certificate-json").fill(json.dumps(bundle, ensure_ascii=False))
    page.locator("#verify-button").click()
    expect(page.locator("#verification-output")).to_contain_text("unverified", timeout=TIMEOUT)
    expect(page.locator("#verification-output .badge.error")).to_have_count(1)
    open_verification_details(page, "#verification-output")
    expect(page.locator("#verification-output .check-item.failed").first).to_be_visible()
    screenshot(page, "certificate-tampering-rejected")


def test_static_evolution(page: Page) -> None:
    navigate(page, "evolution")
    expect(page.locator("#capability-list .capability-item")).to_have_count(0)
    request_text = "希望在总产量固定时，让甲乙产量尽量接近各自目标，最小化总绝对偏差。"
    page.locator("#request-text").fill(request_text)
    page.locator("#submit-request").click()

    # Do not click an evolve button: static mode should automatically run its gates.
    expect(page.locator("#capability-list .capability-item")).to_have_count(1, timeout=TIMEOUT)
    expect(page.locator("#submit-request")).to_be_enabled(timeout=TIMEOUT)
    demand = page.locator("#request-list .request-item").filter(has_text=request_text)
    expect(demand).to_have_count(1)
    expect(demand.locator(".support-number strong")).to_have_text("1")

    # Re-submission by the same browser must neither add a vote nor publish twice.
    page.locator("#request-text").fill(request_text)
    page.locator("#submit-request").click()
    expect(page.locator("#submit-request")).to_be_enabled(timeout=TIMEOUT)
    expect(page.locator("#request-text")).to_have_value("")
    expect(demand).to_have_count(1)
    expect(demand.locator(".support-number strong")).to_have_text("1")
    expect(page.locator("#capability-list .capability-item")).to_have_count(1)

    # A different algorithm request must remain a gap, not become a target template.
    unsupported_text = "新增正弦函数非线性全局求解器，支持 sin(x) 与整数变量。"
    page.locator("#request-text").fill(unsupported_text)
    page.locator("#submit-request").click()
    unsupported = page.locator("#request-list .request-item").filter(has_text=unsupported_text)
    expect(unsupported).to_have_count(1, timeout=TIMEOUT)
    expect(page.locator("#submit-request")).to_be_enabled(timeout=TIMEOUT)
    expect(unsupported.locator(".support-number strong")).to_have_text("1")
    # Also exercise the support button twice, rather than only duplicate submission.
    for _ in range(2):
        unsupported.get_by_role("button", name="我也需要").click()
        expect(unsupported.get_by_role("button", name="我也需要")).to_be_enabled(timeout=TIMEOUT)
        expect(unsupported.locator(".support-number strong")).to_have_text("1")
    page.locator("#refresh-evolution").click()
    expect(page.locator("#capability-list .capability-item")).to_have_count(1)
    expect(unsupported.locator(".request-top .badge")).not_to_contain_text("发布")
    screenshot(page, "evolution-published-and-unsupported")

    capability = page.locator("#capability-list .capability-item")
    capability.get_by_role("button", name="使用这个能力").click()
    expect(page.locator("#view-workspace")).to_be_visible()
    solve(page, 1)
    screenshot(page, "target-balance-solved")


def check_responsive_views(page: Page) -> None:
    for width in (1440, 390, 320):
        page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
        for view in ("workspace", "evolution", "verify"):
            navigate(page, view)
            assert_no_horizontal_overflow(page, f"{view}@{width}")
            screenshot(page, f"{view}-{width}")


def test_business_examples(page: Page) -> None:
    solve(page, 140)
    expect(page.locator("#model-summary")).to_contain_text("12 个变量")
    expect(page.locator("#result-content .result-meta").first).to_contain_text("两阶段单纯形")
    screenshot(page, "transport-solved")
    with page.expect_download() as event:
        page.locator("#export-model").click()
    exported = OUTPUT / "transport.model.json"
    event.value.save_as(str(exported))
    assert len(json.loads(exported.read_text())["variables"]) == 12

    page.locator("#example-select").select_option("production")
    solve(page, Fraction(15095, 11))
    screenshot(page, "production-solved")
    page.locator("#example-select").select_option("projects")
    solve(page, 70)
    expect(page.locator("#result-content")).to_contain_text("整数全局最优")
    expect(page.locator("#result-content .result-meta").first).to_contain_text("分支定界")
    with page.expect_download() as event:
        page.get_by_role("button", name="导出变量解 CSV", exact=True).click()
    csv_path = OUTPUT / "projects.solution.csv"
    event.value.save_as(str(csv_path))
    rows = list(csv.DictReader(csv_path.read_text(encoding="utf-8-sig").splitlines()))
    assert len(rows) == 12
    assert all(row["精确值"] in ("0", "1") for row in rows)
    assert all(row["核验声明"] == "exact_integer_optimal" for row in rows)
    with page.expect_download() as event:
        page.get_by_role("button", name="导出模型与证据", exact=True).click()
    proof_path = OUTPUT / "projects.certificate.json"
    event.value.save_as(str(proof_path))
    proof = json.loads(proof_path.read_text())
    assert proof["schema_version"] == 2 and len(proof["mip_certificate"]["nodes"]) > 1
    navigate(page, "verify")
    page.locator("#certificate-file").set_input_files(str(proof_path))
    page.locator("#verify-button").click()
    expect(page.locator("#verification-output")).to_contain_text("exact_integer_optimal", timeout=TIMEOUT)
    proof["mip_certificate"]["incumbent"][0] = "1/2"
    page.locator("#certificate-json").fill(json.dumps(proof, ensure_ascii=False))
    page.locator("#verify-button").click()
    expect(page.locator("#verification-output")).to_contain_text("unverified", timeout=TIMEOUT)
    navigate(page, "workspace")
    page.locator("#example-select").select_option("facility")
    solve(page, 160)
    expect(page.locator("#model-summary")).to_contain_text("28 个变量")
    expect(page.locator("#result-content")).to_contain_text("整数全局最优")
    screenshot(page, "facility-solved")
    check_responsive_views(page)
    page.set_viewport_size({"width": 1440, "height": 1000})
    navigate(page, "workspace")
    page.locator("#model-file").set_input_files(str(exported))
    expect(page.locator("#model-name")).to_have_value("三仓四店 · 最低配送成本")
    expect(page.locator("#model-confirmed")).not_to_be_checked()
    solve(page, 140)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        page = context.new_page()
        page.set_default_timeout(TIMEOUT)
        page.on("pageerror", lambda error: errors.append(str(error)))
        succeeded = False
        try:
            response = page.goto(URL, wait_until="domcontentloaded")
            assert response is not None and response.ok, f"Page unavailable: {URL}"
            expect(page.locator("#engine-badge")).to_contain_text("Rust /", timeout=TIMEOUT)
            expect(page.locator("#global-error")).to_be_hidden()
            runtime = page.locator("#engine-badge").text_content() or ""
            static_mode = "WebAssembly" in runtime

            test_business_examples(page)
            page.locator("#example-select").select_option("small-production")
            solve(page, 9)
            assert_no_horizontal_overflow(page, "default@1440")
            screenshot(page, "default-solved-desktop")

            # Change a real form field: capacity 4 -> 3 changes the exact optimum 9 -> 8.
            constraints = page.locator("#constraints-details")
            if constraints.get_attribute("open") is None:
                constraints.locator(":scope > summary").click()
            first_constraint = page.locator("#constraint-rows .constraint-editor").first
            if first_constraint.get_attribute("open") is None:
                first_constraint.locator(":scope > summary").click()
            rhs = page.get_by_label("每日处理量右侧值", exact=True)
            rhs.fill("3")
            rhs.press("Tab")
            expect(page.locator("#model-confirmed")).not_to_be_checked()
            solve(page, 8)

            # Import a different minimization model with a fractional optimum.
            fractional = {
                "name": "分数下界的最小化测试", "sense": "min",
                "variables": [{"name": "x", "lower": "2/3", "upper": "5"}],
                "objective": ["1/2"], "constraints": [],
            }
            page.locator(".advanced-editor summary").click()
            page.locator("#model-json").fill(json.dumps(fractional, ensure_ascii=False))
            page.locator("#apply-json").click()
            expect(page.locator("#model-sense")).to_have_value("min")
            expect(page.locator("#json-feedback")).to_have_text("")
            solve(page, Fraction(1, 3))
            verify_export_and_tampering(page)

            if static_mode:
                test_static_evolution(page)
            else:
                print("Native mode: shared demand publication is intentionally outside this test.")
                navigate(page, "workspace")
            check_responsive_views(page)
            assert not errors, f"Uncaught JavaScript errors: {errors}"
            succeeded = True
            print(json.dumps({"ok": True, "url": URL, "runtime": runtime,
                              "static_evolution_tested": static_mode,
                              "viewports": [1440, 390, 320], "javascript_errors": errors,
                              "artifacts": str(OUTPUT)}, ensure_ascii=False, indent=2))
        finally:
            if not succeeded:
                try:
                    screenshot(page, "failure")
                except Exception:
                    pass
                print(json.dumps({"ok": False, "url": URL, "javascript_errors": errors,
                                  "artifacts": str(OUTPUT)}, ensure_ascii=False))
            context.tracing.stop(path=str(OUTPUT / "trace.zip"))
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
