#!/usr/bin/env python3
"""Browser contract tests for iterative modeling with mocked model responses.

This tests conversation/context transport, review, retry, restore, and voice target
routing. It does not evaluate a real LLM or microphone/ASR service. The static
fallback case uses the actual WASM runtime after a mocked unavailable health API.

  OA_TEST_URL=http://127.0.0.1:8787 \
  OA_SCREENSHOT_DIR=/tmp/oa-refinement-smoke python3 tests/refinement_smoke.py
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Callable

from playwright.sync_api import Page, expect, sync_playwright
from voice_smoke import SPEECH_STUB, event, results, stop_and_end


URL = os.environ.get("OA_TEST_URL", "http://127.0.0.1:8787")
OUTPUT = Path(os.environ.get("OA_SCREENSHOT_DIR", "/tmp/oa-refinement-smoke"))
TIMEOUT = 20_000
DEFINITION = "甲乙两种产品，利润分别为5和3，产量均在0到10之间；工时2甲+乙不超过12，总产量不超过8，最大化利润。"
BASE = {
    "name": "甲乙计划", "sense": "max",
    "variables": [
        {"name": "甲", "kind": "continuous", "lower": "0", "upper": "10", "unit": "吨"},
        {"name": "乙", "kind": "continuous", "lower": "0", "upper": "10", "unit": "吨"},
    ],
    "objective": ["5", "3"],
    "constraints": [
        {"name": "工时", "coefficients": ["2", "1"], "relation": "le", "rhs": "12"},
        {"name": "总量", "coefficients": ["1", "1"], "relation": "le", "rhs": "8"},
    ],
    "objective_unit": "元", "assumptions": ["产量连续；约束均为硬约束。"],
}


def response(model: dict | None, message: str, questions: list[str] | None = None) -> dict:
    return {"mode": "llm", "model": copy.deepcopy(model), "message": message, "questions": questions or []}


class ModelMock:
    def __init__(self) -> None:
        self.pending: list[tuple[int, dict]] = []
        self.requests: list[dict] = []
        self.unexpected: list[str] = []

    def add(self, payload: dict, status: int = 200) -> None:
        self.pending.append((status, payload))

    def route(self, route) -> None:
        self.requests.append(route.request.post_data_json)
        if self.pending:
            status, payload = self.pending.pop(0)
        else:
            self.unexpected.append(route.request.url)
            status, payload = 500, {"error": "Unexpected model request in mocked refinement test"}
        route.fulfill(status=status, content_type="application/json", body=json.dumps(payload, ensure_ascii=False))


def snapshot(page: Page) -> dict:
    return json.loads(page.locator("#model-json").input_value())


def history_text(request: dict) -> list[str]:
    history = request["context"]["history"]
    assert all(turn["role"] in ("user", "assistant") and isinstance(turn["content"], str) for turn in history)
    return [turn["content"] for turn in history]


def submit(page: Page, mock: ModelMock, text: str, *, definition: bool = False) -> dict:
    before = len(mock.requests)
    editor = "#problem-text" if definition else "#refinement-text"
    button = "#build-model" if definition else "#refine-model"
    page.locator(editor).fill(text)
    with page.expect_response(lambda r: r.url.endswith("/api/model") and r.request.method == "POST"):
        page.locator(button).click()
    # Successful refinement clears its editor, so its submit button may correctly
    # become disabled. The main editor becoming enabled marks completion of busy UI.
    expect(page.locator("#problem-text")).to_be_enabled(timeout=TIMEOUT)
    assert len(mock.requests) == before + 1
    request = mock.requests[-1]
    assert request["text"] == text
    return request


def establish_base(page: Page, mock: ModelMock) -> None:
    mock.add(response(BASE, "已建立甲乙利润模型。"))
    request = submit(page, mock, DEFINITION, definition=True)
    assert request.get("context") is None, "A new definition must not inherit an unrelated example."
    expect(page.locator("#model-name")).to_have_value(BASE["name"])
    assert snapshot(page) == BASE
    expect(page.locator("#model-confirmed")).not_to_be_checked()
    expect(page.locator("#model-conversation")).to_contain_text(DEFINITION)


def test_direct_refinement_carries_complete_example(page: Page, mock: ModelMock) -> None:
    original = snapshot(page)
    original_definition = page.locator("#problem-text").input_value()
    edited = copy.deepcopy(original)
    edited["constraints"][0]["rhs"] = "18"
    instruction = "只把第一条约束的右侧改为18，其他目标、边界和限制保持不变。"
    mock.add(response(edited, "已调整第一条约束。"))
    request = submit(page, mock, instruction)
    assert request["context"]["current_model"] == original
    assert any(original_definition in text for text in history_text(request))
    assert all(instruction not in text for text in history_text(request))
    actual = snapshot(page)
    assert actual == edited
    assert actual["constraints"][1:] == original["constraints"][1:]
    assert actual["objective"] == original["objective"]
    expect(page.locator("#model-confirmed")).not_to_be_checked()


def test_diff_and_revision_restore_include_definition_and_history(page: Page, mock: ModelMock) -> None:
    establish_base(page, mock)
    restore_ids = page.locator("#model-revisions [data-restore-revision]").evaluate_all("buttons => buttons.map(b => b.dataset.restoreRevision)")
    assert restore_ids, "The first generated model should have a restorable revision."
    base_revision = max(restore_ids, key=int)
    refined = copy.deepcopy(BASE)
    refined["constraints"][0]["rhs"] = "14"
    instruction = "把工时上限从12改成14，其余不变。"
    mock.add(response(refined, "工时上限已更新为14。"))
    request = submit(page, mock, instruction)
    assert request["context"]["current_model"] == BASE
    assert DEFINITION in history_text(request)
    assert all(instruction not in text for text in history_text(request))
    assert snapshot(page)["constraints"][1] == BASE["constraints"][1]
    expect(page.locator("#model-diff")).to_contain_text("工时")
    expect(page.locator("#model-diff")).to_contain_text("12")
    expect(page.locator("#model-diff")).to_contain_text("14")
    page.screenshot(path=str(OUTPUT / "refinement-diff.png"), full_page=True)

    revision_details = page.locator("#revision-details")
    if revision_details.get_attribute("open") is None:
        revision_details.locator("summary").click()
    page.locator(f'#model-revisions [data-restore-revision="{base_revision}"]').click()
    assert snapshot(page) == BASE
    expect(page.locator("#problem-text")).to_have_value(DEFINITION)
    expect(page.locator("#model-confirmed")).not_to_be_checked()
    expect(page.locator("#model-conversation")).to_contain_text(DEFINITION)
    expect(page.locator("#model-conversation")).not_to_contain_text(instruction)

    followup = "确认保持恢复后的模型。"
    mock.add(response(BASE, "保持恢复后的模型。"))
    after_restore = submit(page, mock, followup)
    assert after_restore["context"]["current_model"] == BASE
    assert all(instruction not in text for text in history_text(after_restore))


def test_clarification_blocks_old_solve_and_carries_both_rounds(page: Page, mock: ModelMock) -> None:
    establish_base(page, mock)
    page.locator("#model-confirmed").check()
    instruction = "增加设备可用工时。"
    question = "新的每日工时上限具体是多少？"
    mock.add(response(None, "还缺少工时数值。", [question]))
    submit(page, mock, instruction)
    assert snapshot(page) == BASE
    expect(page.locator("#model-conversation")).to_contain_text(question)
    expect(page.locator("#solve-button")).to_be_disabled()
    page.locator("#model-confirmed").check()
    expect(page.locator("#solve-button")).to_be_disabled()

    refined = copy.deepcopy(BASE)
    refined["constraints"][0]["rhs"] = "14"
    answer = "每日工时上限为14。"
    mock.add(response(refined, "已按14小时更新模型。"))
    request = submit(page, mock, answer)
    context = history_text(request)
    assert DEFINITION in context and instruction in context
    assert any(question in text for text in context)
    assert all(answer not in text for text in context)
    assert request["context"]["current_model"] == BASE
    assert snapshot(page) == refined
    expect(page.locator("#model-confirmed")).not_to_be_checked()
    expect(page.locator("#solve-button")).to_be_enabled()
    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        widths = page.evaluate("({body: document.body.scrollWidth, page: document.documentElement.scrollWidth, viewport: document.documentElement.clientWidth})")
        assert widths["body"] <= widths["viewport"] + 1, widths
        assert widths["page"] <= widths["viewport"] + 1, widths
        page.screenshot(path=str(OUTPUT / f"clarification-mobile-{width}.png"), full_page=True)


def test_first_definition_clarification_does_not_leak_old_example(page: Page, mock: ModelMock) -> None:
    old_example = snapshot(page)
    initial = "安排甲乙两种产品的产量，让利润最大。"
    question = "请提供利润、产量上下界和资源限制。"
    mock.add(response(None, "当前信息不足以建立模型。", [question]))
    first = submit(page, mock, initial, definition=True)
    assert first.get("context") is None
    assert snapshot(page) == old_example, "Clarification should preserve the visible model without making it usable for a new task."
    expect(page.locator("#solve-button")).to_be_disabled()
    expect(page.locator("#model-conversation")).to_contain_text(question)

    mock.add(response(BASE, "已根据补充数据建立甲乙计划。"))
    second = submit(page, mock, DEFINITION)
    assert second["context"]["current_model"] is None
    context = history_text(second)
    assert initial in context
    assert any(question in text for text in context)
    assert all(DEFINITION not in text for text in context)
    assert snapshot(page) == BASE
    expect(page.locator("#model-confirmed")).not_to_be_checked()


def test_failed_retry_retains_input_model_and_single_turn(page: Page, mock: ModelMock) -> None:
    establish_base(page, mock)
    instruction = "把乙产品利润从3改为4，保留所有限制。"
    conversation = page.locator("#model-conversation").text_content()
    revisions = page.locator("#model-revisions [data-restore-revision]").count()
    mock.add({"error": "模拟临时服务失败，请重试。"}, status=503)
    failed = submit(page, mock, instruction)
    expect(page.locator("#refinement-text")).to_have_value(instruction)
    assert snapshot(page) == BASE
    assert page.locator("#model-conversation").text_content() == conversation
    assert page.locator("#model-revisions [data-restore-revision]").count() == revisions

    refined = copy.deepcopy(BASE)
    refined["objective"][1] = "4"
    mock.add(response(refined, "乙产品利润已更新。"))
    retried = submit(page, mock, instruction)
    assert retried == failed, "Retry must send the same new text and prior context, without duplicate turns."
    assert snapshot(page) == refined
    assert (page.locator("#model-conversation").text_content() or "").count(instruction) == 1


def test_unsent_refinement_cannot_be_discarded_by_full_rebuild(page: Page, mock: ModelMock) -> None:
    establish_base(page, mock)
    pending = "还没提交的要求：甲产品至少生产2吨。"
    page.locator("#refinement-text").fill(pending)
    expect(page.locator("#build-model")).to_be_disabled()
    expect(page.locator("#solve-button")).to_be_disabled()
    page.locator("#model-confirmed").check()
    expect(page.locator("#build-model")).to_be_disabled()
    expect(page.locator("#refinement-text")).to_have_value(pending)
    page.locator('[data-view="verify"]').click()
    page.locator('[data-view="workspace"]').click()
    expect(page.locator("#refinement-text")).to_have_value(pending)
    assert snapshot(page) == BASE
    assert len(mock.requests) == 1, "Typing an unsent refinement must not submit or replace the model."
    page.locator("#refinement-text").fill("")
    expect(page.locator("#build-model")).to_be_enabled()


def test_applying_json_preserves_discussion_and_revision_history(page: Page, mock: ModelMock) -> None:
    establish_base(page, mock)
    earlier = "把乙产品利润改成4，其余不变。"
    refined = copy.deepcopy(BASE)
    refined["objective"][1] = "4"
    mock.add(response(refined, "已保留限制并修改乙产品利润。"))
    submit(page, mock, earlier)
    revision_ids = set(page.locator("#model-revisions [data-restore-revision]").evaluate_all("buttons => buttons.map(b => b.dataset.restoreRevision)"))
    manual = copy.deepcopy(refined)
    manual["constraints"][1]["rhs"] = "6"
    text = json.dumps(manual, ensure_ascii=False, indent=2)
    page.locator(".advanced-editor summary").click()
    page.locator("#model-json").fill(text)
    expect(page.locator("#solve-button")).to_be_disabled()

    # Re-rendering the model form must not overwrite the separate unsaved JSON draft.
    page.locator("#variables-details summary").click()
    page.locator("#add-variable").click()
    expect(page.locator("#model-json")).to_have_value(text)
    page.locator("#apply-json").click()
    expect(page.locator("#json-feedback")).to_have_text("")
    assert snapshot(page) == manual
    expect(page.locator("#model-conversation")).to_contain_text(DEFINITION)
    expect(page.locator("#model-conversation")).to_contain_text(earlier)
    after_ids = set(page.locator("#model-revisions [data-restore-revision]").evaluate_all("buttons => buttons.map(b => b.dataset.restoreRevision)"))
    assert revision_ids.issubset(after_ids), "Applying a JSON edit must retain prior restorable versions."
    assert after_ids - revision_ids, "The applied edit should create a restorable version."
    expect(page.locator("#model-confirmed")).not_to_be_checked()

    mock.add(response(manual, "保留手工 JSON 的总量上限。"))
    request = submit(page, mock, "请保留我手工修改的总量上限6。")
    assert request["context"]["current_model"] == manual
    context = history_text(request)
    assert DEFINITION in context and earlier in context


def test_context_reads_manual_edits_and_discards_unrelated_changed_base(page: Page, mock: ModelMock) -> None:
    establish_base(page, mock)
    page.locator("#variables-details summary").click()
    coefficient = page.locator('#variable-rows input[aria-label="甲目标系数"]')
    coefficient.fill("7")
    coefficient.press("Tab")
    manually_edited = copy.deepcopy(BASE)
    manually_edited["objective"][0] = "7"
    assert snapshot(page) == manually_edited
    mock.add(response(manually_edited, "保留手动修改后的系数。"))
    request = submit(page, mock, "保留我手动修改的利润系数，检查模型。")
    assert request["context"]["current_model"] == manually_edited

    new_definition = "新的问题：x在0到2之间，最大化x，不采用甲乙产品计划。"
    new_model = {
        "name": "新问题", "sense": "max", "variables": [{"name": "x", "kind": "continuous", "lower": "0", "upper": "2", "unit": ""}],
        "objective": ["1"], "constraints": [], "objective_unit": "", "assumptions": [],
    }
    page.locator("#problem-text").fill(new_definition)
    mock.add(response(new_model, "按新的问题定义建立模型。"))
    request = submit(page, mock, "请按上方的新定义建模。")
    assert request["context"]["current_model"] is None
    context = history_text(request)
    assert new_definition in context
    assert all(DEFINITION not in text for text in context)
    assert snapshot(page) == new_model


def test_voice_appends_to_refinement_without_changing_definition(page: Page, mock: ModelMock) -> None:
    original = snapshot(page)
    definition = page.locator("#problem-text").input_value()
    page.locator("#refinement-text").fill("请保留其他条件。")
    page.locator("#refinement-voice").click()
    expect(page.locator("#voice-destination")).to_have_value("refinement")
    page.wait_for_function("window.__voiceStub.instances.length === 1")
    assert page.evaluate("window.__voiceStub.instances[0].calls.start") == 1
    results(page, 0, ("将第一条限制的右侧改成18。", True))
    stop_and_end(page, 0)
    page.locator("#voice-append").click()
    expect(page.locator("#problem-text")).to_have_value(definition)
    instruction = page.locator("#refinement-text").input_value()
    assert instruction.startswith("请保留其他条件。")
    assert instruction.count("将第一条限制的右侧改成18。") == 1
    assert mock.requests == [], "Applying speech to a refinement must not automatically call the model."
    updated = copy.deepcopy(original)
    updated["constraints"][0]["rhs"] = "18"
    mock.add(response(updated, "已调整限制。"))
    request = submit(page, mock, instruction)
    assert request["context"]["current_model"] == original
    assert snapshot(page) == updated


def test_static_refinement_reports_unsupported_without_replacing_model(page: Page, mock: ModelMock) -> None:
    original = snapshot(page)
    instruction = "把第一条资源限制改成18，并保留其余条件。"
    page.locator("#refinement-text").fill(instruction)
    page.locator("#refine-model").click()
    expect(page.locator("#problem-text")).to_be_enabled(timeout=TIMEOUT)
    expect(page.locator("#model-feedback")).to_contain_text(re.compile("不支持|模板|LLM|静态"), timeout=TIMEOUT)
    assert snapshot(page) == original
    assert mock.requests == [], "Static fallback must not pretend to call a configured remote model."
    expect(page.locator("#solve-button")).to_be_disabled()


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    cases: list[tuple[Callable[[Page, ModelMock], None], bool]] = [
        (test_direct_refinement_carries_complete_example, False),
        (test_diff_and_revision_restore_include_definition_and_history, False),
        (test_clarification_blocks_old_solve_and_carries_both_rounds, False),
        (test_first_definition_clarification_does_not_leak_old_example, False),
        (test_failed_retry_retains_input_model_and_single_turn, False),
        (test_unsent_refinement_cannot_be_discarded_by_full_rebuild, False),
        (test_applying_json_preserves_discussion_and_revision_history, False),
        (test_context_reads_manual_edits_and_discards_unrelated_changed_base, False),
        (test_voice_appends_to_refinement_without_changing_definition, False),
        (test_static_refinement_reports_unsupported_without_replacing_model, True),
    ]
    completed = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for test, static in cases:
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                context.add_init_script(SPEECH_STUB)
                mock = ModelMock()
                context.route("**/api/model", mock.route)
                if static:
                    context.route("**/api/health", lambda route: route.fulfill(status=404, content_type="text/plain", body="No native API in this test"))
                context.tracing.start(screenshots=True, snapshots=True, sources=True)
                page = context.new_page()
                page.set_default_timeout(TIMEOUT)
                errors: list[str] = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                passed = False
                try:
                    loaded = page.goto(URL, wait_until="domcontentloaded")
                    assert loaded and loaded.ok
                    expect(page.locator("#engine-badge")).to_contain_text("WebAssembly" if static else "Rust /", timeout=TIMEOUT)
                    expect(page.locator("#refinement-text")).to_be_visible()
                    test(page, mock)
                    assert not mock.pending, "Not all expected model requests occurred."
                    assert not mock.unexpected, mock.unexpected
                    assert not errors, errors
                    passed = True
                    completed.append(test.__name__)
                    print(f"PASS {test.__name__}", flush=True)
                finally:
                    if not passed:
                        try:
                            page.screenshot(path=str(OUTPUT / f"{test.__name__}-failure.png"), full_page=True)
                        except Exception:
                            pass
                        context.tracing.stop(path=str(OUTPUT / f"{test.__name__}-trace.zip"))
                        (OUTPUT / f"{test.__name__}-requests.json").write_text(json.dumps(mock.requests, ensure_ascii=False, indent=2), encoding="utf-8")
                        print(json.dumps({"failed": test.__name__, "javascript_errors": errors, "unexpected_requests": mock.unexpected}, ensure_ascii=False), flush=True)
                    else:
                        context.tracing.stop()
                    context.close()
        finally:
            browser.close()
    print(json.dumps({"ok": True, "mocked_model": True, "real_llm_tested": False,
                      "real_audio_tested": False, "tests": completed, "artifacts": str(OUTPUT)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
