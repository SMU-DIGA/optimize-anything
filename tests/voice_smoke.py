#!/usr/bin/env python3
"""UI/state-machine tests with simulated browser SpeechRecognition events.

These tests DO NOT record audio, use a microphone, evaluate speech accuracy, or
verify a real browser speech service. They exercise the application's handling of
the browser event contract through an injected fake recognizer.

Start the app separately, then run:
  OA_TEST_URL=http://127.0.0.1:8787 \
  OA_SCREENSHOT_DIR=/tmp/oa-voice-smoke python3 tests/voice_smoke.py
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable

from playwright.sync_api import Page, expect, sync_playwright


URL = os.environ.get("OA_TEST_URL", "http://127.0.0.1:8787")
OUTPUT = Path(os.environ.get("OA_SCREENSHOT_DIR", "/tmp/oa-voice-smoke"))
TIMEOUT = 15_000

SPEECH_STUB = r"""
(() => {
  const state = { instances: [], autoStart: true, startError: null };
  class FakeSpeechRecognition extends EventTarget {
    constructor() {
      super(); this.calls = { start: 0, stop: 0, abort: 0 };
      this.lang = ''; this.continuous = false; this.interimResults = false;
      state.instances.push(this);
    }
    start() {
      this.calls.start++;
      if (state.startError) {
        const error = new Error(state.startError.message || state.startError.name);
        error.name = state.startError.name; throw error;
      }
      if (state.autoStart) queueMicrotask(() => this.emit('start'));
    }
    stop() { this.calls.stop++; }
    abort() { this.calls.abort++; }
    emit(type, fields = {}) {
      const event = new Event(type);
      for (const [name, value] of Object.entries(fields)) {
        Object.defineProperty(event, name, { value });
      }
      this.dispatchEvent(event);
      if (typeof this['on' + type] === 'function') this['on' + type](event);
    }
  }
  state.emit = (index, type, fields = {}) => state.instances[index].emit(type, fields);
  state.results = (index, segments, resultIndex = 0) => {
    const results = segments.map(segment => {
      const result = [{ transcript: segment.text, confidence: 0.9 }];
      result.isFinal = Boolean(segment.final);
      result.item = i => result[i];
      return result;
    });
    results.item = i => results[i];
    state.emit(index, 'result', { results, resultIndex });
  };
  state.calls = () => state.instances.map(instance => ({ ...instance.calls }));
  Object.defineProperty(window, '__voiceStub', { value: state });
  Object.defineProperty(window, 'SpeechRecognition', { configurable: true, value: FakeSpeechRecognition });
  Object.defineProperty(window, 'webkitSpeechRecognition', { configurable: true, value: FakeSpeechRecognition });
})();
"""

UNSUPPORTED_STUB = r"""
Object.defineProperty(window, 'SpeechRecognition', { configurable: true, value: undefined });
Object.defineProperty(window, 'webkitSpeechRecognition', { configurable: true, value: undefined });
"""


def calls(page: Page) -> list[dict[str, int]]:
    return page.evaluate("window.__voiceStub.calls()")


def start(page: Page, language: str = "zh-CN") -> int:
    before = len(calls(page))
    page.locator("#voice-language").select_option(language)
    page.locator("#voice-toggle").click()
    page.wait_for_function("n => window.__voiceStub.instances.length === n + 1", arg=before)
    index = len(calls(page)) - 1
    assert calls(page)[index]["start"] == 1
    assert page.evaluate("i => window.__voiceStub.instances[i].lang", index) == language
    expect(page.locator("#voice-panel")).to_be_visible()
    expect(page.locator("#voice-language")).to_be_disabled()
    expect(page.locator("#voice-transcript")).not_to_be_editable()
    expect(page.locator("#voice-replace")).to_be_disabled()
    expect(page.locator("#voice-append")).to_be_disabled()
    return index


def results(page: Page, index: int, *segments: tuple[str, bool], result_index: int = 0) -> None:
    page.evaluate("arg => window.__voiceStub.results(arg.index, arg.segments, arg.resultIndex)", {
        "index": index, "segments": [{"text": text, "final": final} for text, final in segments],
        "resultIndex": result_index,
    })


def event(page: Page, index: int, kind: str, **fields: str) -> None:
    page.evaluate("arg => window.__voiceStub.emit(arg.index, arg.kind, arg.fields)", {
        "index": index, "kind": kind, "fields": fields,
    })


def assert_draft(page: Page, text: str) -> None:
    # Implementations may join adjacent final segments with a space or a newline.
    page.wait_for_function("expected => document.getElementById('voice-transcript').value.replace(/\\s/g, '') === expected.replace(/\\s/g, '')", arg=text)


def stop_and_end(page: Page, index: int) -> None:
    page.locator("#voice-toggle").click()
    assert calls(page)[index]["stop"] == 1
    expect(page.locator("#voice-toggle")).to_be_disabled()
    event(page, index, "end")
    expect(page.locator("#voice-transcript")).to_be_editable()


def test_draft_only_and_result_revisions(page: Page) -> None:
    original = page.locator("#problem-text").input_value()
    assert all(item["start"] == 0 for item in calls(page)), "Recognizer must not start or request audio on page load."
    index = start(page, "en-US")
    results(page, index, ("Plan", False))
    assert_draft(page, "Plan")
    results(page, index, ("Plan production.", True))
    results(page, index, ("Plan production.", True))
    assert_draft(page, "Plan production.")
    results(page, index, ("Plan production.", True), ("Limit", False), result_index=1)
    assert_draft(page, "Plan production. Limit")
    results(page, index, ("Plan production.", True), ("Limit is five hours.", True), result_index=1)
    assert_draft(page, "Plan production. Limit is five hours.")
    expect(page.locator("#problem-text")).to_have_value(original)
    stop_and_end(page, index)
    page.locator("#voice-transcript").fill("Use the reviewed wording.")
    page.locator("#voice-replace").click()
    expect(page.locator("#problem-text")).to_have_value("Use the reviewed wording.")
    expect(page.locator("#voice-panel")).to_be_hidden()
    expect(page.locator("#model-confirmed")).not_to_be_checked()


def test_stop_accepts_final_result_then_append(page: Page) -> None:
    page.locator("#problem-text").fill("已有业务条件。")
    index = start(page)
    results(page, index, ("设备最多", False))
    # Keyboard input remains independent of the live transcription.
    page.locator("#problem-text").fill("识别期间更新的业务条件。")
    page.locator("#voice-toggle").click()
    assert calls(page)[index]["stop"] == 1
    assert calls(page)[index]["abort"] == 0, "A normal stop should allow the final result."
    expect(page.locator("#voice-toggle")).to_be_disabled()
    results(page, index, ("设备最多运行五小时。", True))
    event(page, index, "end")
    assert_draft(page, "设备最多运行五小时。")
    expect(page.locator("#voice-transcript")).to_be_editable()
    expect(page.locator("#problem-text")).to_have_value("识别期间更新的业务条件。")
    page.locator("#voice-append").click()
    applied = page.locator("#problem-text").input_value()
    assert applied.startswith("识别期间更新的业务条件。")
    assert applied.count("设备最多运行五小时。") == 1
    expect(page.locator("#model-confirmed")).not_to_be_checked()


def test_empty_session_has_no_applicable_text(page: Page) -> None:
    original = page.locator("#problem-text").input_value()
    index = start(page)
    stop_and_end(page, index)
    expect(page.locator("#voice-transcript")).to_have_value("")
    expect(page.locator("#voice-replace")).to_be_disabled()
    expect(page.locator("#voice-append")).to_be_disabled()
    expect(page.locator("#problem-text")).to_have_value(original)
    assert (page.locator("#voice-status").text_content() or "").strip()


def test_cancel_ignores_late_results_and_old_session_end(page: Page) -> None:
    original = page.locator("#problem-text").input_value()
    old = start(page)
    results(page, old, ("Discard this dictation.", True))
    page.locator("#voice-cancel").click()
    assert calls(page)[old]["abort"] == 1
    expect(page.locator("#voice-panel")).to_be_hidden()
    results(page, old, ("A stale result must not come back.", True))
    event(page, old, "end")
    expect(page.locator("#voice-panel")).to_be_hidden()
    expect(page.locator("#problem-text")).to_have_value(original)

    current = start(page)
    results(page, current, ("The current session.", True))
    results(page, old, ("Old result during a new session.", True))
    event(page, old, "end")
    assert_draft(page, "The current session.")
    page.locator("#voice-toggle").click()
    assert calls(page)[current]["stop"] == 1
    event(page, current, "end")
    page.locator("#voice-replace").click()
    expect(page.locator("#problem-text")).to_have_value("The current session.")


def test_reviewed_draft_is_not_overwritten_by_late_events(page: Page) -> None:
    index = start(page)
    results(page, index, ("Unreviewed transcript.", True))
    stop_and_end(page, index)
    page.locator("#voice-transcript").fill("User-corrected numbers: 12 and 34.")
    results(page, index, ("Late original numbers: 1 and 3.", True))
    event(page, index, "end")
    expect(page.locator("#voice-transcript")).to_have_value("User-corrected numbers: 12 and 34.")
    page.locator("#problem-text").fill("A keyboard edit made while reviewing.")
    expect(page.locator("#problem-text")).to_have_value("A keyboard edit made while reviewing.")
    page.locator("#voice-append").click()
    text = page.locator("#problem-text").input_value()
    assert text.startswith("A keyboard edit made while reviewing.")
    assert text.count("User-corrected numbers: 12 and 34.") == 1


def test_recognition_errors_recover_without_model_changes(page: Page) -> None:
    original = page.locator("#problem-text").input_value()
    messages = {
        "not-allowed": r"权限|允许|拒绝|permission",
        "service-not-allowed": r"服务|允许|service",
        "network": r"网络|连接|network",
        "audio-capture": r"麦克风|设备|microphone|audio",
        "no-speech": r"没有|未识别|声音|语音|speech",
    }
    for error, expected_message in messages.items():
        index = start(page)
        event(page, index, "error", error=error)
        event(page, index, "end")
        expect(page.locator("#voice-toggle")).to_be_enabled()
        expect(page.locator("#voice-replace")).to_be_disabled()
        expect(page.locator("#voice-append")).to_be_disabled()
        expect(page.locator("#problem-text")).to_have_value(original)
        expect(page.locator("#voice-status")).to_contain_text(re.compile(expected_message, re.IGNORECASE))
        page.locator("#voice-cancel").click()


def test_error_retains_draft_and_synchronous_start_failure_recovers(page: Page) -> None:
    original = page.locator("#problem-text").input_value()
    index = start(page)
    results(page, index, ("Partial useful transcription.", True))
    event(page, index, "error", error="network")
    event(page, index, "end")
    assert_draft(page, "Partial useful transcription.")
    expect(page.locator("#voice-transcript")).to_be_editable()
    expect(page.locator("#voice-append")).to_be_enabled()
    expect(page.locator("#problem-text")).to_have_value(original)
    page.locator("#voice-cancel").click()

    page.evaluate("window.__voiceStub.startError = { name: 'NotAllowedError', message: 'Simulated start denial' }")
    page.locator("#voice-toggle").click()
    assert calls(page)[-1]["start"] == 1
    expect(page.locator("#voice-toggle")).to_be_enabled()
    expect(page.locator("#voice-replace")).to_be_disabled()
    expect(page.locator("#problem-text")).to_have_value(original)
    assert (page.locator("#voice-status").text_content() or "").strip()


def test_restart_without_new_text_restores_the_reviewed_draft(page: Page) -> None:
    original_problem = page.locator("#problem-text").input_value()
    first = start(page)
    results(page, first, ("原始听写内容。", True))
    stop_and_end(page, first)
    reviewed = "用户校对后：设备最多 12 小时，每吨净利润 34 元。"
    page.locator("#voice-transcript").fill(reviewed)

    # A failed attempt to re-dictate must not destroy the already reviewed draft.
    failed = start(page)
    event(page, failed, "error", error="not-allowed")
    event(page, failed, "end")
    expect(page.locator("#voice-transcript")).to_have_value(reviewed)
    expect(page.locator("#voice-append")).to_be_enabled()
    expect(page.locator("#problem-text")).to_have_value(original_problem)

    # Normal end with no recognition results has the same preservation contract.
    empty = start(page)
    event(page, empty, "end")
    expect(page.locator("#voice-transcript")).to_have_value(reviewed)
    expect(page.locator("#voice-transcript")).to_be_editable()
    expect(page.locator("#voice-replace")).to_be_enabled()
    expect(page.locator("#problem-text")).to_have_value(original_problem)

    # Also cover a synchronous browser failure before any start event arrives.
    page.evaluate("window.__voiceStub.startError = { name: 'NotAllowedError', message: 'Simulated denied restart' }")
    page.locator("#voice-toggle").click()
    expect(page.locator("#voice-transcript")).to_have_value(reviewed)
    expect(page.locator("#voice-toggle")).to_be_enabled()
    expect(page.locator("#problem-text")).to_have_value(original_problem)


def test_description_changes_cannot_solve_an_old_confirmed_model(page: Page) -> None:
    expect(page.locator("#solve-button")).to_be_enabled()
    page.locator("#problem-text").fill("键盘修改了目标和约束；原模型尚未更新。")
    expect(page.locator("#model-confirmed")).not_to_be_checked()
    expect(page.locator("#solve-button")).to_be_disabled()
    page.locator("#model-confirmed").check()
    expect(page.locator("#solve-button")).to_be_disabled()

    # Choosing a complete example explicitly replaces the description/model pair.
    page.locator("#load-example").click()
    expect(page.locator("#solve-button")).to_be_enabled()

    voice = start(page)
    results(page, voice, ("x 的范围是零到二，最大化 x。", True))
    stop_and_end(page, voice)
    page.locator("#voice-replace").click()
    expect(page.locator("#model-confirmed")).not_to_be_checked()
    expect(page.locator("#solve-button")).to_be_disabled()
    page.locator("#model-confirmed").check()
    expect(page.locator("#solve-button")).to_be_disabled()

    # A failed import is not a new model; an explicitly applied valid model is.
    page.locator(".advanced-editor summary").click()
    page.locator("#model-json").fill("{not valid JSON}")
    page.locator("#apply-json").click()
    expect(page.locator("#json-feedback")).not_to_have_text("")
    expect(page.locator("#solve-button")).to_be_disabled()
    model = {
        "name": "语音描述对应的已审阅模型", "sense": "max",
        "variables": [{"name": "x", "lower": "0", "upper": "2", "kind": "continuous"}],
        "objective": ["1"], "constraints": [],
    }
    page.locator("#model-json").fill(json.dumps(model, ensure_ascii=False))
    page.locator("#apply-json").click()
    expect(page.locator("#json-feedback")).to_have_text("")
    page.locator("#model-confirmed").check()
    expect(page.locator("#solve-button")).to_be_enabled()


def test_navigation_preserves_draft_and_example_change_clears_it(page: Page) -> None:
    old = start(page)
    results(page, old, ("Do not carry this into another view.", True))
    page.locator('[data-view="verify"]').click()
    assert calls(page)[old]["abort"] == 1
    page.locator('[data-view="workspace"]').click()
    expect(page.locator("#voice-panel")).to_be_visible()
    assert_draft(page, "Do not carry this into another view.")
    results(page, old, ("Late navigation result.", True))
    assert_draft(page, "Do not carry this into another view.")

    index = start(page)
    results(page, index, ("Do not carry this into a new example.", True))
    page.locator("#load-example").click()
    assert calls(page)[index]["abort"] == 1
    expect(page.locator("#voice-panel")).to_be_hidden()
    expect(page.locator("#voice-transcript")).to_have_value("")


def test_hidden_document_stops_recording_and_preserves_draft(page: Page) -> None:
    index = start(page)
    results(page, index, ("Background tabs must not keep recording.", True))
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', { configurable: true, value: true });
        Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    assert calls(page)[index]["abort"] == 1
    page.evaluate("""() => {
        delete document.hidden;
        delete document.visibilityState;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(page.locator("#voice-panel")).to_be_visible()
    assert_draft(page, "Background tabs must not keep recording.")
    results(page, index, ("Late background result.", True))
    assert_draft(page, "Background tabs must not keep recording.")
    expect(page.locator("#voice-transcript")).to_be_editable()


def test_unsupported_browser_preserves_keyboard_input(page: Page) -> None:
    expect(page.locator("#voice-toggle")).to_be_disabled()
    expect(page.locator("#voice-panel")).to_be_hidden()
    assert (page.locator("#voice-status").text_content() or "").strip()
    page.locator("#problem-text").fill("键盘输入仍然可以使用。")
    expect(page.locator("#problem-text")).to_have_value("键盘输入仍然可以使用。")
    expect(page.locator("#build-model")).to_be_enabled()
    page.screenshot(path=str(OUTPUT / "unsupported-browser.png"), full_page=True)


def test_mobile_panel_and_controls(page: Page) -> None:
    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        index = start(page)
        results(page, index, ("每天安排甲乙产品生产，设备运行不超过五小时。", True))
        stop_and_end(page, index)
        for selector in ("#voice-transcript", "#voice-replace", "#voice-append", "#voice-cancel"):
            expect(page.locator(selector)).to_be_visible()
        sizes = page.evaluate("""() => ({
            viewport: document.documentElement.clientWidth,
            body: document.body.scrollWidth,
            document: document.documentElement.scrollWidth
        })""")
        assert sizes["body"] <= sizes["viewport"] + 1, sizes
        assert sizes["document"] <= sizes["viewport"] + 1, sizes
        page.screenshot(path=str(OUTPUT / f"voice-mobile-{width}.png"), full_page=True)
        page.locator("#voice-cancel").click()


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    cases: list[tuple[Callable[[Page], None], bool]] = [
        (test_draft_only_and_result_revisions, True),
        (test_stop_accepts_final_result_then_append, True),
        (test_empty_session_has_no_applicable_text, True),
        (test_cancel_ignores_late_results_and_old_session_end, True),
        (test_reviewed_draft_is_not_overwritten_by_late_events, True),
        (test_recognition_errors_recover_without_model_changes, True),
        (test_error_retains_draft_and_synchronous_start_failure_recovers, True),
        (test_restart_without_new_text_restores_the_reviewed_draft, True),
        (test_description_changes_cannot_solve_an_old_confirmed_model, True),
        (test_navigation_preserves_draft_and_example_change_clears_it, True),
        (test_hidden_document_stops_recording_and_preserves_draft, True),
        (test_unsupported_browser_preserves_keyboard_input, False),
        (test_mobile_panel_and_controls, True),
    ]
    completed = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for test, supported in cases:
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                context.add_init_script(SPEECH_STUB if supported else UNSUPPORTED_STUB)
                unexpected_model_calls: list[str] = []
                def block_model(route):
                    unexpected_model_calls.append(route.request.url)
                    route.fulfill(status=500, content_type="application/json", body=json.dumps({"error":"Voice tests must not call modeling automatically."}))
                context.route("**/api/model", block_model)
                context.tracing.start(screenshots=True, snapshots=True, sources=True)
                page = context.new_page()
                page.set_default_timeout(TIMEOUT)
                errors: list[str] = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                passed = False
                try:
                    response = page.goto(URL, wait_until="domcontentloaded")
                    assert response and response.ok, f"Cannot load app at {URL}"
                    expect(page.locator("#engine-badge")).to_contain_text("Rust /", timeout=TIMEOUT)
                    expect(page.locator("#voice-toggle")).to_be_visible()
                    test(page)
                    assert not unexpected_model_calls, unexpected_model_calls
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
                        print(json.dumps({"failed":test.__name__,"javascript_errors":errors,"unexpected_model_calls":unexpected_model_calls}, ensure_ascii=False), flush=True)
                    else:
                        context.tracing.stop()
                    context.close()
        finally:
            browser.close()
    print(json.dumps({"ok":True,"simulation_only":True,"real_audio_tested":False,"tests":completed,"model_calls":0,"artifacts":str(OUTPUT)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
