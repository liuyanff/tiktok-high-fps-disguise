'use strict';
const $ = selector => document.querySelector(selector);
const $$ = selector => [...document.querySelectorAll(selector)];
const state = { mode: 'frames', frameOutput: '60', file: null, info: null, objectUrl: null, source: null,
  engine: 'standard', resolution: '1440', look: 'natural', strength: .45, denoise: true, targetFps: 60,
  interpolation: 'cpu', preview: false, previewSeconds: 5,
  busy: false, job: null, resultUrl: null, result: null, health: { ai: false, ffmpeg: false },
  generation: 0, xhr: null };
const lookNames = { natural: '自然', vivid: '鲜明', cool: '冷调', warm: '暖调' };
const { api, fileSize, activeStates } = Studio;
const icon = name => { const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use'); use.setAttribute('href', '#i-' + name); svg.append(use); return svg; };
const show = (selector, visible) => { $(selector).hidden = !visible; };
function toast(message) { $('#toast').textContent = message; $('#toast').classList.add('show');
  clearTimeout(window.toastTimer); window.toastTimer = setTimeout(() => $('#toast').classList.remove('show'), 3300); }
function reveal(selector) {
  requestAnimationFrame(() => {
    const panel = $(selector);
    if (panel.hidden || document.hidden) return;
    const bounds = panel.getBoundingClientRect();
    if (bounds.bottom > innerHeight - 16 || bounds.top < 0) {
      panel.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    }
  });
}
function error(message) {
  $('#errorText').textContent = message;
  if ($('#errorBanner').hidden) reveal('#errorBanner');
  show('#errorBanner', true);
}
function clearError() { show('#errorBanner', false); }
function formatFps(fps) { return fps ? Number(fps.toFixed(2)).toString() : '—'; }
function duration(seconds) { if (!Number.isFinite(seconds) || seconds <= 0) return '—'; if (seconds < 1) return seconds.toFixed(2) + 's'; return `${Math.floor(seconds / 60)}:${Math.floor(seconds % 60).toString().padStart(2, '0')}`; }
function baseName(name) { return name.replace(/\.[^.]+$/, ''); }
function readableBytes(n) { return n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(1) + ' GB' : (n / 1024 ** 2).toFixed(0) + ' MB'; }
function estimateSpace() {
  const heavy = state.mode === 'enhance' && state.engine === 'ai' || state.mode === 'interpolate' && state.interpolation === 'rife';
  show('#spaceEstimate', heavy);
  if (!heavy) return;
  const node = $('#spaceEstimate'), info = state.info;
  node.classList.remove('warning');
  if (!info?.width || !info?.height || !info?.duration || !(info.averageFps || info.fps)) { node.textContent = '这里只是处理峰值预估，不会提前占用磁盘；中间帧会在完成、取消或服务异常重启后清理。'; return; }
  const fps = info.averageFps || info.fps;
  const start = Math.max(0, Number($('#previewStart').value) || 0);
  const seconds = state.preview ? Math.max(0, Math.min(state.previewSeconds, info.duration - start)) : info.duration;
  const frameBytes = pixels => {
    const hd = 1920 * 1080, uhd = 3840 * 2160;
    return pixels <= hd ? Math.max(65536, pixels / hd * 2.5 * 1024 ** 2) : (2.5 + (pixels - hd) / (uhd - hd) * 5.5) * 1024 ** 2;
  };
  const pixels = info.width * info.height;
  const bytes = state.mode === 'enhance' ? seconds * fps * (frameBytes(pixels) + frameBytes(pixels * 4)) : seconds * (fps + state.targetFps) * frameBytes(pixels);
  const free = state.health.disk_free;
  node.textContent = `预计处理时峰值约 ${readableBytes(bytes)}${free != null ? ` · 可用 ${readableBytes(free)}` : ''}，不会提前占用。完成后中间帧自动清理，实际峰值取决于画面复杂度。`;
  node.classList.toggle('warning', free != null && bytes > free);
}
function legacyFrames() { return state.mode === 'frames' && state.frameOutput === 'legacy'; }
function frameProblem() {
  if (state.mode !== 'frames' || !state.info) return '';
  const info = state.info;
  if (legacyFrames()) {
    if (info.parseError) return info.parseError;
    return [60, 120].includes(Math.round(info.fps)) && info.videoTracks === 1
      ? '' : '旧版伪装需要 60 或 120 FPS 的单视频轨道 MP4。';
  }
  const fps = info.averageFps || info.fps;
  if (!fps || fps >= Number(state.frameOutput) - .1) return '';
  const suggestion = fps >= 29.9 ? '可改选 30 FPS，或使用视频补帧。' : '请使用视频补帧。';
  return `原片约 ${formatFps(fps)} FPS，低于目标帧率。${suggestion}`;
}
function renderFrameSettings() {
  const legacy = legacyFrames(), info = state.info;
  const rate = info?.averageFps || info?.fps;
  const factor = Math.round(info?.fps) === 120 ? 4 : 2;
  $('#fromFps').textContent = formatFps(rate);
  $('#toFps').textContent = legacy ? (rate && !frameProblem() ? formatFps(rate / factor) : '≈30') : state.frameOutput;
  $('#frameCaption').textContent = legacy ? '修改时间标记' : '原速 · 恒定帧率';
  $('#frameFormat').textContent = legacy ? 'MP4 · 保留原编码' : 'MP4 · H.264 / AAC';
  $('#frameLocation').textContent = legacy ? '浏览器本地' : '本机 FFmpeg';
  $('#frameNotice').textContent = legacy
    ? '旧版会将时长拉长至 2 或 4 倍，声音可能不同步。发布请选原速导出。'
    : '请使用未改过时间标记的原片。保持原速重新编码，导出后校验帧数、时长和音轨。';
}
function setBusy(busy) {
  state.busy = busy;
  $$('[data-mode], [data-frame-output], [data-engine], [data-resolution], [data-look], [data-target-fps], [data-interpolation], [data-preview], [data-preview-seconds], #previewStart, #useCurrentTime, #strength, #denoiseSwitch, #replaceBtn, #resetSettings').forEach(button => button.disabled = busy);
  if (!busy) { $('#aiEngineBtn').disabled = !state.health.ai; $('#rifeBtn').disabled = !state.health.rife; }
  $('#dropzone').setAttribute('aria-disabled', String(busy));
  refreshButton();
}
function refreshButton() {
  $('#processBtn').disabled = !state.file || !state.info || state.busy || !!frameProblem();
  const actions = { frames: legacyFrames() ? '生成旧版慢放文件' : `原速导出 ${state.frameOutput} FPS`,
    interpolate: '开始补帧', enhance: '开始画质提升' };
  $('#processBtn>span').textContent = state.busy ? '正在处理…' : actions[state.mode];
}
function setMode(mode) {
  if (state.busy) { toast('请等待当前处理完成，或先取消任务'); return; }
  state.mode = mode;
  $$('[data-mode]').forEach(button => {
    const selected = button.dataset.mode === mode;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-pressed', String(selected));
  });
  show('#frameSettings', mode === 'frames'); show('#enhanceSettings', mode === 'enhance'); show('#interpolateSettings', mode === 'interpolate');
  const legacy = legacyFrames();
  if (mode === 'frames') renderFrameSettings();
  show('#previewSettings', !legacy);
  show('#resetSettings', !legacy);
  $('#dropHint').textContent = legacy ? 'MP4 · 60 / 120 FPS · 最大 2 GB' : 'MP4 / MOV / MKV / WebM · 最大 2 GB';
  $('#privacyLine>span').textContent = legacy ? '视频仅在当前浏览器中处理，无需上传。' : '视频仅发送到本机服务，不会上传至云端。';
  show('.process-summary', mode !== 'frames');
  $('#summaryLabel').textContent = mode === 'interpolate' ? '输出 MP4 · 原分辨率' : '输出 MP4 · 保留原帧率';
  $('#summaryValue').textContent = mode === 'interpolate' ? state.targetFps + ' FPS' : 'H.264';
  const footnotes = { frames: legacy ? '支持 59.94 / 60 / 119.88 / 120 FPS' : '保持原分辨率 · 最长 10 分钟',
    interpolate: '最长 10 分钟 · 补帧时长取决于素材和电脑性能', enhance: '标准最长 10 分钟 · AI 最长 60 秒' };
  $('#buttonFootnote').textContent = footnotes[mode];
  $('#fileInput').accept = legacy ? '.mp4,.m4v,video/mp4' : '.mp4,.mov,.mkv,.m4v,.webm,.avi,video/*';
  renderHow(); clearError(); refreshButton(); estimateSpace();
  const problem = frameProblem();
  if (problem) error(problem);
}
function renderHow() {
  const descriptions = legacyFrames() ? [
    ['frames', '保留原始帧', '只改时间标记，保留每一帧的编码数据。'],
    ['shield', '本地处理', '源文件保留在设备上，处理过程无需联网。'],
    ['download', '导出副本', '离开工作台前，请下载生成的 MP4。']
  ] : state.mode === 'frames' ? [
    ['frames', '选择原片', '从未改过时间标记的素材开始。'],
    ['clock', '保持原速', '按时间采样，120 FPS 也能原速转为 60 FPS。'],
    ['download', '检查成片', '先预览画面和声音，再下载 MP4。']
  ] : state.mode === 'interpolate' ? [
    ['motion', '生成中间帧', '根据相邻画面估算物体的运动轨迹。'],
    ['clock', '保持原速', '在原有时长内增加画面帧数。'],
    ['film', '先试一段', '选择运动明显的片段，检查细节和遮挡。']
  ] : [
    ['spark', '重建细节', '选择标准降噪锐化，或用 AI 逐帧增强。'],
    ['film', '最高输出 4K', '按原始画面比例缩放，保留原帧率。'],
    ['shield', '所有处理留在本机', '使用你自己的电脑完成，处理结果随时下载。']
  ];
  $$('.how-item').forEach((item, index) => { const [name, title, text] = descriptions[index];
    item.querySelector('.how-icon').replaceChildren(icon(name)); item.querySelector('b').textContent = title; item.querySelector('p').textContent = text; });
}
function resetResult() {
  comparison.close();
  if (state.resultUrl?.startsWith('blob:')) URL.revokeObjectURL(state.resultUrl);
  if (state.result?.job && $('#sourceVideo').getAttribute('src') !== state.objectUrl) {
    $('#sourceVideo').src = state.objectUrl;
    $('#videoBadge').textContent = '原始视频';
  }
  show('#resultPanel', false); show('#comparison', false); show('#progressPanel', false);
  state.resultUrl = null; state.result = null; state.job = null;
  $('#previewOriginal').classList.add('selected'); $('#previewResult').classList.remove('selected'); $('#compareBtn').classList.remove('selected');
}
function displayMetrics(info) {
  $('#metricResolution').replaceChildren(document.createTextNode(info.width && info.height ? `${Math.round(info.width)} × ${Math.round(info.height)}` : '—'));
  $('#metricFps').innerHTML = ''; $('#metricFps').append(document.createTextNode(formatFps(info.averageFps || info.fps) + ' '));
  const fpsUnit = document.createElement('small'); fpsUnit.textContent = 'FPS'; $('#metricFps').append(fpsUnit);
  $('#metricDuration').textContent = duration(info.duration);
  $('#metricSize').textContent = fileSize(state.file.size);
  if (state.mode === 'frames') renderFrameSettings();
  estimateSpace();
}
async function selectFile(file) {
  if (!file || state.busy) return;
  if (file.size > 2 * 1024 ** 3) { error('文件超过 2 GB，请选择更小的视频'); return; }
  if (!file.size) { error('文件为空，请重新选择'); return; }
  const generation = ++state.generation;
  clearError(); resetResult();
  if (state.objectUrl?.startsWith('blob:')) URL.revokeObjectURL(state.objectUrl);
  state.file = file; state.info = null; state.source = null;
  // Keep the selected File and in-memory output available while browsing history.
  const historyLink = $('nav a[href="/history.html"]');
  historyLink.target = '_blank';
  historyLink.rel = 'noopener';
  historyLink.title = '在新标签页打开任务中心，保留当前选片';
  state.objectUrl = URL.createObjectURL(file);
  $('#sourceVideo').src = state.objectUrl;
  show('#fileStrip', true);
  $('#previewStart').value = '0';
  show('#dropzone', false); show('#loadedPreview', true); show('#replaceBtn', true); show('#previewState', false); show('#fileCheck', false);
  $('#videoBadge').textContent = '原始视频'; $('#fileName').textContent = file.name;
  $('#fileDetail').textContent = '读取视频信息…'; $('#previewTitle').textContent = '素材预览';
  refreshButton();
  let info = { width: 0, height: 0, duration: 0, fps: 0 };
  try {
    const parsed = await MP4Timing.inspect(file);
    info = { width: parsed.width, height: parsed.height, duration: parsed.duration,
      fps: parsed.fps, averageFps: parsed.averageFps, videoTracks: parsed.videoTracks };
  } catch (failure) {
    info.parseError = failure.message;
  }
  if (generation !== state.generation) return;
  if ($('#sourceVideo').readyState >= 1) {
    const video = $('#sourceVideo');
    info.width = video.videoWidth || info.width; info.height = video.videoHeight || info.height;
    if (Number.isFinite(video.duration)) info.duration = video.duration;
  }
  state.info = info; displayMetrics(info);
  $('#fileDetail').textContent = `${fileSize(file.size)} · ${info.fps ? formatFps(info.averageFps || info.fps) + ' FPS' : '帧率将在本机处理时读取'} · 原文件保留`;
  show('#fileCheck', true); refreshButton();
  const problem = frameProblem();
  if (problem) error(problem);
}
$('#sourceVideo').addEventListener('loadedmetadata', () => {
  if (!state.file || !state.info || state.result?.job && $('#sourceVideo').getAttribute('src') !== state.objectUrl) return;
  const video = $('#sourceVideo');
  state.info.width = video.videoWidth || state.info.width;
  state.info.height = video.videoHeight || state.info.height;
  if (Number.isFinite(video.duration)) state.info.duration = video.duration;
  displayMetrics(state.info);
});
function setProgress(value, message, title = '正在提升你的画面') {
  if ($('#progressPanel').hidden) reveal('#progressPanel');
  show('#progressPanel', true);
  const clamped = Math.max(0, Math.min(100, value));
  $('#progressPercent').textContent = Math.round(clamped) + '%';
  $('#progressBar').style.width = clamped + '%';
  $('#progressTitle').textContent = title; $('#progressMessage').textContent = message;
}
const resultNames = { frames: '旧版慢放文件', export: '原速版', interpolate: '补帧版', enhance: '增强版' };
function showResult(url, filename, title, text, type) {
  show('#progressPanel', false); show('#resultPanel', true);
  $('#resultTitle').textContent = title; $('#resultDescription').textContent = text;
  $('#downloadBtn').href = url; $('#downloadBtn').download = filename;
  show('#enhanceResultActions', type !== 'frames');
  reveal('#resultPanel');
  state.resultUrl = url;
  $('#downloadBtn>span').textContent = '下载' + resultNames[type];
  $('#previewResult').textContent = '预览' + resultNames[type];
}
async function processFrames() {
  const started = performance.now(); setBusy(true); clearError(); resetResult();
  setProgress(8, '正在读取 MP4 时间信息', '正在生成高帧伪装版'); show('#cancelBtn', false);
  try {
    const result = await MP4Timing.process(state.file);
    setProgress(100, '所有编码帧已完整保留', '处理完成');
    const name = baseName(state.file.name) + '_旧版慢放.mp4';
    const url = URL.createObjectURL(result.blob);
    state.result = { type: 'frames', ...result };
    showResult(url, name, '旧版慢放文件已生成',
      `${formatFps(result.fps)} → 约 ${formatFps(result.targetFps)} FPS 标记 · ${fileSize(result.blob.size)} · 普通播放时长延长，声音可能异常，请先试听`, 'frames');
    const record = { id: crypto.randomUUID?.() || String(Date.now()), name: state.file.name,
      type: 'frames', created: Date.now() / 1000, status: 'done', size: result.blob.size,
      detail: `${formatFps(result.fps)} → 约 ${formatFps(result.targetFps)} FPS · ${((performance.now() - started) / 1000).toFixed(2)} 秒`,
      filename: name };
    Studio.saveFrame(record);
    toast('处理完成，请在离开工作台前下载');
  } catch (failure) { show('#progressPanel', false); error(failure.message); }
  finally { setBusy(false); }
}
function uploadSource() {
  return new Promise((resolve, reject) => {
    if (!(state.file instanceof File)) { reject(new Error('原素材已清理，请重新选择视频')); return; }
    const form = new FormData(); form.append('file', state.file);
    const xhr = new XMLHttpRequest(); state.xhr = xhr;
    xhr.open('POST', '/api/uploads'); xhr.responseType = 'json';
    xhr.upload.onprogress = event => { if (event.lengthComputable) setProgress(0, `传输到本机服务 · ${Math.round(event.loaded / event.total * 100)}%`, '准备视频'); };
    xhr.onerror = () => reject(new Error('本机连接中断，请确认 python server.py 正在运行'));
    xhr.onabort = () => reject(new Error('已取消传输'));
    xhr.onload = () => xhr.status >= 200 && xhr.status < 300 ? resolve(xhr.response) : reject(new Error(xhr.response?.error || '上传失败'));
    xhr.onloadend = () => { state.xhr = null; }; xhr.send(form);
  });
}
async function processLocalJob() {
  if (!state.health.ffmpeg) { error('视频处理需要本机服务。请在项目目录运行 python server.py，并确认已安装 FFmpeg。'); return; }
  if (state.mode === 'enhance' && state.engine === 'ai' && !state.preview && state.info?.duration > 60) { error('AI 模式支持 60 秒以内的视频。更长的视频请使用标准增强或片段试处理。'); return; }
  const previewStart = Number($('#previewStart').value);
  if (state.preview && ($('#previewStart').value.trim() === '' || !Number.isFinite(previewStart) || previewStart < 0 || (state.info?.duration && previewStart >= state.info.duration))) { error('请输入视频时长范围内的有效试处理起点。'); return; }
  setBusy(true); clearError(); resetResult(); show('#cancelBtn', true); $('#cancelBtn').disabled = false;
  setProgress(0, '仅发送到本机，不经过第三方服务器', '准备视频');
  try {
    if (!state.source) state.source = await uploadSource();
    state.info = { ...state.info, ...state.source }; displayMetrics(state.info);
    const options = {
      frames: { engine: 'export', target_fps: Number(state.frameOutput) },
      interpolate: { engine: 'interpolate', target_fps: state.targetFps, interpolation_method: state.interpolation },
      enhance: { engine: state.engine, resolution: state.resolution, look: state.look, strength: state.strength, denoise: state.denoise }
    };
    const job = await api('/api/jobs', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_id: state.source.id, ...options[state.mode],
        preview: state.preview, preview_start: previewStart, preview_seconds: state.previewSeconds }) });
    state.job = job; pollJob(job.id);
  } catch (failure) { show('#progressPanel', false); error(failure.message); setBusy(false); }
}
async function pollJob(id) {
  try {
    const job = await api('/api/jobs/' + id); state.job = job;
    const { engine, preview } = job.options;
    const type = ['interpolate', 'export'].includes(engine) ? engine : 'enhance';
    const action = { interpolate: '补帧', export: '原速导出', enhance: '画质提升' }[type];
    const detail = job.status === 'queued' && job.ahead != null ? (job.ahead ? `前面还有 ${job.ahead} 个任务` : '即将开始') : job.message + (job.eta_seconds != null ? ` · 预计剩余 ${duration(job.eta_seconds)}（仅供参考）` : '');
    setProgress(job.progress, detail, job.status === 'queued' ? '任务已排队' : '正在' + action);
    if (activeStates.includes(job.status)) { window.pollTimer = setTimeout(() => pollJob(id), 1200); return; }
    show('#progressPanel', false); setBusy(false); clearError();
    if (job.status === 'done') {
      const result = job.result;
      state.result = { type, job };
      const suffix = { interpolate: '补帧', export: `原速${result.fps}fps`, enhance: '增强' }[type];
    let description = engine === 'ai' ? 'Real-ESRGAN AI 超分' : '标准增强';
    if (type === 'interpolate') description = job.options.interpolation_method === 'rife' ? 'RIFE GPU 补帧' : '标准补帧';
    if (type === 'export') description = `${result.frame_count} 帧 · ${result.duration.toFixed(2)} 秒 · ${result.has_audio ? 'AAC 48 kHz' : '无音轨'} · 文件校验通过`;
      const clip = preview ? ` · 片段 ${job.options.preview_start.toFixed(1)}s 起，${job.options.clip_duration.toFixed(1)}s` : '';
      showResult(result.url + '?download=1', baseName(job.name) + '_' + suffix + (preview ? '_试处理' : '') + '.mp4',
        preview ? '试处理完成' : action + '完成',
        `${result.width} × ${result.height} · ${formatFps(result.fps)} FPS · ${fileSize(result.size)} · ${description}${clip}`, type);
      show('#prepareFull', !!preview);
      show('#disguiseResult', type !== 'export' && result.fps >= 29.9);
      toast(action + '完成，可以预览、对比并下载');
    } else if (job.status === 'failed') error(job.message);
    else toast('已取消处理');
  } catch (failure) {
    if (failure.status === 404) {
      show('#progressPanel', false);
      setBusy(false);
      error('任务已不存在，请重新提交。');
      return;
    }
    error(failure.message + '。恢复连接后会继续查询进度。');
    window.pollTimer = setTimeout(() => pollJob(id), 4000);
  }
}
$$('[data-mode]').forEach(button => button.onclick = () => setMode(button.dataset.mode));
$('#dropzone').onclick = () => { if (!state.busy) $('#fileInput').click(); };
$('#dropzone').onkeydown = event => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); if (!state.busy) $('#fileInput').click(); } };
$('#replaceBtn').onclick = () => { if (!state.busy) $('#fileInput').click(); };
$('#fileInput').onchange = event => { selectFile(event.target.files[0]); event.target.value = ''; };
['dragenter', 'dragover'].forEach(name => $('#dropzone').addEventListener(name, event => { event.preventDefault(); if (!state.busy) $('#dropzone').classList.add('dragover'); }));
['dragleave', 'drop'].forEach(name => $('#dropzone').addEventListener(name, event => { event.preventDefault(); $('#dropzone').classList.remove('dragover'); }));
$('#dropzone').addEventListener('drop', event => { if (!state.busy) selectFile(event.dataTransfer.files[0]); });
window.addEventListener('dragover', event => event.preventDefault()); window.addEventListener('drop', event => event.preventDefault());
$('#processBtn').onclick = () => { if (!state.file || state.busy || frameProblem()) return; legacyFrames() ? processFrames() : processLocalJob(); };
$('#dismissError').onclick = clearError;
$('#cancelBtn').onclick = async () => {
  if (state.xhr) { state.xhr.abort(); return; }
  if (!state.job) return;
  $('#cancelBtn').disabled = true;
  try { await api('/api/jobs/' + state.job.id + '/cancel', { method: 'POST' }); }
  catch (failure) { error(failure.message); $('#cancelBtn').disabled = false; }
};
function selectOption(selector, button) {
  $$(selector).forEach(item => {
    const selected = item === button;
    item.classList.toggle('selected', selected);
    item.setAttribute('aria-pressed', String(selected));
  });
}
function bindOptions(selector, update) {
  $$(selector).forEach(button => {
    button.setAttribute('aria-pressed', String(button.classList.contains('selected')));
    button.onclick = () => {
      selectOption(selector, button);
      update(button.dataset);
      estimateSpace();
    };
  });
}
bindOptions('[data-frame-output]', ({ frameOutput }) => {
  state.frameOutput = frameOutput;
  setMode('frames');
});
bindOptions('[data-engine]', ({ engine }) => {
  state.engine = engine;
  $('#engineDescription').textContent = engine === 'ai' ? 'Real-ESRGAN · GPU 逐帧细节重建 · 最长 60 秒' : 'Lanczos 放大 · 温和降噪 · 细节锐化';
});
bindOptions('[data-resolution]', ({ resolution }) => { state.resolution = resolution; });
bindOptions('[data-target-fps]', ({ targetFps }) => {
  state.targetFps = Number(targetFps);
  $('#summaryValue').textContent = `${state.targetFps} FPS`;
});
function chooseInterpolation(method) {
  state.interpolation = method;
  selectOption('[data-interpolation]', $(`[data-interpolation="${method}"]`));
  $('#interpolationDescription').textContent = method === 'rife' ? 'RIFE 使用显卡生成中间帧' : 'CPU 运动估计 · 生成中间帧';
  estimateSpace();
}
$$('[data-interpolation]').forEach(button => button.onclick = () => chooseInterpolation(button.dataset.interpolation));
bindOptions('[data-preview]', ({ preview }) => {
  state.preview = preview === 'sample';
  show('#sampleControls', state.preview);
});
bindOptions('[data-preview-seconds]', ({ previewSeconds }) => { state.previewSeconds = Number(previewSeconds); });
bindOptions('[data-look]', ({ look }) => {
  state.look = look;
  $('#lookName').textContent = lookNames[look];
});
$('#previewStart').oninput = estimateSpace;
$('#useCurrentTime').onclick = () => { if (!state.file || $('#sourceVideo').getAttribute('src') !== state.objectUrl) { toast('请先选择并播放原片'); return; } $('#previewStart').value = Math.max(0, $('#sourceVideo').currentTime).toFixed(1); estimateSpace(); };
function setStrength(value) {
  state.strength = value / 100;
  $('#strength').value = value;
  $('#strengthValue').textContent = value + '%';
  $('#strength').style.setProperty('--amount', value + '%');
}
$('#strength').oninput = event => setStrength(event.target.value);
$('#resetSettings').onclick = () => {
  if (state.mode === 'frames') {
    $('[data-frame-output="60"]').click();
  } else if (state.mode === 'enhance') {
    $('[data-engine="standard"]').click();
    $('[data-resolution="1440"]').click();
    $('[data-look="natural"]').click();
    setStrength(45);
    if (!state.denoise) $('#denoiseSwitch').click();
  } else {
    chooseInterpolation(state.health.rife ? 'rife' : 'cpu');
    $('[data-target-fps="60"]').click();
  }
  $('#previewStart').value = '0';
  $('[data-preview-seconds="5"]').click();
  $('[data-preview="full"]').click();
  toast('已恢复当前工具的默认设置');
};
$('#denoiseSwitch').onclick = () => { state.denoise = !state.denoise; $('#denoiseSwitch').classList.toggle('on', state.denoise); $('#denoiseSwitch').setAttribute('aria-checked', String(state.denoise)); };
function switchPreview(enhanced) {
  comparison.close();
  if (!state.result?.job) return;
  const job = state.result.job;
  const offset = job.options.preview ? job.options.preview_start : 0;
  const wasOriginal = $('#sourceVideo').getAttribute('src') === state.objectUrl;
  let currentTime = $('#sourceVideo').currentTime;
  if (enhanced && wasOriginal) currentTime = Math.max(0, currentTime - offset);
  if (!enhanced && !wasOriginal) currentTime += offset;
  $('#sourceVideo').src = enhanced ? state.result.job.result.url : state.objectUrl;
  $('#sourceVideo').addEventListener('loadedmetadata', () => { $('#sourceVideo').currentTime = Math.min(currentTime, $('#sourceVideo').duration || 0); }, { once: true });
  $('#videoBadge').textContent = enhanced ? resultNames[state.result.type] : '原始视频';
  $('#previewOriginal').classList.toggle('selected', !enhanced); $('#previewResult').classList.toggle('selected', enhanced);
  $('#sourceVideo').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' });
}
$('#previewOriginal').onclick = () => switchPreview(false); $('#previewResult').onclick = () => switchPreview(true);
// Use the output timeline as the clock, including for clips and frame stepping.
const comparison = (() => {
  const original = $('#beforeVideo'), result = $('#afterVideo');
  const slider = $('#compareTime'), play = $('#comparePlay'), toggle = $('#compareBtn');
  const controls = $('#compareControls'), note = $('#compareNote');
  let offset = 0, fps = 30, length = 0, frame = 0, active = false, playing = false;
  let revision = 0;

  function display(time) {
    slider.value = time;
    $('#comparePosition').textContent = time.toFixed(2) + ' s';
  }
  function seek(time) {
    const target = Math.min(Math.max(0, length - .001), Math.max(0, time));
    result.currentTime = target;
    original.currentTime = Math.min(original.duration, offset + target);
    display(target);
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(frame);
    original.pause();
    result.pause();
    play.textContent = '播放';
    if (active && !controls.hidden) {
      original.currentTime = Math.min(original.duration, offset + result.currentTime);
      display(result.currentTime);
    }
  }
  function tick() {
    if (!playing) return;
    const time = result.currentTime;
    if (result.ended || time >= length) { pause(); return; }
    const target = offset + time;
    if (!original.seeking && Math.abs(original.currentTime - target) > .06) original.currentTime = target;
    display(time);
    frame = requestAnimationFrame(tick);
  }
  play.onclick = async () => {
    if (playing) { pause(); return; }
    if (result.ended || result.currentTime >= length - .001) seek(0);
    const request = revision;
    playing = true;
    play.textContent = '暂停';
    try {
      await Promise.all([original.play(), result.play()]);
      if (request === revision && playing) tick();
    } catch {
      if (request !== revision || !playing) return;
      pause();
      note.textContent = '浏览器无法同时播放两段视频，可拖动时间轴或逐帧查看。';
    }
  };
  function step(direction) {
    pause();
    const last = Math.max(0, Math.ceil(length * fps - .01) - 1);
    const current = Math.min(last, Math.floor(result.currentTime * fps + .001));
    seek(Math.min(last, Math.max(0, current + direction)) / fps);
  }
  $('#previousFrame').onclick = () => step(-1);
  $('#nextFrame').onclick = () => step(1);
  slider.oninput = () => {
    const target = Number(slider.value);
    pause();
    seek(target);
  };
  $('#compareRange').oninput = event => {
    $('#compareBeforeWrap').style.clipPath = `inset(0 ${100 - event.target.value}% 0 0)`;
    $('#compareDivider').style.left = event.target.value + '%';
  };
  function release() {
    active = false;
    ++revision;
    pause();
    for (const video of [original, result]) {
      video.onloadedmetadata = video.onerror = null;
      if (video.hasAttribute('src')) {
        video.removeAttribute('src');
        video.load();
      }
    }
  }
  function close() {
    release();
    show('#comparison', false);
    toggle.classList.remove('selected');
    toggle.setAttribute('aria-expanded', 'false');
  }
  function fallback(job) {
    if (!active) return;
    release();
    controls.hidden = true;
    original.hidden = result.hidden = true;
    $('#compareBefore').src = job.options.preview ? '/api/jobs/' + job.id + '/before' : '/api/sources/' + job.source_id + '/poster';
    $('#compareAfter').src = job.result.poster;
    $('#compareBefore').hidden = $('#compareAfter').hidden = false;
    note.textContent = '浏览器无法解码其中一段视频，已切换为静帧对比。';
  }
  function open(job) {
    const source = $('#sourceVideo');
    source.pause();
    offset = job.options.preview ? job.options.preview_start : 0;
    fps = job.result.fps || 30;
    const start = source.currentTime - (source.getAttribute('src') === state.objectUrl ? offset : 0);
    show('#comparison', true);
    toggle.classList.add('selected');
    toggle.setAttribute('aria-expanded', 'true');
    $('#compareBefore').hidden = $('#compareAfter').hidden = true;
    original.hidden = result.hidden = false;
    $('#afterLabel').textContent = resultNames[state.result.type];
    controls.hidden = true;
    active = true;
    note.textContent = '正在加载对比视频…';
    const ready = () => {
      if (!active || !original.readyState || !result.readyState || !controls.hidden) return;
      length = Math.min(result.duration, original.duration - offset);
      if (!(length > 0 && Number.isFinite(length)) || !original.videoWidth || !result.videoWidth) return fallback(job);
      controls.hidden = false;
      slider.max = length;
      seek(start >= length ? 0 : start);
      note.textContent = `左右拖动分隔线对比画面。按输出帧率 ${formatFps(fps)} FPS 步进，静音播放。`;
    };
    original.onloadedmetadata = result.onloadedmetadata = ready;
    original.onerror = result.onerror = () => fallback(job);
    original.src = state.objectUrl;
    result.src = job.result.url;
    reveal('#comparison');
  }
  toggle.onclick = () => {
    if (!$('#comparison').hidden) close();
    else if (state.result?.job) open(state.result.job);
  };
  document.addEventListener('visibilitychange', () => { if (document.hidden && playing) pause(); });
  $('#sourceVideo').addEventListener('play', () => { if (playing) pause(); });
  return { close };
})();
$('#prepareFull').onclick = () => {
  if (!state.result?.job || state.busy) return;
  const job = state.result.job;
  if (job.options.engine === 'export') $(`[data-frame-output="${job.options.target_fps}"]`).click();
  else setMode(job.options.engine === 'interpolate' ? 'interpolate' : 'enhance');
  $('[data-preview="full"]').click();
  $('#processBtn').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' });
  toast('已切换到完整视频，请检查设置后开始');
};
$('#disguiseResult').onclick = async () => {
  if (!state.result?.job) return;
  const job = state.result.job;
  try {
    $('#disguiseResult').disabled = true;
    const response = await fetch(job.result.url); if (!response.ok) throw new Error('处理后的视频读取失败');
    const blob = await response.blob();
    const file = new File([blob], baseName(job.name) + (job.options.engine === 'interpolate' ? '_补帧.mp4' : '_增强.mp4'), { type: 'video/mp4' });
    await selectFile(file);
    $('[data-preview="full"]').click();
    $(`[data-frame-output="${job.result.fps >= 59.9 ? 60 : 30}"]`).click();
    toast('已带入高帧导出，请确认输出帧率');
  } catch (failure) { error(failure.message); }
  finally { $('#disguiseResult').disabled = false; }
};
$$('[data-help]').forEach(button => button.onclick = () => $('#helpDialog').showModal());
$('#closeHelp').onclick = $('#helpDone').onclick = () => $('#helpDialog').close();
$('#helpDialog').onclick = event => { if (event.target === $('#helpDialog')) { const r = event.target.getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) event.target.close(); } };
if (location.hash === '#history') location.replace('/history.html');
setMode('frames');
$('#setupButton').onclick = () => { $('#setupDialog').showModal(); checkHealth(); };
$('#closeSetup').onclick = () => $('#setupDialog').close();
$('#checkSetup').onclick = () => checkHealth();
async function checkHealth() {
 try {
  const data = await api('/api/health');
  state.health = data; $('#aiEngineBtn').disabled = !data.ai;
  $('#rifeBtn').disabled = !data.rife; $('#rifeStatus').textContent = data.rife ? 'GPU 引擎就绪' : 'GPU 引擎未安装';
  if (!data.rife && state.interpolation === 'rife') chooseInterpolation('cpu');
  if (!data.ai && state.engine === 'ai') $('[data-engine="standard"]').click();
  $('#connection').classList.remove('offline');
  $('#connection>span').textContent = data.ai ? '本机 AI 已就绪' : data.ffmpeg ? '本机引擎已就绪' : '浏览器本地模式';
  $('#aiEngineBtn').title = data.ai ? 'Real-ESRGAN · 使用本机 GPU' : '运行 python setup_ai.py 安装 AI 引擎后重启服务';
  $('#setupService').textContent = '已连接';
  $('#setupFfmpeg').textContent = data.ffmpeg ? '已检测到' : '未检测到';
  $('#setupAi').textContent = data.ai ? '已检测到' : '未安装';
  $('#setupRife').textContent = data.rife ? '已检测到' : '未安装';
  estimateSpace();
 } catch {
  state.health = { ai: false, ffmpeg: false, rife: false };
  $('#connection').classList.add('offline'); $('#connection>span').textContent = '本机服务未连接';
  $('#aiEngineBtn').disabled = true; $('#rifeBtn').disabled = true; $('#rifeStatus').textContent = '本机服务未连接'; chooseInterpolation('cpu');
  $('#setupService').textContent = '未连接';
  for (const selector of ['#setupFfmpeg', '#setupAi', '#setupRife']) $(selector).textContent = '无法检查';
 }
}
checkHealth();
window.addEventListener('beforeunload', event => { if (state.busy) { event.preventDefault(); event.returnValue = ''; } });
