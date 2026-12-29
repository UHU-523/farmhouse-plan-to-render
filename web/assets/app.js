/* 农房平面图转效果图 · 前端逻辑（无第三方框架） */
const $ = (id) => document.getElementById(id);

const state = {
  health: null,
  file: null,
  fileName: '',
  analysis: null,
  analysisToken: 0,
  objectUrl: null,
  style: null,
  view: 'southeast',
  quality: 'standard',
  originalStyle: null,
  styleTouched: false,
  rendering: false,
  jobId: null,
  renderStartedAt: 0,
  elapsedTimer: null,
  results: [],
  currentResult: null,
  sampleLoading: false,
  autoRenderStarted: false,
};

const els = {
  styleGrid: $('styleGrid'),
  viewGrid: $('viewGrid'),
  qualitySeg: $('qualitySeg'),
  qualityHint: $('qualityHint'),
  fileInput: $('fileInput'),
  dropzone: $('dropzone'),
  fileLabel: $('fileLabel'),
  sampleBtn: $('sampleBtn'),
  loadSampleHero: $('loadSampleHero'),
  summary: $('summary'),
  originalStyleNote: $('originalStyleNote'),
  stageMeta: $('stageMeta'),
  blenderPill: $('blenderPill'),
  blenderPillText: $('blenderPillText'),
  renderBtn: $('renderBtn'),
  renderBtnTop: $('renderBtnTop'),
  renderHint: $('renderHint'),
  keepFurniture: $('keepFurniture'),
  exportGlb: $('exportGlb'),
  tabResult: $('tabResult'),
  tabPlan: $('tabPlan'),
  stageResult: $('stageResult'),
  stagePlan: $('stagePlan'),
  emptyState: $('emptyState'),
  progressState: $('progressState'),
  resultState: $('resultState'),
  errorState: $('errorState'),
  progressTitle: $('progressTitle'),
  progressDetail: $('progressDetail'),
  progressSteps: $('progressSteps'),
  progressElapsed: $('progressElapsed'),
  resultImg: $('resultImg'),
  resultBadges: $('resultBadges'),
  downloadPng: $('downloadPng'),
  downloadGlb: $('downloadGlb'),
  errorText: $('errorText'),
  retryBtn: $('retryBtn'),
  planPreview: $('planPreview'),
  planEmpty: $('planEmpty'),
  historySection: $('historySection'),
  historyStrip: $('historyStrip'),
  historyCount: $('historyCount'),
  helpBtn: $('helpBtn'),
  helpDialog: $('helpDialog'),
  helpClose: $('helpClose'),
  toast: $('toast'),
  engineNote: $('engineNote'),
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const VIEW_ORDER = ['southeast', 'aerial', 'south', 'west', 'southwest'];

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return '';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${String(minutes).padStart(2, '0')}:${String(rest).padStart(2, '0')}`;
}

function formatMeters(value) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? `${number.toFixed(1)} m` : '—';
}

function showToast(message, kind = 'info') {
  els.toast.textContent = message;
  els.toast.classList.toggle('is-error', kind === 'error');
  els.toast.hidden = false;
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => { els.toast.hidden = true; }, 4200);
}

function makeBadge(text) {
  const badge = document.createElement('span');
  badge.className = 'badge';
  badge.textContent = text;
  return badge;
}

function setBlenderPill(kind, text) {
  els.blenderPill.classList.remove('is-checking', 'is-ready', 'is-missing');
  els.blenderPill.classList.add(`is-${kind}`);
  els.blenderPillText.textContent = text;
}

/* ---------- 启动 ---------- */
async function loadHealth() {
  setBlenderPill('checking', '检测 Blender…');
  try {
    const response = await fetch('/api/health', { cache: 'no-store' });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    state.health = payload;
    if (!payload.styles?.some((item) => item.key === state.style)) {
      state.style = payload.styles?.[0]?.key || 'xinjie';
    }
    if (payload.views?.some((item) => item.key === state.view)) {
      // keep default
    } else {
      state.view = VIEW_ORDER.find((key) => payload.views?.some((item) => item.key === key)) || payload.views?.[0]?.key || 'southeast';
    }
    if (payload.qualities?.some((item) => item.key === payload.default_quality)) {
      state.quality = payload.default_quality;
    } else {
      state.quality = payload.qualities?.[0]?.key || 'standard';
    }
    renderStyleOptions();
    renderViewOptions();
    renderQualityOptions();
    updateBlenderUI();
    updateRenderAvailability();
    if (payload.blender?.found) {
      els.engineNote.textContent = 'Blender Cycles · 本地渲染';
      els.engineNote.title = payload.blender.path || '';
    }
    if (!payload.blender?.found) {
      showToast('未检测到 Blender，暂时无法渲染。请查看使用说明或 config.json。', 'error');
    }
    if (new URLSearchParams(location.search).get('sample') === '1') {
      loadSampleFile();
    }
  } catch (error) {
    state.health = null;
    setBlenderPill('missing', '服务未连接');
    els.renderHint.textContent = '无法连接本地服务，请确认 app.py 正在运行';
    els.renderHint.className = 'hint center is-error';
    showToast('无法连接本地服务：' + error.message, 'error');
  }
}

function updateBlenderUI() {
  const blender = state.health?.blender;
  if (health_unavailable()) {
    setBlenderPill('missing', '服务未连接');
    els.blenderPill.title = '请确认本地服务已启动';
    return;
  }
  if (blender?.found) {
    setBlenderPill('ready', 'Blender 已就绪');
    els.blenderPill.title = blender.path || 'Blender';
  } else {
    setBlenderPill('missing', '未检测到 Blender');
    els.blenderPill.title = blender?.error || '请安装 Blender 4.4+ / 5.x';
  }
}

function health_unavailable() {
  return !state.health;
}

/* ---------- 选项渲染 ---------- */
function renderStyleOptions() {
  els.styleGrid.replaceChildren();
  for (const style of state.health?.styles || []) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'style-option';
    button.dataset.style = style.key;
    button.title = style.label;
    button.setAttribute('aria-pressed', 'false');

    const swatch = document.createElement('span');
    swatch.className = 'style-swatch';
    swatch.style.setProperty('--swatch-wall', style.wall || '#eee');
    swatch.style.setProperty('--swatch-roof', style.roof || '#333');
    swatch.setAttribute('aria-hidden', 'true');

    const copy = document.createElement('span');
    copy.className = 'style-copy';
    const name = document.createElement('span');
    name.className = 'style-name';
    name.textContent = style.label;
    const badge = document.createElement('span');
    badge.className = 'style-badge';
    badge.textContent = '原图';
    badge.hidden = true;
    copy.append(name, badge);
    button.append(swatch, copy);
    button.addEventListener('click', () => {
      state.style = style.key;
      state.styleTouched = true;
      updateStyleButtons();
      updateRenderAvailability();
    });
    els.styleGrid.append(button);
  }
  updateStyleButtons();
}

function updateStyleButtons() {
  for (const button of els.styleGrid.querySelectorAll('.style-option')) {
    const active = button.dataset.style === state.style;
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
    const badge = button.querySelector('.style-badge');
    if (badge) badge.hidden = button.dataset.style !== state.originalStyle;
  }
  const original = state.originalStyle
    ? state.health?.styles?.find((item) => item.key === state.originalStyle)
    : null;
  els.originalStyleNote.textContent = original ? `原图：${original.label}` : '';
}

function renderViewOptions() {
  els.viewGrid.replaceChildren();
  for (const view of state.health?.views || []) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'view-option';
    button.dataset.view = view.key;
    button.textContent = view.label;
    button.setAttribute('aria-pressed', 'false');
    button.addEventListener('click', () => {
      state.view = view.key;
      updateViewButtons();
    });
    els.viewGrid.append(button);
  }
  updateViewButtons();
}

function updateViewButtons() {
  for (const button of els.viewGrid.querySelectorAll('.view-option')) {
    button.setAttribute('aria-pressed', button.dataset.view === state.view ? 'true' : 'false');
  }
}

function renderQualityOptions() {
  els.qualitySeg.replaceChildren();
  for (const quality of state.health?.qualities || []) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'seg-btn';
    button.dataset.quality = quality.key;
    button.title = `${quality.width}×${quality.height} · ${quality.samples} 采样`;
    button.setAttribute('aria-pressed', 'false');
    const title = document.createElement('b');
    title.textContent = quality.label;
    const meta = document.createElement('small');
    meta.textContent = `${quality.width}×${quality.height}`;
    button.append(title, meta);
    button.addEventListener('click', () => {
      state.quality = quality.key;
      updateQualityUI();
    });
    els.qualitySeg.append(button);
  }
  updateQualityUI();
}

function updateQualityUI() {
  for (const button of els.qualitySeg.querySelectorAll('.seg-btn')) {
    button.setAttribute('aria-pressed', button.dataset.quality === state.quality ? 'true' : 'false');
  }
  const quality = state.health?.qualities?.find((item) => item.key === state.quality);
  els.qualityHint.textContent = quality
    ? `${quality.hint} · ${quality.width}×${quality.height} · ${quality.samples} 采样`
    : '';
}

/* ---------- 上传与分析 ---------- */
function onFilePicked(file) {
  if (!file) return;
  if (state.rendering) {
    showToast('当前正在渲染，请等待完成后再切换图纸。', 'error');
    return;
  }
  const looksPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name || '');
  if (!looksPdf) {
    showToast('请选择 PDF 格式的平面图。', 'error');
    return;
  }
  const maxBytes = (state.health?.max_upload_mb || 512) * 1024 * 1024;
  if (file.size > maxBytes) {
    showToast(`文件超过 ${state.health?.max_upload_mb || 512} MiB 上限。`, 'error');
    return;
  }

  if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  state.objectUrl = URL.createObjectURL(file);
  state.file = file;
  state.fileName = file.name || 'plan.pdf';
  state.analysis = null;
  state.originalStyle = null;
  state.styleTouched = false;
  state.style = null;
  state.currentResult = null;
  state.autoRenderStarted = false;
  state.analysisToken += 1;
  const token = state.analysisToken;

  els.fileLabel.textContent = `${state.fileName} · ${formatBytes(file.size)}`;
  els.fileLabel.classList.add('is-set');
  els.planPreview.src = state.objectUrl;
  els.planPreview.hidden = false;
  els.planEmpty.hidden = true;
  els.stageMeta.textContent = `${state.fileName} · 正在分析…`;
  setSummaryLoading();
  setRenderState('empty');
  updateStyleButtons();
  updateHistorySelection();
  switchTab('plan');
  updateProgressReset();
  analyzeFile(file, token);
  updateRenderAvailability();
}

async function analyzeFile(file, token) {
  const form = new FormData();
  form.append('file', file);
  try {
    const response = await fetch('/api/analyze', { method: 'POST', body: form });
    const payload = await response.json().catch(() => ({}));
    if (token !== state.analysisToken || file !== state.file) return;
    if (!response.ok || !payload.summary) throw new Error(payload.error || '图纸分析失败');
    state.analysis = payload.summary;
    state.originalStyle = payload.summary.original_style || null;
    if (!state.styleTouched || !state.style) {
      const available = state.health?.styles?.some((item) => item.key === state.originalStyle);
      state.style = available ? state.originalStyle : (state.health?.styles?.[0]?.key || 'xinjie');
    }
    renderSummary();
    updateStyleButtons();
    els.stageMeta.textContent = `${state.fileName} · ${payload.summary.floors || 0} 层 · ${payload.summary.original_style_label || ''}`;
    updateRenderAvailability();
    if (new URLSearchParams(location.search).get('render') === '1' && !state.autoRenderStarted) {
      state.autoRenderStarted = true;
      window.setTimeout(startRender, 350);
    }
  } catch (error) {
    if (token !== state.analysisToken || file !== state.file) return;
    state.analysis = null;
    renderSummaryError(error.message || '图纸分析失败');
    els.stageMeta.textContent = `${state.fileName} · 分析失败`;
    updateRenderAvailability();
    showToast(error.message || '图纸分析失败', 'error');
  }
}

function setSummaryLoading() {
  els.summary.hidden = false;
  els.summary.replaceChildren();
  const loading = document.createElement('div');
  loading.className = 'summary-loading';
  loading.textContent = '正在分析图纸：层数、院落、房间与内嵌模型…';
  els.summary.append(loading);
}

function renderSummaryError(message) {
  els.summary.hidden = false;
  els.summary.replaceChildren();
  const error = document.createElement('div');
  error.className = 'summary-error';
  error.textContent = message;
  els.summary.append(error);
}

function renderSummary() {
  const summary = state.analysis;
  if (!summary) return;
  els.summary.hidden = false;
  els.summary.replaceChildren();

  const head = document.createElement('div');
  head.className = 'summary-head';
  const title = document.createElement('span');
  title.textContent = '图纸识别结果';
  const mode = document.createElement('span');
  mode.className = 'summary-mode' + (summary.measured_exact ? '' : ' is-legacy');
  mode.textContent = summary.measured_exact ? '实测模型' : '简化几何';
  head.append(title, mode);

  const grid = document.createElement('div');
  grid.className = 'summary-grid';
  const cells = [
    ['层数', summary.floors ? `${summary.floors} 层` : '—'],
    ['房间', summary.room_count ? `${summary.room_count} 间` : '—'],
    ['院落', `${formatMeters(summary.site?.width_m)} × ${formatMeters(summary.site?.depth_m)}`],
    ['建筑', `${formatMeters(summary.building?.width_m)} × ${formatMeters(summary.building?.depth_m)}`],
  ];
  for (const [label, value] of cells) {
    const cell = document.createElement('div');
    cell.className = 'summary-cell';
    const strong = document.createElement('b');
    strong.textContent = value;
    const span = document.createElement('span');
    span.textContent = label;
    cell.append(strong, span);
    grid.append(cell);
  }
  els.summary.append(head, grid);

  const warnings = [];
  if (!summary.measured_exact) {
    warnings.push('未检测到完整内嵌模型，将按图纸图形推断的简化几何渲染，细节可能不完整。');
  }
  for (const warning of summary.warnings || []) {
    if (warning && warnings.length < 3) warnings.push(String(warning));
  }
  for (const warning of warnings.slice(0, 2)) {
    const row = document.createElement('div');
    row.className = 'summary-warning';
    row.textContent = `! ${warning}`;
    els.summary.append(row);
  }
}

/* ---------- 选项卡与舞台状态 ---------- */
function switchTab(name) {
  const resultActive = name === 'result';
  els.tabResult.classList.toggle('is-active', resultActive);
  els.tabPlan.classList.toggle('is-active', !resultActive);
  els.tabResult.setAttribute('aria-selected', resultActive ? 'true' : 'false');
  els.tabPlan.setAttribute('aria-selected', resultActive ? 'false' : 'true');
  els.stageResult.hidden = !resultActive;
  els.stagePlan.hidden = resultActive;
}

function setRenderState(name) {
  els.emptyState.hidden = name !== 'empty';
  els.progressState.hidden = name !== 'progress';
  els.resultState.hidden = name !== 'result';
  els.errorState.hidden = name !== 'error';
}

function updateProgressReset() {
  for (const step of els.progressSteps.children) step.dataset.state = '';
  els.progressElapsed.textContent = '';
  els.progressTitle.textContent = '正在解析图纸并构建场景…';
  els.progressDetail.textContent = '读取墙面、门窗、院落与屋顶几何';
}

function updateProgressSteps(activeStep, failed = false) {
  const order = ['parse', 'scene', 'render', 'done'];
  const activeIndex = order.indexOf(activeStep);
  for (const step of els.progressSteps.children) {
    const index = order.indexOf(step.dataset.step);
    if (failed && index === activeIndex) {
      step.dataset.state = 'failed';
    } else if (index < activeIndex) {
      step.dataset.state = 'done';
    } else if (index === activeIndex) {
      step.dataset.state = 'active';
    } else {
      step.dataset.state = '';
    }
  }
}

function updateProgressAllDone() {
  for (const step of els.progressSteps.children) step.dataset.state = 'done';
}

function startElapsedTimer() {
  stopElapsedTimer();
  state.renderStartedAt = Date.now();
  els.progressElapsed.textContent = '已用 00:00';
  state.elapsedTimer = window.setInterval(() => {
    if (!state.rendering) return;
    const seconds = (Date.now() - state.renderStartedAt) / 1000;
    els.progressElapsed.textContent = `已用 ${formatDuration(seconds)}`;
  }, 1000);
}

function stopElapsedTimer() {
  if (state.elapsedTimer) {
    window.clearInterval(state.elapsedTimer);
    state.elapsedTimer = null;
  }
}

function setProgressElapsed(seconds) {
  els.progressElapsed.textContent = `已用 ${formatDuration(seconds)}`;
}

/* ---------- 生成流程 ---------- */
function updateRenderAvailability() {
  const blenderReady = Boolean(state.health?.blender?.found);
  const ready = Boolean(state.file && state.analysis && blenderReady && !state.rendering);
  els.renderBtn.disabled = !ready;
  els.renderBtn.textContent = state.rendering ? '渲染中…' : '生成效果图';
  if (els.renderBtnTop) {
    els.renderBtnTop.disabled = !ready;
    els.renderBtnTop.textContent = state.rendering ? '渲染中…' : '生成效果图';
  }
  let hint = '上传图纸后即可开始';
  let kind = '';
  if (!state.health) {
    hint = '无法连接本地服务，请确认 app.py 正在运行';
    kind = 'is-error';
  } else if (!blenderReady) {
    hint = '未检测到 Blender：请安装 Blender 4.4+ / 5.x，或在 config.json 设置 blender_exe 后重启。';
    kind = 'is-error';
  } else if (state.rendering) {
    hint = 'Blender Cycles 正在渲染，请稍候…';
  } else if (!state.file) {
    hint = '上传图纸后即可开始';
  } else if (!state.analysis) {
    hint = state.file ? '正在分析图纸…' : '上传图纸后即可开始';
  } else {
    hint = '全部在本机完成；耗时取决于显卡与 CPU。';
  }
  els.renderHint.textContent = hint;
  els.renderHint.className = 'hint center' + (kind ? ` ${kind}` : '');
}

function setRenderingUI(active) {
  els.fileInput.disabled = active;
  $('batchViews').disabled = active;
  $('sheetDownload').disabled = active;
  els.keepFurniture.disabled = active;
  els.exportGlb.disabled = active;
  els.dropzone.classList.toggle('is-busy', active);
  els.dropzone.setAttribute('aria-disabled', active ? 'true' : 'false');
  for (const button of els.styleGrid.querySelectorAll('button')) button.disabled = active;
  for (const button of els.viewGrid.querySelectorAll('button')) button.disabled = active;
  for (const button of els.qualitySeg.querySelectorAll('button')) button.disabled = active;
  els.sampleBtn.disabled = active || state.sampleLoading;
  els.loadSampleHero.disabled = active || state.sampleLoading;
}

// Keep the service queue at one job per browser. Every view shares the original PDF.
let series = null;
let lastSheet = [];
function nextView() {
  const view = series.views[series.done.length];
  const step = series.done.length + 1;
  $('batchProgress').textContent = series.views.length > 1
    ? '第 ' + step + ' / ' + series.views.length + ' 张 · ' +
      (state.health.views.find(v => v.key === view)?.label || view) : '';
  $('batchStop').hidden = step >= series.views.length;
  $('batchStop').disabled = false;
  $('batchStop').textContent = '完成这张后停止';
  submitView(view);
}

function saveSeries() {
  if (series?.done.length >= 2) {
    lastSheet = series.done.slice();
    $('sheetDownload').hidden = false;
    $('sheetDownload').textContent = '下载本组对照图 · ' + lastSheet.length + ' 张';
  }
  series = null;
}

async function downloadSheet() {
  const items = lastSheet.slice();
  if (!items.length || state.rendering) return;
  const button = $('sheetDownload');
  button.disabled = true;
  try {
    const out = document.createElement('canvas');
    const w = 880, h = 550, gap = 22;
    out.width = 2*w + 3*gap;
    out.height = 108 + (h+78)*Math.ceil(items.length/2);
    const c = out.getContext('2d');
    c.fillStyle = '#f4f3ed';
    c.fillRect(0,0,out.width,out.height);
    c.fillStyle = '#153d33';
    c.font = '600 38px "Microsoft YaHei", sans-serif';
    c.fillText('农房视角对照   /   ' + (items[0].meta.style_label || items[0].meta.style), gap, 67);
    for (const [i,item] of items.entries()) {
      const img = new Image();
      img.src = item.url;
      await img.decode();
      const x = gap + (w+gap)*(i%2), y = 108 + Math.floor(i/2)*(h+78);
      c.drawImage(img,x,y,w,h);
      c.font = '500 25px "Microsoft YaHei", sans-serif';
      c.fillText('0' + (i+1) + '    ' + (item.meta.view_label || item.meta.view),x,y+h+38);
    }
    if (items.length % 2) {
      const x = w + 2*gap, y = out.height-h-78;
      c.fillStyle = '#163d35';
      c.fillRect(x,y,w,h);
      c.fillStyle = '#f4f3ed';
      c.font = '600 38px "Microsoft YaHei", sans-serif';
      c.fillText('同一方案  /  ' + items.length + ' 个机位', x+48,y+245);
      c.font = '24px sans-serif';
      c.fillText('FARMHOUSE    •    BLENDER CYCLES    /    概念效果示意',x+48,y+305);
    }
    const blob = await new Promise(resolve => out.toBlob(resolve,'image/png'));
    if (!blob) throw new Error();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = safeBaseName(items[0].downloadPng.replace(/\.png$/, '')) + '-视角对照.png';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
  } catch {
    showToast('对照图合成失败，请检查各张 PNG 是否仍可下载。','error');
  } finally {
    button.disabled = state.rendering;
  }
}

function startRender() {
  if (state.rendering || !state.file || !state.analysis) return;
  if (!state.health?.blender?.found) {
    showToast(state.health?.blender?.error || '未检测到 Blender，无法渲染。', 'error');
    return;
  }
  const views = [state.view];
  if ($('batchViews').checked) {
    views.push(...VIEW_ORDER.filter(key => key !== state.view && state.health.views.some(v => v.key === key)));
  }
  series = {views,done:[],stop:false};
  lastSheet = [];
  $('sheetDownload').hidden = true;
  nextView();
}

async function submitView(view) {
  state.rendering = true;
  state.jobId = null;
  state.currentResult = null;
  state.autoRenderStarted = true;
  setRenderingUI(true);
  updateRenderAvailability();
  setRenderState('progress');
  switchTab('result');
  updateProgressReset();
  updateProgressSteps('parse');
  els.progressTitle.textContent = '正在解析图纸并构建场景…';
  els.progressDetail.textContent = '读数、建模并转换坐标到 Blender 场景';
  startElapsedTimer();

  const form = new FormData();
  form.append('file', state.file, state.fileName);
  form.append('style', state.style);
  form.append('view', view);
  form.append('quality', state.quality);
  form.append('remove_furniture', els.keepFurniture.checked ? '0' : '1');
  form.append('export_glb', els.exportGlb.checked && !series.done.length ? '1' : '0');

  try {
    const response = await fetch('/api/render', { method: 'POST', body: form });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || !payload.job_id) throw new Error(payload.error || '提交渲染任务失败');
    state.jobId = payload.job_id;
    updateProgressSteps('render');
    els.progressTitle.textContent = 'Blender Cycles 渲染中…';
    els.progressDetail.textContent = '正在计算建筑、材质、天空与阴影';
    pollJob(payload.job_id);
  } catch (error) {
    failRender(error.message || '提交渲染任务失败');
  }
}

async function pollJob(jobId) {
  let failures = 0;
  while (state.rendering && state.jobId === jobId) {
    await sleep(1500);
    if (!state.rendering || state.jobId !== jobId) return;
    let payload;
    try {
      const response = await fetch(`/api/render/status/${jobId}`, { cache: 'no-store' });
      payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.error || `查询状态失败（HTTP ${response.status}）`);
      failures = 0;
    } catch (error) {
      failures += 1;
      if (failures >= 4) {
        failRender('无法获取渲染进度：' + (error.message || error));
        return;
      }
      els.progressDetail.textContent = '连接暂时中断，正在重试…';
      continue;
    }
    if (payload.elapsed_s != null) setProgressElapsed(payload.elapsed_s);
    if (payload.status === 'queued') {
      els.progressTitle.textContent = '等待 Blender 进程…';
      els.progressDetail.textContent = '任务已排队，马上开始渲染';
    } else if (payload.status === 'running') {
      els.progressTitle.textContent = 'Blender Cycles 渲染中…';
      els.progressDetail.textContent = '正在计算建筑、材质、天空与阴影';
    }
    if (payload.status === 'done') {
      completeRender(payload);
      return;
    }
    if (payload.status === 'failed') {
      failRender(payload.error || 'Blender 渲染失败。');
      return;
    }
  }
}

function safeBaseName(name) {
  const base = String(name || 'farmhouse').replace(/\.pdf$/i, '').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 48);
  return base || 'farmhouse';
}

function downloadName(item, extension) {
  const meta = item.meta || {};
  const base = safeBaseName(meta.file || state.fileName);
  return `${base}-${meta.style || 'style'}-${meta.view || 'view'}.${extension}`;
}

function completeRender(payload) {
  if (!state.rendering) return;
  if (state.jobId && payload.id && payload.id !== state.jobId) return;
  stopElapsedTimer();
  state.rendering = false;
  state.jobId = null;
  setRenderingUI(false);
  updateProgressAllDone();
  const elapsed = Number.isFinite(Number(payload.elapsed_s))
    ? Number(payload.elapsed_s)
    : (Date.now() - state.renderStartedAt) / 1000;
  const item = {
    id: payload.id,
    url: payload.url,
    glbUrl: payload.glb_url || null,
    meta: payload,
    elapsed,
  };
  item.downloadPng = downloadName(item, 'png');
  item.downloadGlb = downloadName(item, 'glb');
  state.currentResult = item;
  state.results = [item, ...state.results.filter((row) => row.id !== item.id)].slice(0, 12);
  updateHistory();
  series.done.push(item);
  if (!series.stop && series.done.length < series.views.length) {
    nextView();
    return;
  }
  const count = series.done.length;
  saveSeries();
  showResult(item);
  els.stageMeta.textContent = `${payload.file || state.fileName} · ${payload.style_label || ''} · ${payload.view_label || ''}`;
  updateRenderAvailability();
  showToast(count > 1 ? '已完成 ' + count + ' 张，点击生成记录下载单图或本组对照图。' : '效果图已生成，可下载 PNG' + (item.glbUrl ? ' 与 GLB 模型。' : '。'));
}

function failRender(message) {
  if (series?.done.length) message += ' 已完成的 ' + series.done.length + ' 张保留在生成记录中。重试将重新开始。';
  saveSeries();
  const hadJob = Boolean(state.jobId);
  stopElapsedTimer();
  state.rendering = false;
  state.jobId = null;
  setRenderingUI(false);
  updateProgressSteps(hadJob ? 'render' : 'parse', true);
  state.currentResult = null;
  updateHistorySelection();
  els.errorText.textContent = message || '渲染失败，请检查 Blender 与图纸后重试。';
  setRenderState('error');
  switchTab('result');
  updateRenderAvailability();
  if (!/渲染失败/.test(message || '')) showToast('渲染失败，请查看错误信息。', 'error');
}

function showResult(item) {
  const meta = item.meta || {};
  els.resultImg.src = item.url;
  els.resultImg.alt = `${meta.style_label || '建筑'} ${meta.view_label || ''} 效果图`;
  els.downloadPng.href = item.url;
  els.downloadPng.download = item.downloadPng || downloadName(item, 'png');
  if (item.glbUrl) {
    els.downloadGlb.hidden = false;
    els.downloadGlb.href = item.glbUrl;
    els.downloadGlb.download = item.downloadGlb || downloadName(item, 'glb');
  } else {
    els.downloadGlb.hidden = true;
    els.downloadGlb.removeAttribute('href');
  }
  els.resultBadges.replaceChildren();
  const badges = [];
  if (meta.file) badges.push(meta.file);
  if (meta.style_label) badges.push(meta.style_label);
  if (meta.view_label) badges.push(meta.view_label);
  if (meta.width && meta.height) badges.push(`${meta.width}×${meta.height}`);
  if (meta.quality_label) badges.push(`${meta.quality_label}档`);
  if (meta.samples) badges.push(`${meta.samples} 采样`);
  if (meta.mode === 'legacy') badges.push('简化几何');
  if (meta.style_fallback) badges.push('原图几何');
  badges.push(`${formatDuration(item.elapsed)}`);
  for (const text of badges) els.resultBadges.append(makeBadge(text));
  setRenderState('result');
  switchTab('result');
  state.currentResult = item;
  updateHistorySelection();
}

/* ---------- 生成记录 ---------- */
function updateHistory() {
  els.historySection.hidden = state.results.length === 0;
  els.historyCount.textContent = `${state.results.length} 张`;
  els.historyStrip.replaceChildren();
  for (const item of state.results) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'history-item';
    button.dataset.id = item.id;
    button.title = `${item.meta?.style_label || ''} · ${item.meta?.view_label || ''}`;
    const thumb = document.createElement('img');
    thumb.src = item.url;
    thumb.alt = button.title;
    thumb.loading = 'lazy';
    const caption = document.createElement('span');
    caption.textContent = `${item.meta?.style_label || '效果图'} · ${item.meta?.view_label || ''}`;
    button.append(thumb, caption);
    button.addEventListener('click', () => {
      if (state.rendering) return;
      state.currentResult = item;
      showResult(item);
      els.stageMeta.textContent = `${item.meta?.file || ''} · ${item.meta?.style_label || ''} · ${item.meta?.view_label || ''}`;
      updateHistorySelection();
    });
    els.historyStrip.append(button);
  }
  updateHistorySelection();
}

function updateHistorySelection() {
  for (const button of els.historyStrip.querySelectorAll('.history-item')) {
    button.classList.toggle('is-current', Boolean(state.currentResult && button.dataset.id === state.currentResult.id));
  }
}

/* ---------- 示例与帮助 ---------- */
async function loadSampleFile() {
  if (state.sampleLoading || state.rendering) return;
  state.sampleLoading = true;
  const original = els.sampleBtn.textContent;
  els.sampleBtn.textContent = '载入中…';
  els.sampleBtn.disabled = true;
  els.loadSampleHero.disabled = true;
  try {
    const response = await fetch('/api/sample', { cache: 'no-store' });
    if (!response.ok) throw new Error(`示例图纸不可用（HTTP ${response.status}）`);
    const blob = await response.blob();
    const file = new File([blob], '示例方案图集.pdf', { type: 'application/pdf' });
    onFilePicked(file);
  } catch (error) {
    showToast('示例图纸载入失败：' + (error.message || error), 'error');
  } finally {
    state.sampleLoading = false;
    els.sampleBtn.textContent = original;
    els.sampleBtn.disabled = false;
    els.loadSampleHero.disabled = false;
  }
}

function bindEvents() {
  els.dropzone.addEventListener('click', () => {
    if (!state.rendering) els.fileInput.click();
  });
  els.dropzone.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (!state.rendering) els.fileInput.click();
    }
  });
  els.dropzone.addEventListener('dragover', (event) => {
    event.preventDefault();
    if (!state.rendering) els.dropzone.classList.add('is-dragover');
  });
  els.dropzone.addEventListener('dragleave', () => els.dropzone.classList.remove('is-dragover'));
  els.dropzone.addEventListener('drop', (event) => {
    event.preventDefault();
    els.dropzone.classList.remove('is-dragover');
    if (state.rendering) return;
    const file = event.dataTransfer?.files?.[0];
    if (file) onFilePicked(file);
  });
  els.fileInput.addEventListener('change', () => {
    const file = els.fileInput.files?.[0];
    els.fileInput.value = '';
    if (file) onFilePicked(file);
  });
  els.sampleBtn.addEventListener('click', loadSampleFile);
  els.loadSampleHero.addEventListener('click', loadSampleFile);
  $('batchStop').addEventListener('click', () => {
    if (!series) return;
    series.stop = true;
    $('batchStop').disabled = true;
    $('batchStop').textContent = '将在本张结束后停止';
  });
  $('sheetDownload').addEventListener('click', downloadSheet);
  els.renderBtn.addEventListener('click', startRender);
  els.renderBtnTop.addEventListener('click', startRender);
  els.retryBtn.addEventListener('click', startRender);
  els.tabResult.addEventListener('click', () => switchTab('result'));
  els.tabPlan.addEventListener('click', () => switchTab('plan'));
  els.helpBtn.addEventListener('click', () => els.helpDialog.showModal());
  els.helpClose.addEventListener('click', () => els.helpDialog.close());
  els.helpDialog.addEventListener('click', (event) => {
    if (event.target === els.helpDialog) els.helpDialog.close();
  });
  window.addEventListener('beforeunload', () => {
    if (state.objectUrl) URL.revokeObjectURL(state.objectUrl);
  });
}

bindEvents();
loadHealth();
