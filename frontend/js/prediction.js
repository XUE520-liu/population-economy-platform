axios.defaults.baseURL = API.BASE;

// ----- DOM 引用（安全获取，可能为 null） -----
const predictGlobalBtn = document.getElementById('predictGlobalBtn');
const globalResultDiv = document.getElementById('globalResult');
const countryMultiSelect = document.getElementById('countryMultiSelect');
const forecastYearsInput = document.getElementById('forecastYears');
const predictMultiBtn = document.getElementById('predictMultiBtn');
const multiResultDiv = document.getElementById('multiResult');

let allCountries = [];

// polyfit / expFit / evaluateModel 已抽离至 utils.js，此处直接复用。

function forecastPopulation(years, values, trainCutoff, forecastEndYear) {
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

  const validIdx = [];
  cleanY.forEach((y, i) => { if (y > trainCutoff && y <= forecastEndYear) validIdx.push(i); });
  const validX = validIdx.map(i => cleanY[i]);
  const validY = validIdx.map(i => cleanV[i]);

  const models = [];

  const quadCoeffs = polyfit(xTrain, yTrain, 2);
  if (quadCoeffs) {
    const pred = (x) => quadCoeffs.reduce((sum, c, d) => sum + c * Math.pow(x, d), 0);
    models.push({ name: '二次多项式', pred, coeffs: quadCoeffs });
  }

  const cubicCoeffs = polyfit(xTrain, yTrain, 3);
  if (cubicCoeffs) {
    const pred = (x) => cubicCoeffs.reduce((sum, c, d) => sum + c * Math.pow(x, d), 0);
    models.push({ name: '三次多项式', pred, coeffs: cubicCoeffs });
  }

  const exp = expFit(xTrain, yTrain);
  if (exp) {
    const pred = (x) => exp.a * Math.exp(exp.b * x);
    models.push({ name: '指数模型', pred, coeffs: [exp.a, exp.b] });
  }

  if (models.length === 0) return null;

  let bestModel = null;
  let bestScore = -Infinity;
  const evaluations = [];
  models.forEach(m => {
    const evalResult = evaluateModel(m.pred, validX, validY);
    if (evalResult && evalResult.r2 !== null) {
      evaluations.push({ ...m, ...evalResult });
      if (evalResult.r2 > bestScore) {
        bestScore = evalResult.r2;
        bestModel = { ...m, ...evalResult };
      }
    }
  });

  if (!bestModel) {
    bestModel = models.find(m => m.name === '三次多项式') || models[0];
    bestModel.mae = bestModel.rmse = bestModel.r2 = null;
  }

  const forecastX = [];
  for (let y = trainCutoff + 1; y <= forecastEndYear; y++) forecastX.push(y);
  const forecastY = forecastX.map(x => Math.max(0, bestModel.pred(x)));

  let methodDesc = `最佳模型: ${bestModel.name}`;
  if (bestModel.name === '二次多项式' || bestModel.name === '三次多项式') {
    const c = bestModel.coeffs;
    methodDesc += `\n系数: [${c.map((v, i) => v.toFixed(i === 0 ? 1 : 6)).join(', ')}]`;
  } else if (bestModel.name === '指数模型') {
    methodDesc += `\ny = ${bestModel.coeffs[0].toFixed(2)} * exp(${bestModel.coeffs[1].toFixed(6)} * x)`;
  }

  return {
    modelName: bestModel.name,
    method: methodDesc,
    trainX: xTrain, trainY: yTrain,
    forecastX, forecastY,
    validX, validY,
    predictedOnValid: bestModel.pred ? validX.map(x => bestModel.pred(x)) : [],
    metrics: bestModel.r2 !== null ? { mae: bestModel.mae, rmse: bestModel.rmse, r2: bestModel.r2 } : null,
    allModels: evaluations.slice(0, 3)
  };
}

async function fetchKeyIndicators(location) {
  try {
    const resp = await axios.get('/api/indicators', { params: { location, start_year: 2000, end_year: 2026 } });
    const cols = resp.data.columns;
    const lastIdx = resp.data.time.length - 1;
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
    const resp = await axios.get('/api/attribute-series', {
      params: { location: 'World', attribute: 'TPopulation1July', start_year: 1950, end_year: 2100 }
    });
    const { time, values } = resp.data;
    if (!time || time.length < 10) throw new Error('数据不足');

    const trainCutoff = 2026;
    const forecastEnd = 2050;

    const forecast = forecastPopulation(time, values, trainCutoff, forecastEnd);
    if (!forecast) throw new Error('所有模型均无法拟合');

    const indicators = await fetchKeyIndicators('World');

    const traces = [];
    const histIdx = time.filter(y => y <= trainCutoff).map(y => time.indexOf(y));
    traces.push({
      x: histIdx.map(i => time[i]),
      y: histIdx.map(i => values[i]),
      mode: 'lines', name: '历史 (至2026)',
      line: { color: '#2c7da0', width: 3 }
    });
    traces.push({
      x: forecast.forecastX, y: forecast.forecastY,
      mode: 'lines+markers', name: '预测 (2027‑2050)',
      line: { color: '#e67e22', width: 3, dash: 'dash' },
      marker: { size: 5 }
    });
    if (forecast.validX.length > 0) {
      traces.push({
        x: forecast.validX, y: forecast.validY,
        mode: 'markers+lines', name: '实际观测',
        line: { color: '#27ae60', width: 2 },
        marker: { size: 7, symbol: 'x' }
      });
    }

    const layout = {
      title: '🌍 全球人口预测 vs 实际 (多模型自动择优)',
      xaxis: { title: '年份' },
      yaxis: { title: '人口', tickformat: ',.0f' },
      legend: { orientation: 'h', y: 1.1 }
    };

    let html = '<div id="globalChartDiv" style="height:450px;"></div>';
    html += `<div class="info"><b>🏆 ${forecast.modelName} 最终胜出</b><br>${forecast.method.replace(/\n/g, '<br>')}</div>`;
    html += `<div>训练点数: ${forecast.trainX.length} | 验证点数: ${forecast.validX.length}</div>`;

    if (indicators) {
      html += `<div><b>近期指标：</b>
        <span class="factor-badge">CBR ${indicators.cbr?.toFixed(2)??'N/A'}‰</span>
        <span class="factor-badge">CDR ${indicators.cdr?.toFixed(2)??'N/A'}‰</span>
        <span class="factor-badge">TFR ${indicators.tfr?.toFixed(2)??'N/A'}</span>
        <span class="factor-badge">寿命 ${indicators.lex?.toFixed(1)??'N/A'}岁</span>
      </div>`;
    }

    if (forecast.metrics) {
      html += `<div style="margin-top:0.5rem;"><b>📊 验证集拟合度 (2027‑${forecastEnd})</b><br>
        MAE: ${forecast.metrics.mae.toLocaleString(undefined, {maximumFractionDigits:0})} 人<br>
        RMSE: ${forecast.metrics.rmse.toLocaleString(undefined, {maximumFractionDigits:0})} 人<br>
        R²: ${forecast.metrics.r2.toFixed(4)} 
        ${forecast.metrics.r2 > 0.99 ? '✅ 极佳' : forecast.metrics.r2 > 0.95 ? '✔️ 良好' : forecast.metrics.r2 > 0.9 ? '⚠️ 一般' : '❌ 欠拟合'}</div>`;
    }

    if (forecast.allModels && forecast.allModels.length > 1) {
      html += '<details style="margin-top:0.5rem;"><summary>📋 各模型验证对比</summary><ul>';
      forecast.allModels.forEach(m => {
        html += `<li><b>${m.name}</b>: R² = ${m.r2?.toFixed(4) ?? 'N/A'}, MAE = ${m.mae?.toLocaleString() ?? 'N/A'}</li>`;
      });
      html += '</ul></details>';
    }

    globalResultDiv.innerHTML = html;
    setTimeout(() => Plotly.newPlot('globalChartDiv', traces, layout, { responsive: true }), 0);

  } catch (err) {
    if (globalResultDiv) globalResultDiv.innerHTML = `<p style="color:red;">❌ ${err.message}</p>`;
  } finally {
    if (predictGlobalBtn) predictGlobalBtn.disabled = false;
  }
}

// ============ 多地区预测 ============
async function multiRegionPrediction() {
  if (!countryMultiSelect || !forecastYearsInput || !multiResultDiv) return;
  const selected = [...countryMultiSelect.selectedOptions].map(o => o.value);
  if (!selected.length) return alert('请至少选择一个地区');

  const inputYears = parseInt(forecastYearsInput.value) || 0;
  const trainCutoff = 2026;
  const forecastEnd = inputYears > 0 ? trainCutoff + inputYears : 2050;

  multiResultDiv.innerHTML = '<div class="loading">⏳ 并行竞标预测中...</div>';
  if (predictMultiBtn) predictMultiBtn.disabled = true;

  try {
    const promises = selected.map(async loc => {
      const resp = await axios.get('/api/attribute-series', {
        params: { location: loc, attribute: 'TPopulation1July', start_year: 1950, end_year: 2100 }
      });
      if (!resp.data || resp.data.time.length < 5) return { location: loc, error: '数据不足' };
      const forecast = forecastPopulation(resp.data.time, resp.data.values, trainCutoff, forecastEnd);
      if (!forecast) return { location: loc, error: '拟合失败' };
      const indicators = await fetchKeyIndicators(loc);
      return { location: loc, forecast, indicators };
    });

    const results = await Promise.all(promises);
    let traces = [];
    let html = '<div id="multiChartDiv" style="height:500px;"></div><div>';

    results.forEach(res => {
      if (res.error) { html += `<p>${res.location}: ❌ ${res.error}</p>`; return; }
      const { location, forecast, indicators } = res;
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

      let card = `<details><summary><b>${location}</b> (${forecast.modelName})</summary>`;
      card += `<p>${forecast.method.replace(/\n/g, '<br>')}</p>`;
      if (indicators) {
        card += `<p>近期指标: <span class="factor-badge">CBR ${indicators.cbr?.toFixed(2)??'N/A'}‰</span> ...</p>`;
      }
      if (forecast.metrics) {
        card += `<p>R²: ${forecast.metrics.r2?.toFixed(4) ?? 'N/A'}, MAE: ${forecast.metrics.mae?.toLocaleString()}</p>`;
      }
      card += '</details>';
      html += card;
    });

    html += '</div>';
    if (multiResultDiv) multiResultDiv.innerHTML = html;

    if (traces.length) {
      const layout = {
        title: `多地区预测 (训练至${trainCutoff})`,
        xaxis: { title: '年份' },
        yaxis: { title: '人口', tickformat: ',.0f' },
        legend: { orientation: 'h', y: 1.1 }
      };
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
    const { data } = await axios.get('/api/locations');
    allCountries = data.locations;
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