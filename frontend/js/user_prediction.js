// ==================== 用户自定义多因素人口预测 ====================
// 调用后端 /api/user-predict 的多模型训练 / 指标覆盖预测 / 敏感度分析，
// 真正实现“改一个指标 → 看人口响应”的自定义预测体验。

const UP = API.USER_PREDICT;

// ---------------- 全局状态 ----------------
const state = {
  locations: [],
  targets: [],          // [{key,label}]
  indicatorDefs: [],    // [{key,label}]
  trainResult: null,    // /train 完整响应
  selectedModel: null,  // 当前展示的模型名
  overrides: {},        // {CBR: [逐年份绝对值], ...} 待应用的覆盖
  forecastResult: null, // /forecast 响应
  sensitivityResult: null,
  busy: false,
};

// 指标中文标签（与后端 _indicator_label 对齐）
const INDICATOR_LABELS = {
  CBR: '粗出生率 (‰)',
  CDR: '粗死亡率 (‰)',
  TFR: '总和生育率',
  LEx: '预期寿命 (岁)',
  IMR: '婴儿死亡率 (‰)',
  NetMigrations: '净迁移人数',
};

// ---------------- DOM 引用 ----------------
const $ = (id) => document.getElementById(id);
const els = {};

function cacheEls() {
  ['locationSelect','targetSelect','trainStart','trainEnd','forecastYears','extrapMethod','trainBtn',
   'trainStatus','modelCard','modelTableBody','mainArea','mainChart','currentModelBadge','importanceDiv',
   'adjustCard','indicatorPanel','applyOverridesBtn','resetOverridesBtn',
   'advancedCard','advancedToggle','futureTableWrap','applyTableBtn',
   'sensitivityIndicator','sensitivityBtn','sensitivityChart','sensitivityNote',
   'resultTableHead','resultTableBody','loadingOverlay'
  ].forEach(k => { els[k] = $(k); });
}

// ---------------- 工具 ----------------
function isPopulationTarget(targetKey) {
  return targetKey.includes('Population');
}
function fmtValue(v, targetKey) {
  if (v == null || isNaN(v)) return '-';
  if (isPopulationTarget(targetKey)) return Math.round(v).toLocaleString();
  return Number(v).toLocaleString(undefined, {maximumFractionDigits: 2});
}
function fmtIndicator(key, v) {
  if (v == null || isNaN(v)) return '-';
  return (key === 'NetMigrations') ? Math.round(v).toLocaleString() : Number(v).toFixed(2);
}
function r2Color(r2) {
  if (r2 == null || isNaN(r2)) return '#6c757d';
  if (r2 >= 0.9) return '#2ecc71';
  if (r2 >= 0.7) return '#f39c12';
  return '#e74c3c';
}
// r2 可能由后端以 null 返回（nan/inf 不可序列化时），需安全格式化
function r2Text(r2) {
  if (r2 == null) return '—';
  const n = Number(r2);
  return isNaN(n) ? '—' : n.toFixed(4);
}
async function apiPost(url, body) {
  const resp = await fetch(API.BASE + url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.detail || data.msg || `请求失败 (${resp.status})`);
  return data;
}
async function apiGet(url) {
  const resp = await fetch(API.BASE + url);
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.detail || data.msg || `请求失败 (${resp.status})`);
  return data;
}
function setBusy(b) {
  state.busy = b;
  if (els.loadingOverlay) els.loadingOverlay.style.display = b ? 'flex' : 'none';
  document.querySelectorAll('button').forEach(btn => btn.disabled = b);
}

// ==================== 初始化 ====================
async function init() {
  cacheEls();
  els.trainStart.value = 1950;
  els.trainEnd.value = 2020;
  els.forecastYears.value = 25;

  try {
    const [locResp, tgtResp] = await Promise.all([
      apiGet(UP.LOCATIONS), apiGet(UP.TARGETS),
    ]);
    state.locations = locResp.data.locations;
    state.targets = tgtResp.data.targets;
    state.indicatorDefs = tgtResp.data.indicators;

    // 默认把常见大区排在前面
    const priority = ['World','China','India','United States of America','Japan','Brazil'];
    state.locations.sort((a,b) => {
      const ai = priority.indexOf(a), bi = priority.indexOf(b);
      if (ai !== -1 && bi !== -1) return ai - bi;
      if (ai !== -1) return -1;
      if (bi !== -1) return 1;
      return a.localeCompare(b);
    });
    state.locations.forEach(l => {
      const o = document.createElement('option');
      o.value = l; o.textContent = l;
      if (l === 'World') o.selected = true;
      els.locationSelect.appendChild(o);
    });
    state.targets.forEach(t => {
      const o = document.createElement('option');
      o.value = t.key; o.textContent = t.label;
      els.targetSelect.appendChild(o);
    });
    state.indicatorDefs.forEach(d => {
      const o = document.createElement('option');
      o.value = d.key; o.textContent = d.label;
      els.sensitivityIndicator.appendChild(o);
    });
  } catch (e) {
    els.trainStatus.textContent = '⚠ 后端未连接：' + e.message;
    els.trainStatus.style.color = '#e74c3c';
  }
}

// ==================== 训练 ====================
async function doTrain() {
  if (state.busy) return;
  setBusy(true);
  els.trainStatus.textContent = '⏳ 正在训练 6 种模型…';
  els.trainStatus.style.color = '#2c7da0';
  try {
    const body = {
      location: els.locationSelect.value || 'World',
      target: els.targetSelect.value || 'TPopulation1July',
      train_start: parseInt(els.trainStart.value) || null,
      train_end: parseInt(els.trainEnd.value) || null,
      forecast_years: parseInt(els.forecastYears.value) || 25,
      extrap_method: els.extrapMethod.value,
    };
    const res = await apiPost(UP.TRAIN, body);
    state.trainResult = res.data;
    state.forecastResult = null;
    state.overrides = {};
    state.selectedModel = res.data.best_model;

    els.trainStatus.textContent = `✅ 训练完成：${res.data.location} · ${res.data.target_label} · ${res.data.models.length} 个模型 · 最佳=${res.data.models.find(m=>m.name===res.data.best_model).label}`;
    els.modelCard.style.display = 'block';
    els.mainArea.style.display = 'grid';
    els.adjustCard.style.display = 'block';
    els.advancedCard.style.display = 'block';
    renderModelTable();
    renderIndicatorPanel();
    renderFutureTable();
    renderMainChart();
    renderImportance();
    renderResultTable();
  } catch (e) {
    els.trainStatus.textContent = '❌ ' + e.message;
    els.trainStatus.style.color = '#e74c3c';
  } finally {
    setBusy(false);
  }
}

// ==================== 模型对比表 ====================
function renderModelTable() {
  const models = state.trainResult.models;
  els.modelTableBody.innerHTML = models.map(m => {
    const isBest = m.name === state.trainResult.best_model;
    const isSel = m.name === state.selectedModel;
    const r2Txt = r2Text(m.r2);
    return `<tr class="model-row${isSel ? ' selected' : ''}" data-model="${m.name}" style="cursor:pointer;">
      <td class="use-cell"><input type="radio" name="modelRadio" class="model-radio" value="${m.name}" ${isSel?'checked':''} title="选用此模型进行预测"></td>
      <td>${m.label}${isBest ? ' <span class="badge-best">最佳</span>' : ''}</td>
      <td><span style="color:${r2Color(m.r2)};font-weight:700;">${r2Txt}</span></td>
      <td>${fmtValue(m.mae, state.trainResult.target)}</td>
      <td>${fmtValue(m.rmse, state.trainResult.target)}</td>
      <td>${m.baseline_forecast ? fmtValue(m.baseline_forecast[m.baseline_forecast.length-1], state.trainResult.target) : '-'}</td>
    </tr>`;
  }).join('');
  document.querySelectorAll('.model-row').forEach(row => {
    row.addEventListener('click', (e) => {
      if (state.busy) return;
      // 忽略对按钮/链接等子元素的重复处理（radio 会冒泡到这里，统一由行处理）
      selectModel(row.dataset.model);
    });
  });
  renderCurrentModelBadge();
}

function selectModel(name) {
  if (!name || name === state.selectedModel) {
    // 即使相同也刷新一下展示，确保 radio 状态正确
    renderModelTable();
    return;
  }
  state.selectedModel = name;
  renderModelTable();
  renderMainChart();
  renderImportance();
  renderResultTable();
  // 若有覆盖，用新模型重新预测
  if (Object.keys(state.overrides).length) runForecast();
}

function renderCurrentModelBadge() {
  if (!els.currentModelBadge || !state.trainResult) return;
  const m = state.trainResult.models.find(x => x.name === state.selectedModel) || state.trainResult.models[0];
  const r2Txt = r2Text(m.r2);
  const isBest = m.name === state.trainResult.best_model;
  els.currentModelBadge.innerHTML =
    `<span class="dot"></span>当前预测模型：${m.label}` +
    `（R²=${r2Txt}）${isBest ? '· 推荐' : '· 手动指定'}`;
}

// ==================== 主图：历史 + 拟合 + 预测 ====================
function renderMainChart() {
  const tr = state.trainResult;
  if (!tr) return;
  const model = tr.models.find(m => m.name === state.selectedModel) || tr.models[0];
  const targetKey = tr.target;
  const isPop = isPopulationTarget(targetKey);

  const histYears = tr.historical.years;
  const histVals = tr.historical.values;
  const fitted = model.fitted;
  const futureYears = tr.future_years;
  const baseline = model.baseline_forecast;

  const traces = [
    { x: histYears, y: histVals, mode: 'lines+markers', name: '历史实际',
      line: {color: '#2c7da0', width: 2.5} },
    { x: histYears, y: fitted, mode: 'lines', name: `${model.label} 拟合`,
      line: {color: '#6c757d', dash: 'dot', width: 2} },
    { x: futureYears, y: baseline, mode: 'lines+markers', name: '基线预测 (统计模型)',
      line: {color: '#27ae60', dash: 'dash', width: 2} },
  ];

  // 人口平衡方程理论基线：P_{t+1}=P_t·(1+CBR/1000−CDR/1000)+NetMigrations，
  // 与统计模型互为对照，为预测提供人口学依据。
  if (tr.demographic_baseline) {
    traces.push({
      x: futureYears, y: tr.demographic_baseline, mode: 'lines',
      name: '人口平衡基线 (理论)', line: {color: '#9b59b6', dash: 'dot', width: 1.8},
    });
  }

  if (state.forecastResult && state.forecastResult.model_name === state.selectedModel) {
    traces.push({
      x: futureYears, y: state.forecastResult.modified_forecast,
      mode: 'lines+markers', name: '调整后预测',
      line: {color: '#e67e22', dash: 'dash', width: 2.5},
    });
    if (state.forecastResult.demographic_forecast) {
      traces.push({
        x: futureYears, y: state.forecastResult.demographic_forecast, mode: 'lines',
        name: '调整后人口平衡 (理论)', line: {color: '#af7ac5', dash: 'dot', width: 1.8},
      });
    }
  }

  const layout = {
    title: `${tr.target_label} · ${model.label} (R²=${r2Text(model.r2)})`,
    xaxis: {title: {text: '年份', standoff: 10}, gridcolor: '#eef2f7', automargin: true},
    yaxis: {title: {text: tr.target_label, standoff: 8}, tickformat: isPop ? ',.0f' : '.2f', gridcolor: '#eef2f7', automargin: true},
    legend: {orientation: 'h', y: -0.2},
    margin: {l: 120, r: 30, t: 60, b: 60},
    hovermode: 'x unified',
  };
  loadPlotly()
    .then(() => Plotly.newPlot(els.mainChart, traces, layout, {responsive: true, displayModeBar: false}))
    .catch((err) => { els.mainChart.innerHTML = `<p style="color:#c0392b;">❌ ${err.message}</p>`; });
}

// ==================== 特征重要性 ====================
function renderImportance() {
  const tr = state.trainResult;
  if (!tr) return;
  const model = tr.models.find(m => m.name === state.selectedModel) || tr.models[0];
  const imps = model.feature_importance.filter(i => i.feature !== 'year_norm');
  // 按占比降序
  imps.sort((a,b) => b.pct - a.pct);
  const maxPct = Math.max(...imps.map(i => i.pct), 1);

  els.importanceDiv.innerHTML = `
    <p class="muted">指标对 <b>${tr.target_label}</b> 的影响（排列重要性占比，模型：${model.label}）</p>
    <div class="importance-list">
      ${imps.map(i => `
        <div class="imp-row">
          <span class="imp-label">${INDICATOR_LABELS[i.feature] || i.feature}</span>
          <div class="imp-bar-bg"><div class="imp-bar" style="width:${(i.pct/maxPct*100).toFixed(1)}%;"></div></div>
          <span class="imp-pct">${i.pct.toFixed(1)}%</span>
        </div>
      `).join('')}
    </div>`;
}

// ==================== 指标调节面板（滑块） ====================
function renderIndicatorPanel() {
  const tr = state.trainResult;
  if (!tr) return;
  const lastIdx = tr.indicators.time.length - 1;
  const cols = tr.indicators.columns;

  els.indicatorPanel.innerHTML = state.indicatorDefs.map(d => {
    const series = cols[d.key] || [];
    const lastVal = series[lastIdx] != null ? series[lastIdx] : 0;
    return `<div class="ind-card" data-key="${d.key}">
      <div class="ind-head">
        <span class="ind-name">${d.label}</span>
        <span class="ind-mult">×1.00</span>
      </div>
      <div class="ind-current">当前: <b>${fmtIndicator(d.key, lastVal)}</b> → <span class="ind-target">${fmtIndicator(d.key, lastVal)}</span></div>
      <input type="range" class="ind-slider" min="0.5" max="1.5" step="0.05" value="1.0" data-key="${d.key}">
    </div>`;
  }).join('');

  document.querySelectorAll('.ind-slider').forEach(sl => {
    sl.addEventListener('input', () => {
      const key = sl.dataset.key;
      const mult = parseFloat(sl.value);
      const card = sl.closest('.ind-card');
      card.querySelector('.ind-mult').textContent = '×' + mult.toFixed(2);
      const series = tr.indicators.columns[key] || [];
      const lastIdx2 = tr.indicators.time.length - 1;
      const lastVal = series[lastIdx2] != null ? series[lastIdx2] : 0;
      card.querySelector('.ind-target').textContent = fmtIndicator(key, lastVal * mult);
    });
  });
}

function buildOverridesFromSliders() {
  const tr = state.trainResult;
  const overrides = {};
  const futureYears = tr.future_years;
  document.querySelectorAll('.ind-slider').forEach(sl => {
    const mult = parseFloat(sl.value);
    if (Math.abs(mult - 1.0) < 1e-6) return;
    const key = sl.dataset.key;
    const baseline = tr.future_indicators[key] || [];
    overrides[key] = baseline.map(v => v * mult);
  });
  return overrides;
}

async function applyOverrides() {
  if (!state.trainResult || state.busy) return;
  state.overrides = buildOverridesFromSliders();
  await runForecast();
}

async function runForecast() {
  if (!state.trainResult) return;
  if (Object.keys(state.overrides).length === 0) {
    state.forecastResult = null;
    renderMainChart();
    renderFutureTable();
    renderResultTable();
    return;
  }
  setBusy(true);
  try {
    const res = await apiPost(UP.FORECAST, {
      location: state.trainResult.location,
      target: state.trainResult.target,
      model_name: state.selectedModel,
      // 精确复用训练时参数，确保命中同一组模型（预测依据可控、可复现）
      train_start: state.trainResult.train_start,
      train_end: state.trainResult.train_end,
      forecast_years: state.trainResult.forecast_years,
      extrap_method: state.trainResult.extrap_method,
      overrides: state.overrides,
    });
    state.forecastResult = res.data;
    renderMainChart();
    renderFutureTable();
    renderResultTable();
  } catch (e) {
    alert('预测失败：' + e.message);
  } finally {
    setBusy(false);
  }
}

function resetOverrides() {
  document.querySelectorAll('.ind-slider').forEach(sl => {
    sl.value = 1.0;
    const card = sl.closest('.ind-card');
    card.querySelector('.ind-mult').textContent = '×1.00';
    const key = sl.dataset.key;
    const tr = state.trainResult;
    const series = tr.indicators.columns[key] || [];
    const lastIdx = tr.indicators.time.length - 1;
    const lastVal = series[lastIdx] != null ? series[lastIdx] : 0;
    card.querySelector('.ind-target').textContent = fmtIndicator(key, lastVal);
  });
  state.overrides = {};
  state.forecastResult = null;
  renderMainChart();
  renderFutureTable();
}

// ==================== 高级：逐年编辑表 ====================
function renderFutureTable() {
  const tr = state.trainResult;
  if (!tr) return;
  const futureYears = tr.future_years;
  const keys = state.indicatorDefs.map(d => d.key);
  // 若有覆盖结果，显示覆盖后的值；否则显示基线
  const source = state.forecastResult ? state.forecastResult.future_indicators : tr.future_indicators;

  let html = `<table class="future-table"><thead><tr><th>年份</th>`;
  keys.forEach(k => { html += `<th>${INDICATOR_LABELS[k] || k}</th>`; });
  html += `</tr></thead><tbody>`;
  futureYears.forEach((yr, i) => {
    html += `<tr><td>${yr}</td>`;
    keys.forEach(k => {
      const v = source[k] ? source[k][i] : 0;
      html += `<td><input class="ft-edit" data-key="${k}" data-idx="${i}" value="${fmtIndicator(k, v)}" step="any"></td>`;
    });
    html += `</tr>`;
  });
  html += `</tbody></table>`;
  els.futureTableWrap.innerHTML = html;

  document.querySelectorAll('.ft-edit').forEach(inp => {
    inp.addEventListener('change', function() {
      const key = this.dataset.key;
      const idx = parseInt(this.dataset.idx);
      const v = parseFloat(this.value);
      if (!isNaN(v)) {
        // 以“当前表格显示的数据源”为基准拷贝，避免显示值 ≠ 实际提交值的偏差：
        // 有覆盖结果时基于 forecastResult，否则基于训练基线。
        const baseSrc = state.forecastResult
          ? state.forecastResult.future_indicators
          : state.trainResult.future_indicators;
        if (!state.overrides[key]) {
          const baseline = baseSrc[key] || [];
          state.overrides[key] = baseline.slice();
        }
        state.overrides[key][idx] = v;
      }
    });
  });
}

async function applyTableOverrides() {
  if (Object.keys(state.overrides).length === 0) {
    alert('请先在表格中修改任意指标值');
    return;
  }
  await runForecast();
}

// ==================== 敏感度分析 ====================
async function doSensitivity() {
  if (!state.trainResult || state.busy) return;
  const indicator = els.sensitivityIndicator.value;
  setBusy(true);
  try {
    const res = await apiPost(UP.SENSITIVITY, {
      location: state.trainResult.location,
      target: state.trainResult.target,
      model_name: state.selectedModel,
      indicator: indicator,
      train_start: state.trainResult.train_start,
      train_end: state.trainResult.train_end,
      forecast_years: state.trainResult.forecast_years,
      extrap_method: state.trainResult.extrap_method,
      num_points: 40,
    });
    state.sensitivityResult = res.data;
    renderSensitivityChart();
    els.sensitivityNote.textContent = `基线 ${INDICATOR_LABELS[indicator]||indicator} = ${fmtIndicator(indicator, res.data.baseline_value)} → 预测 ${fmtValue(res.data.baseline_prediction, state.trainResult.target)}`;
  } catch (e) {
    alert('敏感度分析失败：' + e.message);
  } finally {
    setBusy(false);
  }
}

function renderSensitivityChart() {
  const r = state.sensitivityResult;
  const tr = state.trainResult;
  if (!r) return;
  const indLabel = INDICATOR_LABELS[r.indicator] || r.indicator;

  const traces = [
    { x: r.sweep_values, y: r.predictions, mode: 'lines+markers', name: '响应曲线',
      line: {color: '#8e44ad', width: 3} },
    { x: [r.baseline_value], y: [r.baseline_prediction], mode: 'markers', name: '当前基线',
      marker: {color: '#e74c3c', size: 12, symbol: 'star'} },
  ];
  const layout = {
    title: `${indLabel} 对 ${tr.target_label} 的影响（模型：${tr.models.find(m=>m.name===r.model_name).label}）`,
    xaxis: {title: indLabel, gridcolor: '#eef2f7'},
    yaxis: {title: tr.target_label, tickformat: isPopulationTarget(tr.target) ? ',.0f' : '.2f', gridcolor: '#eef2f7'},
    legend: {orientation: 'h', y: -0.2},
    margin: {l: 70, r: 30, t: 60, b: 60},
  };
  loadPlotly()
    .then(() => Plotly.newPlot(els.sensitivityChart, traces, layout, {responsive: true, displayModeBar: false}))
    .catch((err) => { els.sensitivityChart.innerHTML = `<p style="color:#c0392b;">❌ ${err.message}</p>`; });
}

// ==================== 预测结果表 ====================
function renderResultTable() {
  const tr = state.trainResult;
  if (!tr) return;
  const model = tr.models.find(m => m.name === state.selectedModel) || tr.models[0];
  const futureYears = tr.future_years;
  const baseline = model.baseline_forecast;
  const modified = state.forecastResult && state.forecastResult.model_name === state.selectedModel
    ? state.forecastResult.modified_forecast : null;

  els.resultTableHead.innerHTML = `<tr><th>年份</th><th>基线预测</th>${modified ? '<th>调整后</th><th>差异</th>' : ''}</tr>`;
  let html = '';
  futureYears.forEach((yr, i) => {
    html += `<tr><td>${yr}</td><td>${fmtValue(baseline[i], tr.target)}</td>`;
    if (modified) {
      const diff = modified[i] - baseline[i];
      const sign = diff >= 0 ? '+' : '';
      html += `<td>${fmtValue(modified[i], tr.target)}</td><td style="color:${diff>=0?'#27ae60':'#e74c3c'};">${sign}${fmtValue(diff, tr.target)}</td>`;
    }
    html += `</tr>`;
  });
  els.resultTableBody.innerHTML = html;
}

// ==================== 事件绑定 ====================
document.addEventListener('DOMContentLoaded', () => {
  cacheEls();
  init();
  els.trainBtn.addEventListener('click', doTrain);
  els.applyOverridesBtn.addEventListener('click', applyOverrides);
  els.resetOverridesBtn.addEventListener('click', resetOverrides);
  els.applyTableBtn.addEventListener('click', applyTableOverrides);
  els.sensitivityBtn.addEventListener('click', doSensitivity);
  els.advancedToggle.addEventListener('click', () => {
    els.advancedCard.classList.toggle('collapsed');
    els.advancedToggle.textContent = els.advancedCard.classList.contains('collapsed') ? '展开逐年编辑' : '收起逐年编辑';
  });
});

// ============ 下载按钮初始化 ============
if (typeof DownloadUtil !== 'undefined') {
  document.addEventListener('DOMContentLoaded', function () {
    var dlContainer = document.getElementById('userPredDownloadBtns');
    if (dlContainer) {
      DownloadUtil.createButtons(dlContainer, function () {
        var charts = [];
        var main = document.getElementById('mainChart');
        if (main && main.children.length) charts.push({ plotly: true, gd: main });
        var sens = document.getElementById('sensitivityChart');
        if (sens && sens.children.length) charts.push({ plotly: true, gd: sens });
        return charts.length ? charts : null;
      }, {
        chartType: 'plotly',
        pageSource: '多因素人口预测',
        getImageName: function () { return '多因素人口预测图'; },
        getPDFName: function () { return '多因素人口预测报告'; },
        getTitleFn: function () { return '多因素人口预测报告'; },
        getTableFn: function () {
          var rows = [];
          var trs = document.querySelectorAll('#resultTableBody tr');
          trs.forEach(function (tr) {
            var tds = tr.querySelectorAll('td');
            if (tds.length) {
              rows.push(Array.from(tds).map(function (td) { return td.textContent.trim(); }));
            }
          });
          var headers = [];
          var ths = document.querySelectorAll('#resultTableHead th');
          ths.forEach(function (th) { headers.push(th.textContent.trim()); });
          return rows.length ? { headers: headers, rows: rows } : null;
        }
      });
    }
  });
}
