// Browser-provided speech recognition. Audio is never recorded or uploaded by this app.
// A separate draft prevents recognition events from overwriting an existing problem.
export function attachVoiceInput({ problem, refinement, destination, toggle, language, panel, transcript, status, replace, append, cancel, onApply, onActiveChange }) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const supported = typeof Recognition === 'function' && window.isSecureContext;
  let session = null;
  let disabled = false;
  let phase = 'idle';
  let startupTimer, durationTimer, endTimer;
  const idleHint = '点击后允许麦克风访问；识别文字会先保留为草稿，不会自动提交。';
  const unsupportedHint = !window.isSecureContext
    ? '语音输入需要 HTTPS 或本机 localhost 地址。你仍可使用系统键盘听写或直接输入文字。'
    : '当前浏览器未提供网页语音识别。可以使用系统键盘听写或直接输入文字，建模功能不受影响。';

  function active() { return session !== null; }
  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle('voice-error', error);
  }
  function clearTimers() {
    clearTimeout(startupTimer); clearTimeout(durationTimer); clearTimeout(endTimer);
  }
  function render() {
    const running = active();
    toggle.disabled = !supported || disabled || phase === 'stopping';
    toggle.querySelector('[data-voice-label]').textContent = running
      ? (phase === 'stopping' ? '正在结束…' : '停止识别')
      : (transcript.value.trim() ? '重新说' : '语音输入');
    toggle.setAttribute('aria-pressed', String(running));
    toggle.classList.toggle('listening', running);
    language.disabled = !supported || disabled || running;
    if (destination) destination.disabled = disabled || running;
    transcript.readOnly = running;
    replace.disabled = append.disabled = disabled || running || !transcript.value.trim();
    cancel.disabled = disabled;
    onActiveChange?.(running);
  }
  function abortEngine(recognition) {
    try { recognition.abort(); } catch { /* Already ended or never started. */ }
  }
  function finish(current, text, error = false, abort = false) {
    if (session !== current) return;
    session = null; clearTimers(); phase = 'review';
    if (abort) abortEngine(current.recognition);
    if (!transcript.value.trim() && current.previousDraft.trim()) {
      transcript.value = current.previousDraft;
      text += ' 已恢复上一份语音草稿。';
    }
    message(text, error); render();
  }
  function reset() {
    const previous = session;
    session = null; clearTimers(); phase = 'idle';
    if (previous) abortEngine(previous.recognition);
    transcript.value = ''; panel.hidden = true;
    message(supported ? idleHint : unsupportedHint); render();
  }
  function suspend() {
    if (!session) return;
    finish(session, transcript.value.trim()
      ? '语音已停止，识别草稿已保留。请核对后使用。'
      : '语音已停止。返回后可重新开始，不会自动开启麦克风。', false, true);
  }
  function stop(timed = false) {
    if (!session || phase === 'stopping') return;
    const current = session;
    phase = 'stopping'; clearTimers();
    message(timed ? '已达到单次两分钟上限，正在整理最后一句…' : '正在整理最后一句…'); render();
    endTimer = setTimeout(() => finish(current, '识别服务未及时结束，已停止。请核对保留的草稿后使用。', true, true), 8000);
    try { current.recognition.stop(); }
    catch { finish(current, '识别已停止，请检查保留的草稿。', true, true); }
  }
  function start() {
    if (!supported || disabled || session) return;
    let recognition;
    try { recognition = new Recognition(); }
    catch { message('无法启动浏览器语音服务。请使用系统键盘听写或文字输入。', true); return; }
    const current = { recognition, interim: false, previousDraft: transcript.value };
    session = current; phase = 'starting'; transcript.value = ''; panel.hidden = false;
    recognition.lang = language.value;
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => {
      if (session !== current || phase === 'stopping') return;
      clearTimeout(startupTimer); phase = 'listening';
      message('正在听写。说完后点击“停止识别”；浏览器也可能自动结束这一段。'); render();
      durationTimer = setTimeout(() => stop(true), 120000);
    };
    recognition.onresult = (event) => {
      if (session !== current) return;
      const pieces = []; current.interim = false;
      // results is the complete session snapshot: interim entries can be revised or removed.
      for (let i = 0; i < event.results.length; i++) {
        const result = event.results[i];
        const text = String(result[0]?.transcript || '').trim();
        if (text) pieces.push(text);
        if (text && !result.isFinal) current.interim = true;
      }
      transcript.value = pieces.join(recognition.lang.startsWith('zh') ? '' : ' ');
      render();
    };
    recognition.onerror = (event) => {
      if (session !== current) return;
      const errors = {
        'not-allowed': '麦克风访问未获允许。请检查浏览器地址栏中的站点权限和系统麦克风权限，再重试。',
        'service-not-allowed': '当前浏览器不允许使用语音识别服务。可以使用系统键盘听写或文字输入。',
        'audio-capture': '没有可用的麦克风。请检查麦克风连接及系统输入设备。',
        'network': '语音识别服务连接失败。请检查网络，或使用系统键盘听写。',
        'no-speech': '没有听到清晰的语音。请靠近麦克风，再试一次。',
        'language-not-supported': '当前识别服务不支持所选语言。请切换语言或使用系统键盘听写。',
        'aborted': '浏览器已中止本次语音识别。可重新开始。',
      };
      const text = errors[event.error] || '语音识别没有完成。可以重试，或直接编辑文字。';
      finish(current, text + (transcript.value.trim() ? ' 已保留识别草稿，请核对后使用。' : ''), true, true);
    };
    recognition.onend = () => {
      if (session !== current) return;
      finish(current, transcript.value.trim()
        ? (current.interim ? '识别已结束；部分文字未经最终确认，请核对数字和单位，再使用草稿。' : '识别已结束。可以编辑草稿，请特别核对数字、单位和“至少／不超过”等条件。')
        : '本次没有识别到文字。请点击“语音输入”重试，或直接输入。');
    };
    message('正在等待麦克风权限并连接语音服务…'); render();
    startupTimer = setTimeout(() => finish(current, '语音服务未能及时启动。请检查麦克风权限与网络后重试。', true, true), 30000);
    try { recognition.start(); }
    catch { finish(current, '无法开始语音识别。请确认麦克风权限，稍后重试。', true, true); }
  }
  function apply(mode) {
    if (disabled || active()) return;
    const text = transcript.value.trim(); if (!text) return;
    const target = destination?.value === 'refinement' && refinement ? refinement : problem;
    target.value = mode === 'replace' ? text : [target.value.trimEnd(), text].filter(Boolean).join('\n');
    reset();
    target.dispatchEvent(new Event('input', { bubbles: true }));
    onApply?.(target);
    target.focus(); target.setSelectionRange(target.value.length, target.value.length);
    message(target === refinement ? '语音已填入补充要求。请点击“更新问题与模型”，审阅修改后再求解。' : '语音草稿已填入问题。请点击“生成模型”，核对模型后再求解。');
  }
  toggle.addEventListener('click', () => active() ? stop() : start());
  cancel.addEventListener('click', reset);
  replace.addEventListener('click', () => apply('replace'));
  append.addEventListener('click', () => apply('append'));
  transcript.addEventListener('input', render);
  destination?.addEventListener('change', () => {
    const suffix = destination.value === 'refinement' ? '补充' : '问题';
    replace.textContent = `替换${suffix}`; append.textContent = `追加到${suffix}`;
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) suspend(); });
  window.addEventListener('pagehide', suspend);
  message(supported ? idleHint : unsupportedHint); render();
  return {
    cancel: reset, suspend, isActive: active,
    setDisabled(value) { disabled = value; if (disabled) suspend(); render(); },
  };
}
