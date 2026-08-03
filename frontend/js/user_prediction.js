// ==================== 全局状态 ====================
let dataPoints = [];
let loadedIndicators = null;
let latestFactors = {};

const FACTOR_DEFS = [
  { key: 'CBR', label: '粗出生率 ‰' },
  { key: 'CDR', label: '粗死亡率 ‰' },
  { key: 'TFR', label: '总和生育率' },
  { key: 'LEx', label: '预期寿命 (岁)' },
  { key: 'IMR', label: '婴儿死亡率 (‰)' },
  { key: 'NetMigrations', label: '净迁移人数' }
];

const BUILT_IN_WORLD_INDICATORS = (() => {
  const years = [1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020];
  return {
    time: years,
    columns: {
      CBR: [36.5, 34.1, 31.4, 27.6, 24.3, 21.4, 19.0, 17.5],
      CDR: [19.6, 15.8, 12.3, 9.7, 8.8, 8.0, 7.5, 7.6],
      TFR: [5.0, 4.9, 4.6, 3.6, 3.1, 2.7, 2.5, 2.4],
      LEx: [46.5, 50.3, 56.4, 62.8, 65.3, 67.8, 70.2, 72.6],
      IMR: [141.5, 114.8, 88.4, 62.3, 48.3, 37.6, 28.9, 21.8],
      NetMigrations: [-100000, -150000, -120000, 80000, 200000, 1800000, 2500000, 3200000],
      TPopulation1July: [2.54e9,3.03e9,3.69e9,4.44e9,5.31e9,6.12e9,6.94e9,7.85e9],
      TPopulationMale1July:[1.27e9,1.52e9,1.85e9,2.23e9,2.67e9,3.08e9,3.49e9,3.95e9],
      TPopulationFemale1July:[1.27e9,1.51e9,1.84e9,2.21e9,2.64e9,3.04e9,3.45e9,3.90e9],
      PopDensity: [19.5,23.3,28.3,34.1,40.8,47.0,53.3,60.2]
    }
  };
})();

// DOM 元素
const newYearInput = document.getElementById('newYear');
const newValueInput = document.getElementById('newValue');
const addRowBtn = document.getElementById('addRowBtn');
const loadSampleBtn = document.getElementById('loadSampleBtn');
const clearAllBtn = document.getElementById('clearAllBtn');
const dataTableBody = document.querySelector('#dataTable tbody');
const countryLoader = document.getElementById('countryLoader');
const loadFromApiBtn = document.getElementById('loadFromApiBtn');
const forecastYearsInput = document.getElementById('forecastYears');
const modelSelect = document.getElementById('modelSelect');
const curvePredictBtn = document.getElementById('curvePredictBtn');
const multiFactorPredictBtn = document.getElementById('multiFactorPredictBtn');
const targetSelect = document.getElementById('targetSelect');
const extrapMethodSelect = document.getElementById('extrapMethodSelect');
const resultContent = document.getElementById('resultContent');
const factorInputsDiv = document.getElementById('factorInputs');
const futureFeaturePreview = document.getElementById('futureFeaturePreview');

// ================== 初始化 ==================
async function init() {
  renderTable();
  latestFactors = { CBR: 17.5, CDR: 7.6, TFR: 2.4, LEx: 72.6, IMR: 21.8, NetMigrations: 3200000 };
  renderFactorInputs();
  try {
    const resp = await fetch(API.BASE + API.POPULATION.LOCATIONS);
    const data = await resp.json();
    countryLoader.innerHTML = '<option value="">— 从联合国加载真实国家（可选）—</option>';
    data.locations.forEach(loc => {
      const opt = document.createElement('option');
      opt.value = loc;
      opt.textContent = loc;
      countryLoader.appendChild(opt);
    });
  } catch (e) {
    console.warn('后端未连接，将使用内置世界数据');
  }
}

// ================== 表格操作 ==================
function renderTable() {
  dataTableBody.innerHTML = '';
  if (dataPoints.length === 0) {
    dataTableBody.innerHTML = '<tr><td colspan="4" style="color:#888;">暂无数据，请手动添加或加载示例</td></tr>';
    return;
  }
  dataPoints.forEach((p, i) => {
    const row = document.createElement('tr');
    row.innerHTML = `<td>${i + 1}</td><td>${p.year}</td><td>${p.value.toLocaleString()}</td><td><button class="danger" data-index="${i}">🗑️</button></td>`;
    dataTableBody.appendChild(row);
  });
  document.querySelectorAll('#dataTable button.danger').forEach(btn => {
    btn.addEventListener('click', (e) => {
      dataPoints.splice(parseInt(e.target.dataset.index), 1);
      renderTable();
    });
  });
}

function addDataPoint() {
  const year = parseInt(newYearInput.value);
  const value = parseFloat(newValueInput.value);
  if (isNaN(year) || isNaN(value) || value < 0) return alert('请输入有效年份和人口数');
  if (dataPoints.some(p => p.year === year)) return alert('该年份已存在');
  dataPoints.push({ year, value });
  dataPoints.sort((a, b) => a.year - b.year);
  renderTable();
  newYearInput.value = newValueInput.value = '';
}

function loadSampleData() {
  dataPoints = [
    { year: 1950, value: 2536300000 }, { year: 1960, value: 3034860000 },
    { year: 1970, value: 3692360000 }, { year: 1980, value: 4443100000 },
    { year: 1990, value: 5312790000 }, { year: 2000, value: 6127700000 },
    { year: 2010, value: 6939900000 }, { year: 2020, value: 7849900000 }
  ];
  renderTable();
}

async function loadFromApi() {
  const country = countryLoader.value;
  if (!country) return alert('请选择一个国家');
  try {
    const [popResp, indResp] = await Promise.all([
      fetch(`${API.BASE}${API.POPULATION.ATTRIBUTE_SERIES}?location=${encodeURIComponent(country)}&attribute=TPopulation1July&start_year=1950&end_year=2026`),
      fetch(`${API.BASE}${API.POPULATION.INDICATORS}?location=${encodeURIComponent(country)}&start_year=1950&end_year=2026&columns=CBR,CDR,TFR,LEx,IMR,NetMigrations,TPopulation1July,TPopulationMale1July,TPopulationFemale1July,PopDensity`)
    ]);
    const popData = await popResp.json();
    const indData = await indResp.json();

    dataPoints = popData.time.map((y, i) => ({ year: y, value: popData.values[i] })).filter(p => p.value != null);
    dataPoints.sort((a, b) => a.year - b.year);
    renderTable();

    loadedIndicators = indData;
    const lastIdx = indData.time.length - 1;
    FACTOR_DEFS.forEach(f => {
      const vals = indData.columns[f.key];
      latestFactors[f.key] = (vals && vals[lastIdx] != null) ? vals[lastIdx] : 0;
    });
    renderFactorInputs();
    resultContent.innerHTML = '<p style="color:#2c7da0;">✅ 真实数据加载成功，已替换默认训练数据。</p>';
  } catch (err) {
    alert('加载失败：' + err.message);
  }
}

// ================== 因素面板 ==================
function renderFactorInputs() {
  factorInputsDiv.innerHTML = '';
  FACTOR_DEFS.forEach(f => {
    const val = latestFactors[f.key] ?? 0;
    const displayVal = f.key === 'NetMigrations' ? Math.round(val) : val.toFixed(2);
    const div = document.createElement('div');
    div.className = 'factor-item';
    div.innerHTML = `<label for="factor_${f.key}">${f.label}</label>
                     <input type="number" id="factor_${f.key}" value="${displayVal}" step="any">`;
    factorInputsDiv.appendChild(div);
  });
}

function getUserFactors() {
  const factors = {};
  FACTOR_DEFS.forEach(f => {
    const input = document.getElementById(`factor_${f.key}`);
    factors[f.key] = input ? parseFloat(input.value) || 0 : (latestFactors[f.key] || 0);
  });
  return factors;
}

// ================== 特征外推 ==================
function extrapolateFeature(series, years, futureYears, method) {
  const n = series.length;
  if (method === 'last') {
    return futureYears.map(() => series[n - 1]);
  } else if (method === 'linear') {
    const xMean = years.reduce((s, v) => s + v, 0) / n;
    const yMean = series.reduce((s, v) => s + v, 0) / n;
    let num = 0, den = 0;
    for (let i = 0; i < n; i++) {
      num += (years[i] - xMean) * (series[i] - yMean);
      den += (years[i] - xMean) ** 2;
    }
    if (den === 0) return futureYears.map(() => series[n - 1]);
    const slope = num / den;
    const intercept = yMean - slope * xMean;
    return futureYears.map(y => intercept + slope * y);
  } else if (method === 'average5') {
    const recent = series.slice(-5);
    const avg = recent.reduce((s, v) => s + v, 0) / recent.length;
    return futureYears.map(() => avg);
  }
  return futureYears.map(() => series[n - 1]);
}

function computeFutureFeatures(indicators, featureKeys, futureYears, method) {
  const time = indicators.time;
  const futureFeatures = {};
  featureKeys.forEach(key => {
    const series = indicators.columns[key];
    if (!series || series.length < 2) {
      futureFeatures[key] = futureYears.map(() => 0);
    } else {
      futureFeatures[key] = extrapolateFeature(series, time, futureYears, method);
    }
  });
  return futureFeatures;
}

function renderFeaturePreview(futureYears, futureFeatures, method) {
  const keys = FACTOR_DEFS.map(f => f.key);
  let html = `<p><strong>🔮 未来特征预览（外推方法：${method==='last'?'沿用当前值':method==='linear'?'线性外推':'近5年均值'}）</strong></p>
              <table class="data-table"><thead><tr><th>年份</th>${keys.map(k => `<th>${k}</th>`).join('')}</tr></thead><tbody>`;
  futureYears.forEach((year, idx) => {
    html += `<tr><td>${year}</td>`;
    keys.forEach(k => {
      const val = futureFeatures[k][idx];
      const display = (k === 'NetMigrations' ? Math.round(val) : val.toFixed(2));
      html += `<td><input class="feature-edit" data-feature="${k}" data-idx="${idx}" value="${display}" style="width:90px;"></td>`;
    });
    html += '</tr>';
  });
  html += '</tbody></table><p class="note">✏️ 可直接修改表格数值，预测将实时响应。</p>';
  futureFeaturePreview.innerHTML = html;

  document.querySelectorAll('.feature-edit').forEach(input => {
    input.addEventListener('change', function () {
      const feature = this.dataset.feature;
      const idx = parseInt(this.dataset.idx);
      const newVal = parseFloat(this.value);
      if (!isNaN(newVal) && futureFeatures[feature]) {
        futureFeatures[feature][idx] = newVal;
      }
    });
  });
}

// ================== 多因素回归 ==================
function multiLinearRegression(X, y) {
  const m = X.length, n = X[0].length;
  const A = Array.from({ length: m }, (_, i) => [1, ...X[i]]);
  const nCol = n + 1;
  const ATA = Array(nCol).fill().map(() => Array(nCol).fill(0));
  const ATy = Array(nCol).fill(0);
  for (let i = 0; i < m; i++) {
    for (let j = 0; j < nCol; j++) {
      ATy[j] += A[i][j] * y[i];
      for (let k = 0; k < nCol; k++) ATA[j][k] += A[i][j] * A[i][k];
    }
  }
  const aug = ATA.map((row, i) => [...row, ATy[i]]);
  for (let i = 0; i < nCol; i++) {
    let max = i;
    for (let k = i + 1; k < nCol; k++) if (Math.abs(aug[k][i]) > Math.abs(aug[max][i])) max = k;
    [aug[i], aug[max]] = [aug[max], aug[i]];
    for (let k = i + 1; k < nCol; k++) {
      const f = aug[k][i] / aug[i][i];
      for (let j = i; j <= nCol; j++) aug[k][j] -= f * aug[i][j];
    }
  }
  const beta = Array(nCol).fill(0);
  for (let i = nCol - 1; i >= 0; i--) {
    let sum = aug[i][nCol];
    for (let j = i + 1; j < nCol; j++) sum -= aug[i][j] * beta[j];
    beta[i] = sum / aug[i][i];
  }
  return beta;
}

function standardizedCoefs(X, y, betas) {
  const m = X.length, n = X[0].length;
  const Xnorm = X.map(row => [...row]);
  const yMean = y.reduce((s,v)=>s+v,0)/m;
  const yStd = Math.sqrt(y.reduce((s,v)=>s+(v-yMean)**2,0)/m) || 1;
  const yNorm = y.map(v => (v - yMean) / yStd);
  const means = [], stds = [];
  for (let j = 0; j < n; j++) {
    const colMean = X.reduce((s,row)=>s+row[j],0)/m;
    const colStd = Math.sqrt(X.reduce((s,row)=>s+(row[j]-colMean)**2,0)/m) || 1;
    means.push(colMean);
    stds.push(colStd);
    Xnorm.forEach(row => row[j] = (row[j] - colMean) / colStd);
  }
  const betaStd = multiLinearRegression(Xnorm, yNorm);
  return betaStd.slice(1);
}

async function performMultiFactorPrediction() {
  if (!loadedIndicators) {
    loadedIndicators = BUILT_IN_WORLD_INDICATORS;
    latestFactors = { CBR: 17.5, CDR: 7.6, TFR: 2.4, LEx: 72.6, IMR: 21.8, NetMigrations: 3200000 };
    renderFactorInputs();
  }

  const targetKey = targetSelect.value;
  const featureKeys = FACTOR_DEFS.map(f => f.key);
  const timeList = loadedIndicators.time;
  const columns = loadedIndicators.columns;

  if (!columns[targetKey]) {
    alert(`数据中不包含目标列：${targetKey}`);
    return;
  }

  const Xtrain = [], Ytrain = [], trainYears = [];
  for (let i = 0; i < timeList.length; i++) {
    const y = columns[targetKey][i];
    if (y == null || isNaN(y)) continue;
    const xRow = [];
    let valid = true;
    for (const fk of featureKeys) {
      const val = columns[fk] ? columns[fk][i] : null;
      if (val == null || isNaN(val)) { valid = false; break; }
      xRow.push(val);
    }
    if (valid) {
      Xtrain.push(xRow);
      Ytrain.push(y);
      trainYears.push(timeList[i]);
    }
  }

  if (Xtrain.length < featureKeys.length + 2) {
    resultContent.innerHTML = '<p style="color:red;">❌ 训练样本不足，无法进行多因素回归。</p>';
    return;
  }

  const betas = multiLinearRegression(Xtrain, Ytrain);
  const stdBetas = standardizedCoefs(Xtrain, Ytrain, betas);

  const method = extrapMethodSelect.value;
  const forecastYears = parseInt(forecastYearsInput.value) || 25;
  const lastTrainYear = trainYears[trainYears.length - 1];
  const futureYears = Array.from({ length: forecastYears }, (_, i) => lastTrainYear + i + 1);

  let futureFeatures = computeFutureFeatures(loadedIndicators, featureKeys, futureYears, method);
  renderFeaturePreview(futureYears, futureFeatures, method);

  const futurePred = futureYears.map((_, idx) => {
    let pred = betas[0];
    for (let i = 0; i < featureKeys.length; i++) {
      pred += betas[i + 1] * futureFeatures[featureKeys[i]][idx];
    }
    return pred;
  });

  const fitted = Xtrain.map(x => betas[0] + x.reduce((s, xi, i) => s + betas[i+1]*xi, 0));

  const absSum = stdBetas.reduce((s, v) => s + Math.abs(v), 0) || 1;
  const importance = stdBetas.map((v, i) => ({ name: featureKeys[i], coef: v, pct: Math.abs(v)/absSum*100 }));

  const traceActual = { x: trainYears, y: Ytrain, mode: 'lines+markers', name: '训练实际', line: { color: '#2c7da0' } };
  const traceFit = { x: trainYears, y: fitted, mode: 'lines', name: '回归拟合', line: { dash: 'dot', color: '#6c757d' } };
  const tracePred = { x: futureYears, y: futurePred, mode: 'lines+markers', name: '多因素预测', line: { dash: 'dash', color: '#e67e22' } };

  const layout = { title: `多因素预测 (${targetSelect.selectedOptions[0].text})`, xaxis: { title: '年份' }, yaxis: { title: targetKey } };

  let html = `<div id="chartDiv" style="height:420px;"></div>
    <div style="margin-top:1rem;">
      <h3>📊 特征重要性（标准化系数绝对值占比）</h3>
      ${importance.map(imp => `
        <div style="display:flex; align-items:center; gap:0.5rem; margin:0.3rem 0;">
          <span style="width:120px;">${imp.name}</span>
          <div style="flex:1; height:16px; background:#dee2e6; border-radius:8px; overflow:hidden;">
            <div style="width:${imp.pct.toFixed(1)}%; height:100%; background:#2c7da0; border-radius:8px;"></div>
          </div>
          <span style="width:60px; text-align:right;">${imp.pct.toFixed(1)}%</span>
          <span style="width:70px; font-size:0.8em; color:#6c757d;">(${imp.coef.toFixed(4)})</span>
        </div>
      `).join('')}
      <p><b>📐 回归截距：</b>${betas[0].toFixed(4)}</p>
    </div>
    <div style="margin-top:1rem;">
      <h3>📅 未来预测值（全部 ${futureYears.length} 年）</h3>
      <div class="table-scroll">
        <table class="result-table">
          <thead>
            <tr>
              <th>年份</th>
              <th>预测值</th>
              ${featureKeys.map(k => `<th>${FACTOR_DEFS.find(f=>f.key===k)?.label || k}</th>`).join('')}
            </tr>
          </thead>
          <tbody>
            ${futureYears.map((y, i) => `
              <tr>
                <td>${y}</td>
                <td>${targetKey.includes('Population') ? futurePred[i].toLocaleString(undefined, {maximumFractionDigits:0}) : futurePred[i].toFixed(2)}</td>
                ${featureKeys.map(k => {
                  const val = futureFeatures[k][i];
                  const isInt = (k === 'NetMigrations' || k.includes('Population'));
                  return `<td>${isInt ? Math.round(val).toLocaleString() : val.toFixed(2)}</td>`;
                }).join('')}
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    </div>`;

  resultContent.innerHTML = html;
  setTimeout(() => Plotly.newPlot('chartDiv', [traceActual, traceFit, tracePred], layout, { responsive: true }), 0);
}

// ================== 曲线拟合相关 ==================
function calculateRSquared(actual, predicted) {
  const mean = actual.reduce((s, v) => s + v, 0) / actual.length;
  const ssRes = actual.reduce((s, y, i) => s + Math.pow(y - predicted[i], 2), 0);
  const ssTot = actual.reduce((s, y) => s + Math.pow(y - mean, 2), 0);
  return ssTot === 0 ? 0 : 1 - ssRes / ssTot;
}

function polyfit(x, y, degree) {
  const n = x.length;
  if (n < degree + 1) return null;
  const A = Array.from({ length: n }, (_, i) => Array.from({ length: degree + 1 }, (_, d) => Math.pow(x[i], d)));
  const AT = A[0].map((_, c) => A.map(row => row[c]));
  const ATA = Array(degree + 1).fill().map(() => Array(degree + 1).fill(0));
  const ATy = Array(degree + 1).fill(0);
  for (let i = 0; i <= degree; i++) {
    for (let k = 0; k < n; k++) {
      ATy[i] += AT[i][k] * y[k];
      for (let j = 0; j <= degree; j++) ATA[i][j] += AT[i][k] * A[k][j];
    }
  }
  const aug = ATA.map((row, i) => [...row, ATy[i]]);
  for (let i = 0; i <= degree; i++) {
    let max = i;
    for (let k = i + 1; k <= degree; k++) if (Math.abs(aug[k][i]) > Math.abs(aug[max][i])) max = k;
    [aug[i], aug[max]] = [aug[max], aug[i]];
    for (let k = i + 1; k <= degree; k++) {
      const f = aug[k][i] / aug[i][i];
      for (let j = i; j <= degree + 1; j++) aug[k][j] -= f * aug[i][j];
    }
  }
  const coeffs = Array(degree + 1).fill(0);
  for (let i = degree; i >= 0; i--) {
    let sum = aug[i][degree + 1];
    for (let j = i + 1; j <= degree; j++) sum -= aug[i][j] * coeffs[j];
    coeffs[i] = sum / aug[i][i];
  }
  return coeffs.every(c => isFinite(c) && Math.abs(c) < 1e8) ? coeffs : null;
}

function expFit(x, y) {
  const n = x.length;
  let sx = 0, sy = 0, sxy = 0, sx2 = 0;
  for (let i = 0; i < n; i++) {
    const lnY = Math.log(y[i]);
    sx += x[i]; sy += lnY; sxy += x[i] * lnY; sx2 += x[i] * x[i];
  }
  const b = (n * sxy - sx * sy) / (n * sx2 - sx * sx);
  const a = Math.exp((sy - b * sx) / n);
  return isFinite(a) && isFinite(b) && Math.abs(b) < 5 ? { a, b } : null;
}

function fitAllModels(x, y) {
  const models = [];
  const quad = polyfit(x, y, 2);
  if (quad) {
    const pred = x.map(xi => quad.reduce((s, c, d) => s + c * Math.pow(xi, d), 0));
    models.push({ name: '二次多项式', r2: calculateRSquared(y, pred), predict: xi => quad.reduce((s, c, d) => s + c * Math.pow(xi, d), 0), formula: `y = ${quad.map((c,i)=> c.toFixed(i===0?2:6)+(i>0?'x^'+i:'')).join(' + ')}` });
  }
  const cubic = polyfit(x, y, 3);
  if (cubic) {
    const pred = x.map(xi => cubic.reduce((s, c, d) => s + c * Math.pow(xi, d), 0));
    models.push({ name: '三次多项式', r2: calculateRSquared(y, pred), predict: xi => cubic.reduce((s, c, d) => s + c * Math.pow(xi, d), 0), formula: `y = ${cubic.map((c,i)=> c.toFixed(i===0?2:6)+(i>0?'x^'+i:'')).join(' + ')}` });
  }
  if (y.every(v => v > 0)) {
    const expModel = expFit(x, y);
    if (expModel) {
      const pred = x.map(xi => expModel.a * Math.exp(expModel.b * xi));
      models.push({ name: '指数模型', r2: calculateRSquared(y, pred), predict: xi => expModel.a * Math.exp(expModel.b * xi), formula: `y = ${expModel.a.toFixed(2)} * exp(${expModel.b.toFixed(6)} * x)` });
    }
  }
  if (x.every(v => v > 0)) {
    const lnX = x.map(Math.log);
    const linLog = polyfit(lnX, y, 1);
    if (linLog) {
      const pred = x.map(xi => linLog[0] + linLog[1] * Math.log(xi));
      models.push({ name: '对数模型', r2: calculateRSquared(y, pred), predict: xi => xi > 0 ? linLog[0] + linLog[1] * Math.log(xi) : 0, formula: `y = ${linLog[0].toFixed(2)} + ${linLog[1].toFixed(4)} * ln(x)` });
    }
  }
  if (x.every(v => v > 0) && y.every(v => v > 0)) {
    const lnX = x.map(Math.log), lnY = y.map(Math.log);
    const powerFit = polyfit(lnX, lnY, 1);
    if (powerFit) {
      const a = Math.exp(powerFit[0]), b = powerFit[1];
      const pred = x.map(xi => a * Math.pow(xi, b));
      models.push({ name: '幂函数模型', r2: calculateRSquared(y, pred), predict: xi => xi > 0 ? a * Math.pow(xi, b) : 0, formula: `y = ${a.toFixed(2)} * x^${b.toFixed(4)}` });
    }
  }
  const K = Math.max(...y) * 1.2;
  if (y.every(v => v > 0 && v < K)) {
    const transY = y.map(v => Math.log(K / v - 1));
    const logFit = polyfit(x, transY, 1);
    if (logFit && logFit[1] !== 0) {
      const r = logFit[1], x0 = -logFit[0] / r;
      const pred = x.map(xi => K / (1 + Math.exp(-r * (xi - x0))));
      models.push({ name: '逻辑斯蒂 (S型)', r2: calculateRSquared(y, pred), predict: xi => K / (1 + Math.exp(-r * (xi - x0))), formula: `y = ${K.toFixed(0)} / (1 + exp(-${r.toFixed(4)} * (x - ${x0.toFixed(2)})))` });
    }
  }
  return models;
}

function performCurvePrediction() {
  if (dataPoints.length < 3) {
    alert('至少需要3个数据点');
    return;
  }
  const years = dataPoints.map(p => p.year);
  const values = dataPoints.map(p => p.value);
  const forecastYears = parseInt(forecastYearsInput.value) || 25;
  const modelChoice = modelSelect.value;

  const allModels = fitAllModels(years, values);
  if (allModels.length === 0) {
    resultContent.innerHTML = '<p style="color:red;">❌ 当前数据无法拟合任何模型</p>';
    return;
  }

  let selectedModel;
  if (modelChoice === 'auto') {
    allModels.sort((a, b) => b.r2 - a.r2);
    selectedModel = allModels[0];
  } else {
    const map = { quadratic: '二次多项式', cubic: '三次多项式', exponential: '指数模型', logarithmic: '对数模型', power: '幂函数模型', logistic: '逻辑斯蒂 (S型)' };
    selectedModel = allModels.find(m => m.name === map[modelChoice]);
    if (!selectedModel) return alert('所选模型无法拟合');
  }

  const lastYear = years[years.length - 1];
  const futureX = Array.from({ length: forecastYears }, (_, i) => lastYear + i + 1);
  const futureY = futureX.map(x => Math.max(0, selectedModel.predict(x)));

  const traceHist = { x: years, y: values, mode: 'lines+markers', name: '历史数据', line: { color: '#2c7da0' } };
  const traceFit = { x: years, y: years.map(selectedModel.predict), mode: 'lines', name: '拟合曲线', line: { dash: 'dot', color: '#6c757d' } };
  const tracePred = { x: futureX, y: futureY, mode: 'lines+markers', name: '预测值', line: { dash: 'dash', color: '#e67e22' } };

  const layout = { title: `曲线预测 (${selectedModel.name})  R² = ${selectedModel.r2.toFixed(4)}`, xaxis: { title: '年份' }, yaxis: { title: '人口', tickformat: ',.0f' } };

  let html = `<div id="chartDiv" style="height:420px;"></div>
    <div style="margin-top:1rem;"><b>🏆 模型：</b>${selectedModel.name} | <b>R²：</b>${selectedModel.r2.toFixed(4)}<br><b>📐 公式：</b>${selectedModel.formula}</div>
    <div class="table-scroll" style="margin-top:1rem;">
      <table class="result-table">
        <thead><tr><th>年份</th><th>预测人口</th></tr></thead>
        <tbody>
          ${futureX.map((x, i) => `<tr><td>${x}</td><td>${Math.round(futureY[i]).toLocaleString()}</td></tr>`).join('')}
        </tbody>
      </table>
    </div>`;
  resultContent.innerHTML = html;
  setTimeout(() => Plotly.newPlot('chartDiv', [traceHist, traceFit, tracePred], layout, { responsive: true }), 0);
}

// ================== 事件绑定 ==================
addRowBtn.addEventListener('click', addDataPoint);
loadSampleBtn.addEventListener('click', loadSampleData);
clearAllBtn.addEventListener('click', () => { dataPoints = []; renderTable(); });
loadFromApiBtn.addEventListener('click', loadFromApi);
curvePredictBtn.addEventListener('click', performCurvePrediction);
multiFactorPredictBtn.addEventListener('click', performMultiFactorPrediction);

window.addEventListener('DOMContentLoaded', init);