axios.defaults.baseURL = API.BASE;

// ----- DOM 引用（安全获取，可能为 null） -----
const predictGlobalBtn = document.getElementById('predictGlobalBtn');
const globalResultDiv = document.getElementById('globalResult');
const countryMultiSelect = document.getElementById('countryMultiSelect');
const forecastYearsInput = document.getElementById('forecastYears');
const predictMultiBtn = document.getElementById('predictMultiBtn');
const multiResultDiv = document.getElementById('multiResult');
const multiModelSelect = document.getElementById('multiModelSelect');

let allCountries = [];

// 全局预测上下文：保存数据与所有模型，支持手动切换模型即时重绘
let globalState = null; // { time, values, trainCutoff, forecastEnd, indicators, ctx, selectedModel }

// polyfit / expFit / evaluateModel 已抽离至 utils.js，此处直接复用。

// R² 着色（与 user_prediction.js 一致）
function r2Color(r2) {
  if (r2 == null || isNaN(r2)) return '#6c757d';
  if (r2 >= 0.9) return '#2ecc71';
  if (r2 >= 0.7) return '#f39c12';
  return '#e74c3c';
}

// --------------------------------------------------------------------------- #
// 趋势模型构造（二次 / 三次 / 指数）
// --------------------------------------------------------------------------- #
function buildTrendModels(xTrain, yTrain) {
  const models = [];

  // 中心化/归一化年份到 [-1,1] 避免高次幂数值不稳定（x=2000 时 x³=8e9 导致病态矩阵）
  const xMin = xTrain[0];
  const xMax = xTrain[xTrain.length - 1];
  const xCenter = (xMin + xMax) / 2;
  const xScale = (xMax - xMin) / 2 || 1;
  const xNorm = xTrain.map(x => (x - xCenter) / xScale);

  const quadCoeffs = polyfit(xNorm, yTrain, 2);
  if (quadCoeffs) {
    models.push({
      name: '二次多项式',
      pred: (x) => { const xn = (x - xCenter) / xScale; return quadCoeffs.reduce((s, c, d) => s + c * Math.pow(xn, d), 0); },
      coeffs: quadCoeffs,
    });
  }

  const cubicCoeffs = polyfit(xNorm, yTrain, 3);
  if (cubicCoeffs) {
    models.push({
      name: '三次多项式',
      pred: (x) => { const xn = (x - xCenter) / xScale; return cubicCoeffs.reduce((s, c, d) => s + c * Math.pow(xn, d), 0); },
      coeffs: cubicCoeffs,
    });
  }

  const exp = expFit(xTrain, yTrain);
  if (exp) {
    models.push({
      name: '指数模型',
      pred: (x) => exp.a * Math.exp(exp.b * x),
      coeffs: [exp.a, exp.b],
    });
  }

  // 增长率衰减模型：拟合逐年对数增长率的线性趋势，捕捉人口增长率下降的 demographic transition。
  // 比多项式/指数更适合长期外推：增长率 ≈ a + b*year，人口 = lastPop * Π exp(rate)。
  if (xTrain.length >= 3 && yTrain.every(v => v > 0)) {
    const grYears = [], logGr = [];
    for (let i = 1; i < xTrain.length; i++) {
      logGr.push(Math.log(yTrain[i]) - Math.log(yTrain[i - 1]));
      grYears.push(xTrain[i]);
    }
    const grCoeffs = polyfit(grYears, logGr, 1);
    if (grCoeffs && isFinite(grCoeffs[0]) && isFinite(grCoeffs[1])) {
      const lastTrainYear = xTrain[xTrain.length - 1];
      const lastTrainPop = yTrain[yTrain.length - 1];
      const cache = new Map();
      function growthPred(x) {
        if (x <= lastTrainYear) return lastTrainPop;
        if (cache.has(x)) return cache.get(x);
        let pop = lastTrainPop;
        for (let y = lastTrainYear + 1; y <= x; y++) {
          pop *= Math.exp(grCoeffs[0] + grCoeffs[1] * y);
        }
        cache.set(x, pop);
        return pop;
      }
      models.push({
        name: '增长率衰减模型',
        pred: growthPred,
        coeffs: grCoeffs,
      });
    }
  }

  return models;
}

// --------------------------------------------------------------------------- #
// forecastPopulation：训练 4 种趋势模型，返回包含所有模型的上下文。
// ctx.forecastFor(modelName) 可对任一模型生成预测序列，供手动切换。
// --------------------------------------------------------------------------- #
function forecastPopulation(years, values, trainCutoff, validEndYear, forecastEndYear) {
  const cleanY = [], cleanV = [];
  for (let i = 0; i < years.length; i++) {
    const y = years[i], v = values[i];
    if (y != null && v != null && isFinite(v) && v >= 0) {
      cleanY.push(y); cleanV.push(v);
    }
  }
  if (cleanY.length < 5) return null;

  const trainIdx = [];
  cleanY.forEach((y, i) => { if (y <= trainCutoff) trainIdx.push(i); });
  const xTrain = trainIdx.map(i => cleanY[i]);
  const yTrain = trainIdx.map(i => cleanV[i]);
  if (xTrain.length < 5) return null;

  // 验证集 = 训练截止后 ~ validEndYear 的已知数据（实际观测），用于计算 R²
  const validIdx = [];
  cleanY.forEach((y, i) => { if (y > trainCutoff && y <= validEndYear) validIdx.push(i); });
  const validX = validIdx.map(i => cleanY[i]);
  const validY = validIdx.map(i => cleanV[i]);

  const models = buildTrendModels(xTrain, yTrain);
  if (models.length === 0) return null;

  // 评估每个模型（验证集）
  const evaluations = models.map(m => {
    const er = evaluateModel(m.pred, validX, validY);
    return {
      ...m,
      mae: er ? er.mae : null,
      rmse: er ? er.rmse : null,
      r2: er ? er.r2 : null,
    };
  });

  // 自动择优：R² 最高
  let best = null;
  let bestScore = -Infinity;
  evaluations.forEach(m => {
    if (m.r2 !== null && m.r2 > bestScore) {
      bestScore = m.r2;
      best = m;
    }
  });
  if (!best) best = evaluations.find(m => m.name === '三次多项式') || evaluations[0];

  const forecastX = [];
  for (let y = trainCutoff + 1; y <= forecastEndYear; y++) forecastX.push(y);

  // 对指定模型生成完整预测结果（与旧返回结构兼容）
  function forecastFor(modelName) {
    const m = evaluations.find(e => e.name === modelName) || best;
    const forecastY = forecastX.map(x => Math.max(0, m.pred(x)));
    const predictedOnValid = validX.map(x => m.pred(x));

    let method = `模型: ${m.name}`;
    if (m.name === '二次多项式' || m.name === '三次多项式') {
      method += `\n系数: [${m.coeffs.map((v, i) => v.toFixed(i === 0 ? 1 : 6)).join(', ')}]`;
    } else if (m.name === '指数模型') {
      method += `\ny = ${m.coeffs[0].toFixed(2)} * exp(${m.coeffs[1].toFixed(6)} * x)`;
    } else if (m.name === '增长率衰减模型') {
      method += `\n对数增长率 ≈ ${m.coeffs[0].toFixed(6)} + ${m.coeffs[1].toFixed(8)} × 年份`;
    }

    const metrics = (m.r2 !== null && m.r2 !== undefined)
      ? { mae: m.mae, rmse: m.rmse, r2: m.r2 }
      : null;

    return {
      modelName: m.name,
      method,
      trainX: xTrain, trainY: yTrain,
      forecastX, forecastY,
      validX, validY, predictedOnValid,
      metrics,
      isBest: m.name === best.name,
    };
  }

  return {
    bestName: best.name,
    models: evaluations,   // [{name, coeffs, pred, r2, mae, rmse}]
    forecastFor,
    trainX: xTrain, trainY: yTrain,
    validX, validY, forecastX,
  };
}

async function fetchKeyIndicators(location) {
  try {
    const resp = await axios.get(API.POPULATION.INDICATORS, { params: { location, start_year: 2000, end_year: 2026 } });
    const cols = resp.data.data.columns;
    const lastIdx = resp.data.data.time.length - 1;
    return cols ? {
      cbr: cols['CBR']?.[lastIdx] ?? null,
      cdr: cols['CDR']?.[lastIdx] ?? null,
      tfr: cols['TFR']?.[lastIdx] ?? null,
      lex: cols['LEx']?.[lastIdx] ?? null
    } : null;
  } catch { return null; }
}

// ============ 全球预测 ============
async function globalPrediction() {
  if (!globalResultDiv) return;
  globalResultDiv.innerHTML = '<div class="loading">⏳ 训练多模型竞标中...</div>';
  if (predictGlobalBtn) predictGlobalBtn.disabled = true;

  try {
    // 序列数据与关键指标互不依赖，并行请求
    const indicatorsTask = fetchKeyIndicators('World');
    const resp = await axios.get(API.POPULATION.ATTRIBUTE_SERIES, {
      params: { location: 'World', attribute: 'TPopulation1July', start_year: 1950, end_year: 2100 }
    });
    const { time, values } = resp.data;
    if (!time || time.length < 10) throw new Error('数据不足');

    const trainCutoff = 2000;
    const validEndYear = 2024;
    const forecastEnd = 2050;

    const ctx = forecastPopulation(time, values, trainCutoff, validEndYear, forecastEnd);
    if (!ctx) throw new Error('所有模型均无法拟合');

    const indicators = await indicatorsTask;

    globalState = {
      time, values, trainCutoff, validEndYear, forecastEnd, indicators, ctx,
      selectedModel: ctx.bestName,
    };

    // 结果骨架：徽章 + 模型表 + 图表 + 信息
    globalResultDiv.innerHTML = `
      <div id="globalModelBadge" class="current-model-badge"></div>
      <div class="model-table-wrap"><table>
        <thead><tr><th>选用</th><th>模型</th><th>R²</th><th>MAE</th><th>RMSE</th></tr></thead>
        <tbody id="globalModelBody"></tbody>
      </table></div>
      <div id="globalChartDiv" style="height:450px;"></div>
      <div id="globalInfo" style="margin-top:0.6rem;"></div>
    `;

    bindGlobalModelTable();
    renderGlobalModelTable();
    renderGlobalInfo();
    setTimeout(renderGlobalChart, 0);

  } catch (err) {
    if (globalResultDiv) globalResultDiv.innerHTML = `<p style="color:red;">❌ ${err.message}</p>`;
  } finally {
    if (predictGlobalBtn) predictGlobalBtn.disabled = false;
  }
}

// 模型表行点击（事件委托，tbody 在骨架内常驻）
function bindGlobalModelTable() {
  const body = document.getElementById('globalModelBody');
  if (!body) return;
  body.addEventListener('click', (e) => {
    const row = e.target.closest('.model-row');
    if (!row) return;
    selectGlobalModel(row.dataset.model);
  });
}

function renderGlobalModelTable() {
  const s = globalState;
  if (!s) return;
  const body = document.getElementById('globalModelBody');
  if (!body) return;

  body.innerHTML = s.ctx.models.map(m => {
    const isBest = m.name === s.ctx.bestName;
    const isSel = m.name === s.selectedModel;
    const r2Txt = (m.r2 == null || isNaN(m.r2)) ? '—' : m.r2.toFixed(4);
    const maeTxt = (m.mae == null) ? '—' : Math.round(m.mae).toLocaleString();
    const rmseTxt = (m.rmse == null) ? '—' : Math.round(m.rmse).toLocaleString();
    return `<tr class="model-row${isSel ? ' selected' : ''}" data-model="${m.name}">
      <td class="use-cell"><input type="radio" name="globalModelRadio" class="model-radio" value="${m.name}" ${isSel ? 'checked' : ''} title="选用此模型进行预测"></td>
      <td>${m.name}${isBest ? ' <span class="badge-best">最佳</span>' : ''}</td>
      <td><span style="color:${r2Color(m.r2)};font-weight:700;">${r2Txt}</span></td>
      <td>${maeTxt}</td>
      <td>${rmseTxt}</td>
    </tr>`;
  }).join('');

  renderGlobalBadge();
}

function renderGlobalBadge() {
  const s = globalState;
  if (!s) return;
  const el = document.getElementById('globalModelBadge');
  if (!el) return;
  const f = s.ctx.forecastFor(s.selectedModel);
  const r2Txt = (f.metrics && f.metrics.r2 != null && !isNaN(f.metrics.r2)) ? f.metrics.r2.toFixed(4) : '—';
  el.innerHTML =
    `<span class="dot"></span>当前预测模型：${f.modelName}（R²=${r2Txt}）` +
    `${f.isBest ? ' · 推荐' : ' · 手动指定'}`;
}

function selectGlobalModel(name) {
  const s = globalState;
  if (!s || !name) return;
  if (name === s.selectedModel) { renderGlobalModelTable(); return; }
  s.selectedModel = name;
  renderGlobalModelTable();
  renderGlobalInfo();
  renderGlobalChart();
}

function renderGlobalInfo() {
  const s = globalState;
  if (!s) return;
  const el = document.getElementById('globalInfo');
  if (!el) return;
  const f = s.ctx.forecastFor(s.selectedModel);

  let html = `<div class="info"><b>🏆 ${f.modelName}</b>${f.isBest ? '（自动择优）' : '（手动指定）'}<br>${f.method.replace(/\n/g, '<br>')}</div>`;
  html += `<div>训练点数: ${f.trainX.length} | 验证点数: ${f.validX.length}</div>`;

  if (s.indicators) {
    html += `<div><b>近期指标：</b>
      <span class="factor-badge">CBR ${s.indicators.cbr?.toFixed(2) ?? 'N/A'}‰</span>
      <span class="factor-badge">CDR ${s.indicators.cdr?.toFixed(2) ?? 'N/A'}‰</span>
      <span class="factor-badge">TFR ${s.indicators.tfr?.toFixed(2) ?? 'N/A'}</span>
      <span class="factor-badge">寿命 ${s.indicators.lex?.toFixed(1) ?? 'N/A'}岁</span>
    </div>`;
  }

  if (f.metrics) {
    html += `<div style="margin-top:0.5rem;"><b>📊 验证集拟合度 (${s.trainCutoff + 1}‑${s.validEndYear})</b><br>
      MAE: ${f.metrics.mae.toLocaleString(undefined, { maximumFractionDigits: 0 })} 人<br>
      RMSE: ${f.metrics.rmse.toLocaleString(undefined, { maximumFractionDigits: 0 })} 人<br>
      R²: ${f.metrics.r2.toFixed(4)}
      ${f.metrics.r2 > 0.99 ? '✅ 极佳' : f.metrics.r2 > 0.95 ? '✔️ 良好' : f.metrics.r2 > 0.9 ? '⚠️ 一般' : '❌ 欠拟合'}</div>`;
  }

  el.innerHTML = html;
}

function renderGlobalChart() {
  const s = globalState;
  if (!s) return;
  const el = document.getElementById('globalChartDiv');
  if (!el) return;
  const f = s.ctx.forecastFor(s.selectedModel);
  const { time, values, trainCutoff, forecastEnd } = s;

  const traces = [];

  const histX = [], histY = [];
  for (let i = 0; i < time.length; i++) {
    if (time[i] <= trainCutoff) { histX.push(time[i]); histY.push(values[i]); }
  }
  traces.push({
    x: histX, y: histY, mode: 'lines', name: `历史 (至${trainCutoff})`,
    line: { color: '#2c7da0', width: 3 }
  });
  traces.push({
    x: f.forecastX, y: f.forecastY, mode: 'lines+markers',
    name: `预测 (${trainCutoff + 1}‑${forecastEnd})`,
    line: { color: '#e67e22', width: 3, dash: 'dash' }, marker: { size: 5 }
  });
  if (f.validX.length > 0) {
    traces.push({
      x: f.validX, y: f.validY, mode: 'markers+lines', name: '实际观测',
      line: { color: '#27ae60', width: 2 }, marker: { size: 7, symbol: 'x' }
    });
  }

  const r2Txt = (f.metrics && f.metrics.r2 != null) ? f.metrics.r2.toFixed(4) : '—';
  const layout = {
    title: `🌍 全球人口预测 · ${f.modelName} (R²=${r2Txt})`,
    xaxis: { title: { text: '年份', standoff: 10 }, automargin: true },
    yaxis: { title: { text: '人口', standoff: 8 }, tickformat: ',.0f', automargin: true },
    legend: { orientation: 'h', y: 1.1 },
    margin: { l: 130, r: 40, t: 70, b: 70 }
  };
  loadPlotly()
    .then(() => Plotly.newPlot(el, traces, layout, { responsive: true }))
    .catch((err) => { el.innerHTML = `<p style="color:#c0392b;">❌ ${err.message}</p>`; });
}

// ============ 多地区预测 ============
async function multiRegionPrediction() {
  if (!countryMultiSelect || !forecastYearsInput || !multiResultDiv) return;
  const selected = [...countryMultiSelect.selectedOptions].map(o => o.value);
  if (!selected.length) return alert('请至少选择一个地区');

  const inputYears = parseInt(forecastYearsInput.value) || 0;
  const trainCutoff = 2000;
  const validEndYear = 2024;
  const forecastEnd = inputYears > 0 ? validEndYear + inputYears : 2050;
  const forcedModel = multiModelSelect ? multiModelSelect.value : '';

  multiResultDiv.innerHTML = '<div class="loading">⏳ 并行竞标预测中...</div>';
  if (predictMultiBtn) predictMultiBtn.disabled = true;

  try {
    const promises = selected.map(async loc => {
      const [resp, indicators] = await Promise.all([
        axios.get(API.POPULATION.ATTRIBUTE_SERIES, {
          params: { location: loc, attribute: 'TPopulation1July', start_year: 1950, end_year: 2100 }
        }),
        fetchKeyIndicators(loc)
      ]);
      if (!resp.data || resp.data.time.length < 5) return { location: loc, error: '数据不足' };
      const ctx = forecastPopulation(resp.data.time, resp.data.values, trainCutoff, validEndYear, forecastEnd);
      if (!ctx) return { location: loc, error: '拟合失败' };
      const f = ctx.forecastFor(forcedModel || ctx.bestName);
      return { location: loc, forecast: f, isAuto: !forcedModel, indicators };
    });

    const results = await Promise.all(promises);
    let traces = [];
    let html = '<div id="multiChartDiv" style="height:500px;"></div><div>';

    results.forEach(res => {
      if (res.error) { html += `<p>${res.location}: ❌ ${res.error}</p>`; return; }
      const { location, forecast, indicators, isAuto } = res;
      traces.push({
        x: forecast.trainX, y: forecast.trainY,
        mode: 'lines', name: `${location} 历史`, line: { width: 2 }
      });
      traces.push({
        x: forecast.forecastX, y: forecast.forecastY,
        mode: 'lines+markers', name: `${location} 预测`,
        line: { dash: 'dash', width: 2 }, marker: { size: 5 }
      });
      if (forecast.validX.length > 0) {
        traces.push({
          x: forecast.validX, y: forecast.validY,
          mode: 'markers+lines', name: `${location} 实际`,
          line: { color: '#777' }, marker: { size: 6, symbol: 'x' }
        });
      }

      let card = `<details><summary><b>${location}</b> (${forecast.modelName}${isAuto ? ' · 自动择优' : ' · 手动指定'})</summary>`;
      card += `<p>${forecast.method.replace(/\n/g, '<br>')}</p>`;
      if (indicators) {
        card += `<p>近期指标: <span class="factor-badge">CBR ${indicators.cbr?.toFixed(2) ?? 'N/A'}‰</span> ...</p>`;
      }
      if (forecast.metrics) {
        card += `<p>R²: ${forecast.metrics.r2?.toFixed(4) ?? 'N/A'}, MAE: ${forecast.metrics.mae.toLocaleString()}</p>`;
      }
      card += '</details>';
      html += card;
    });

    html += '</div>';
    if (multiResultDiv) multiResultDiv.innerHTML = html;

    if (traces.length) {
      const layout = {
        title: `多地区预测 (训练至${trainCutoff}${forcedModel ? ` · 统一模型:${forcedModel}` : ''})`,
        xaxis: { title: { text: '年份', standoff: 10 }, automargin: true },
        yaxis: { title: { text: '人口', standoff: 8 }, tickformat: ',.0f', automargin: true },
        legend: { orientation: 'h', y: 1.1 },
        margin: { l: 130, r: 40, t: 70, b: 70 }
      };
      await loadPlotly();
      setTimeout(() => Plotly.newPlot('multiChartDiv', traces, layout, { responsive: true }), 0);
    }
  } catch (err) {
    if (multiResultDiv) multiResultDiv.innerHTML = `<p style="color:red;">❌ ${err.message}</p>`;
  } finally {
    if (predictMultiBtn) predictMultiBtn.disabled = false;
  }
}

// ============ 初始化（原来的 global 页面 init） ============
async function initGlobalPage() {
  try {
    let locations = getCachedLocations();
    if (!locations) {
      const { data } = await axios.get(API.POPULATION.LOCATIONS);
      locations = data.data.locations;
      setCachedLocations(locations);
    }
    allCountries = locations;
    if (countryMultiSelect) {
      countryMultiSelect.innerHTML = '';
      allCountries.forEach(loc => {
        const opt = document.createElement('option');
        opt.value = loc; opt.textContent = loc;
        countryMultiSelect.appendChild(opt);
      });
      ['World', 'China', 'India', 'Nigeria', 'Japan'].forEach(n => {
        const opt = countryMultiSelect.querySelector(`option[value="${n}"]`);
        if (opt) opt.selected = true;
      });
    }
  } catch (e) {
    // 忽略加载错误
  }
}

// 安全绑定事件（仅在元素存在时）
if (predictGlobalBtn) predictGlobalBtn.addEventListener('click', globalPrediction);
if (predictMultiBtn) predictMultiBtn.addEventListener('click', multiRegionPrediction);
if (document.getElementById('predictGlobalBtn') || document.getElementById('predictMultiBtn')) {
  window.addEventListener('DOMContentLoaded', initGlobalPage);
}

// ============ 下载按钮初始化 ============
if (typeof DownloadUtil !== 'undefined') {
  // 全球预测图表下载按钮
  var globalDlContainer = document.getElementById('globalDownloadBtns');
  if (globalDlContainer) {
    DownloadUtil.createButtons(globalDlContainer, function () {
      var gd = document.getElementById('globalChartDiv');
      if (!gd || !gd.children.length) return null;
      return { plotly: true, gd: gd };
    }, {
      chartType: 'plotly',
      pageSource: '人口数据预测',
      getImageName: function () { return '全球人口预测'; },
      getPDFName: function () { return '全球人口预测报告'; },
      getTitleFn: function () { return '全球人口总数预测报告'; },
      getTableFn: function () {
        // 从全局模型表提取数据
        var rows = [];
        var trs = document.querySelectorAll('#globalModelBody tr');
        trs.forEach(function (tr) {
          var tds = tr.querySelectorAll('td');
          if (tds.length >= 5) {
            rows.push([tds[1].textContent.trim(), tds[2].textContent.trim(), tds[3].textContent.trim(), tds[4].textContent.trim()]);
          }
        });
        return rows.length ? { headers: ['模型', 'R²', 'MAE', 'RMSE'], rows: rows } : null;
      }
    });
  }

  // 多地区预测图表下载按钮
  var multiDlContainer = document.getElementById('multiDownloadBtns');
  if (multiDlContainer) {
    DownloadUtil.createButtons(multiDlContainer, function () {
      var gd = document.getElementById('multiChartDiv');
      if (!gd || !gd.children.length) return null;
      return { plotly: true, gd: gd };
    }, {
      chartType: 'plotly',
      pageSource: '人口数据预测',
      getImageName: function () { return '多地区人口预测'; },
      getPDFName: function () { return '多地区人口预测报告'; },
      getTitleFn: function () { return '多地区人口预测报告'; }
    });
  }
}
