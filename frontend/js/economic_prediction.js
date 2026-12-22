// ==================== economic_prediction.js —— 经济指标预测页面 ====================
// 使用 /api/economy/* 端点实现：国家选择、指标查询、多方法预测、趋势可视化

axios.defaults.baseURL = API.BASE;

// ----- DOM 引用 -----
const locationSelect = document.getElementById('econLocationSelect');
const indicatorSelect = document.getElementById('econIndicatorSelect');
const startYearInput = document.getElementById('econStartYear');
const endYearInput = document.getElementById('econEndYear');
const forecastStepsInput = document.getElementById('econForecastSteps');
const methodSelect = document.getElementById('econMethodSelect');
const windowInput = document.getElementById('econWindow');
const queryBtn = document.getElementById('econQueryBtn');
const compareBtn = document.getElementById('econCompareBtn');
const statusDiv = document.getElementById('econStatus');
const loadingOverlay = document.getElementById('loadingOverlay');

// 指标显示名映射
const INDICATOR_LABELS = {
  'GDP_current_USD': 'GDP (当前美元)',
  'GDP_per_capita_current_USD': '人均 GDP (当前美元)',
  'GDP_growth_pct': 'GDP 年增长率 (%)',
};

const ALL_METHODS = ['auto', 'simple', 'weighted', 'linear', 'poly', 'recent', 'reversion', 'hybrid'];
const METHOD_LABELS = {
  'auto': '自动择优', 'simple': '简单平均', 'weighted': '加权平均',
  'linear': '线性回归', 'poly': '多项式回归', 'recent': '近期偏好',
  'reversion': '均值回归', 'hybrid': '混合方法',
};

// ----- Loading 控制 -----
function showLoading(show) {
  if (loadingOverlay) loadingOverlay.style.display = show ? 'flex' : 'none';
}

function showStatus(msg) {
  if (statusDiv) statusDiv.textContent = msg;
}

// ==================== API 请求 ====================
async function fetchCountries() {
  const res = await axios.get(getEconomyUrl('COUNTRIES'));
  return res.data.data.countries || [];
}

async function fetchIndicators(country, startYear, endYear) {
  const res = await axios.get(getEconomyUrl('COUNTRY_INDICATORS'), {
    params: { country, start_year: startYear, end_year: endYear }
  });
  return res.data.data;
}

async function fetchForecast(country, indicator, steps, method, window) {
  const res = await axios.get(getEconomyUrl('FORECAST'), {
    params: { country, indicator, steps, method, window }
  });
  return res.data.data;
}

// ==================== 初始化国家列表 ====================
async function initCountries() {
  try {
    const countries = await fetchCountries();
    locationSelect.innerHTML = '';
    countries.forEach(c => {
      const opt = document.createElement('option');
      opt.value = c;
      opt.textContent = c;
      locationSelect.appendChild(opt);
    });
    // 默认选 China
    const chinaOpt = [...locationSelect.options].find(o => o.value === 'China');
    if (chinaOpt) chinaOpt.selected = true;
  } catch (err) {
    showStatus('❌ 加载国家列表失败: ' + err.message);
  }
}

// ==================== 数字格式化 ====================
function formatNum(v) {
  if (v == null || isNaN(v)) return 'N/A';
  const abs = Math.abs(v);
  if (abs >= 1e12) return (v / 1e12).toFixed(2) + ' 万亿';
  if (abs >= 1e8) return (v / 1e8).toFixed(2) + ' 亿';
  if (abs >= 1e4) return (v / 1e4).toFixed(2) + ' 万';
  return v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function formatGrowthRate(vals) {
  if (!vals || vals.length < 2) return 'N/A';
  const first = vals[0], last = vals[vals.length - 1];
  if (!first || !last || first <= 0) return 'N/A';
  const years = vals.length - 1;
  const cagr = (Math.pow(last / first, 1 / years) - 1) * 100;
  return cagr >= 0 ? '+' + cagr.toFixed(2) + '%' : cagr.toFixed(2) + '%';
}

// ==================== 主查询 + 预测 ====================
async function queryAndForecast() {
  const country = locationSelect.value;
  const indicator = indicatorSelect.value;
  const startYear = parseInt(startYearInput.value);
  const endYear = parseInt(endYearInput.value);
  const steps = parseInt(forecastStepsInput.value);
  const method = methodSelect.value;
  const window = parseInt(windowInput.value);

  if (!country) { showStatus('❌ 请选择国家'); return; }

  queryBtn.disabled = true;
  showLoading(true);
  showStatus('⏳ 查询数据并预测中...');

  try {
    // 并行获取历史数据和预测
    const [histData, forecastData] = await Promise.all([
      fetchIndicators(country, startYear, endYear),
      fetchForecast(country, indicator, steps, method, window),
    ]);

    renderMainChart(histData, forecastData, indicator);
    renderResultTable(histData, forecastData, indicator);
    renderOverview(histData);
    renderSummary(histData);

    // 显示方法徽章
    const badge = document.getElementById('methodBadge');
    if (badge) {
      const methodName = forecastData.method || method;
      const label = METHOD_LABELS[methodName] || methodName;
      badge.innerHTML = `<span class="dot"></span>预测方法：${label}${forecastData.error ? ' · ❌ ' + forecastData.error : ''}`;
      badge.style.display = 'flex';
    }

    document.getElementById('resultCard').style.display = '';
    document.getElementById('overviewArea').style.display = '';
    showStatus('✅ 查询完成');
  } catch (err) {
    showStatus('❌ ' + (err.response?.data?.detail || err.message));
    document.getElementById('resultCard').style.display = 'none';
    document.getElementById('overviewArea').style.display = 'none';
  } finally {
    queryBtn.disabled = false;
    showLoading(false);
  }
}

// ==================== 主图表：历史 + 预测 ====================
function renderMainChart(histData, forecastData, indicator) {
  const el = document.getElementById('econChart');
  if (!el) return;

  const label = INDICATOR_LABELS[indicator] || indicator;
  const years = histData.years || [];
  const values = (histData.columns || {})[indicator] || [];

  const traces = [];

  // 历史数据
  if (years.length > 0) {
    traces.push({
      x: years, y: values, type: 'scatter', mode: 'lines+markers',
      name: `历史 ${label}`, line: { color: '#2c7da0', width: 3 }, marker: { size: 5 },
    });
  }

  // 预测数据
  const fcYears = forecastData.forecast_years || [];
  const fcValues = forecastData.forecast_values || [];
  if (fcYears.length > 0) {
    // 连接线：从最后一个历史点到第一个预测点
    if (years.length > 0 && values.length > 0) {
      traces.push({
        x: [years[years.length - 1], fcYears[0]],
        y: [values[values.length - 1], fcValues[0]],
        type: 'scatter', mode: 'lines', name: '衔接',
        line: { color: '#e67e22', width: 2, dash: 'dot' }, showlegend: false,
      });
    }
    traces.push({
      x: fcYears, y: fcValues, type: 'scatter', mode: 'lines+markers',
      name: `预测 ${label}`, line: { color: '#e67e22', width: 3, dash: 'dash' },
      marker: { size: 7, color: '#e67e22' },
    });
  }

  const layout = {
    title: `${histData.location} · ${label} 趋势与预测`,
    xaxis: { title: { text: '年份', standoff: 10 }, automargin: true },
    yaxis: { title: { text: label, standoff: 8 }, tickformat: ',.0f', automargin: true },
    legend: { orientation: 'h', y: 1.12 },
    hovermode: 'x unified', margin: { l: 130, r: 40, t: 60, b: 50 },
  };
  loadPlotly()
    .then(() => Plotly.newPlot(el, traces, layout, { responsive: true }))
    .catch((err) => { el.innerHTML = `<p style="color:#c0392b;">❌ ${err.message}</p>`; });
}

// ==================== 结果表格 ====================
function renderResultTable(histData, forecastData, indicator) {
  const head = document.getElementById('resultTableHead');
  const body = document.getElementById('resultTableBody');
  if (!head || !body) return;

  const label = INDICATOR_LABELS[indicator] || indicator;
  const years = histData.years || [];
  const values = (histData.columns || {})[indicator] || [];
  const fcYears = forecastData.forecast_years || [];
  const fcValues = forecastData.forecast_values || [];

  // 表头
  const allYears = [...years, ...fcYears];
  const yearHeader = allYears.map(y => `<th>${y}</th>`).join('');
  head.innerHTML = `<tr><th>指标</th>${yearHeader}</tr>`;

  // 历史行
  const histCells = years.map((y, i) => {
    const v = values[i];
    return `<td>${v != null ? formatNum(v) : '—'}</td>`;
  }).join('');

  // 预测行
  const fcCells = fcYears.map((y, i) => {
    const v = fcValues[i];
    return `<td style="color:#e67e22;font-weight:600;">${v != null ? formatNum(v) : '—'}</td>`;
  }).join('');

  // 空白填充（历史行中的预测列）
  const emptyFc = fcYears.map(() => '<td style="background:#f8faff;"></td>').join('');
  const emptyHist = years.map(() => '<td style="background:#f8faff;"></td>').join('');

  body.innerHTML = `
    <tr><td><b>历史 ${label}</b></td>${histCells}${emptyFc}</tr>
    <tr><td><b style="color:#e67e22;">预测 ${label}</b></td>${emptyHist}${fcCells}</tr>
  `;
}

// ==================== 全指标趋势图 ====================
function renderOverview(histData) {
  const el = document.getElementById('overviewChart');
  if (!el) return;

  const years = histData.years || [];
  const columns = histData.columns || {};
  const indicators = Object.keys(INDICATOR_LABELS);
  const colors = ['#2c7da0', '#27ae60', '#e67e22'];
  const traces = [];

  indicators.forEach((key, i) => {
    const vals = columns[key];
    if (!vals || vals.length === 0) return;
    // 为不同量级的指标使用不同 y 轴
    traces.push({
      x: years, y: vals, type: 'scatter', mode: 'lines+markers',
      name: INDICATOR_LABELS[key], line: { color: colors[i], width: 2 },
      yaxis: i === 0 ? 'y' : 'y2',
    });
  });

  const layout = {
    title: `${histData.location} · 经济指标全景`,
    xaxis: { title: { text: '年份', standoff: 10 }, automargin: true },
    yaxis: { title: { text: 'GDP / 人均GDP', standoff: 8 }, tickformat: ',.0f', automargin: true },
    yaxis2: { title: { text: '增长率 (%)', standoff: 8 }, overlaying: 'y', side: 'right', automargin: true },
    legend: { orientation: 'h', y: 1.15 },
    hovermode: 'x unified', margin: { l: 130, r: 90, t: 60, b: 50 },
  };
  loadPlotly()
    .then(() => Plotly.newPlot(el, traces, layout, { responsive: true }))
    .catch((err) => { el.innerHTML = `<p style="color:#c0392b;">❌ ${err.message}</p>`; });
}

// ==================== 指标摘要表 ====================
function renderSummary(histData) {
  const body = document.getElementById('summaryTableBody');
  if (!body) return;

  const columns = histData.columns || {};
  let html = '';
  Object.entries(INDICATOR_LABELS).forEach(([key, label]) => {
    const vals = (columns[key] || []).filter(v => v != null && !isNaN(v));
    if (vals.length === 0) return;
    const latest = vals[vals.length - 1];
    const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
    const trend = vals[vals.length - 1] > vals[0] ? '📈 上升' : '📉 下降';
    html += `<tr>
      <td style="text-align:left;font-weight:600;">${label}</td>
      <td>${formatNum(latest)}</td>
      <td>${formatNum(avg)}</td>
      <td>${trend}</td>
    </tr>`;
  });
  body.innerHTML = html || '<tr><td colspan="4" class="placeholder">暂无数据</td></tr>';
}

// ==================== 多方法对比 ====================
async function compareMethods() {
  const country = locationSelect.value;
  const indicator = indicatorSelect.value;
  const steps = parseInt(forecastStepsInput.value);
  const window = parseInt(windowInput.value);

  if (!country) { showStatus('❌ 请选择国家'); return; }

  compareBtn.disabled = true;
  showLoading(true);
  showStatus('⏳ 多方法对比预测中...');

  try {
    const label = INDICATOR_LABELS[indicator] || indicator;

    // 并行请求所有方法
    const promises = ALL_METHODS.map(m =>
      fetchForecast(country, indicator, steps, m, window).then(d => ({ method: m, data: d }))
    );
    const results = await Promise.all(promises);

    // 渲染对比表
    const body = document.getElementById('compareTableBody');
    let tableHtml = '';
    const chartTraces = [];
    const validResults = results.filter(r => r.data.forecast_values && r.data.forecast_values.length > 0);

    validResults.forEach(r => {
      const fcVals = r.data.forecast_values;
      const lastVal = fcVals[fcVals.length - 1];
      const growth = formatGrowthRate(fcVals);
      const trend = fcVals[fcVals.length - 1] > fcVals[0] ? '📈' : '📉';
      const mLabel = METHOD_LABELS[r.method] || r.method;
      const isAuto = r.method === 'auto';
      tableHtml += `<tr${isAuto ? ' style="background:#dceaf3;font-weight:600;"' : ''}>
        <td>${mLabel}${isAuto ? ' ⭐' : ''}</td>
        <td>${formatNum(lastVal)}</td>
        <td>${trend}</td>
        <td>${growth}</td>
      </tr>`;

      // 对比图：每个方法一条预测线
      const color = isAuto ? '#e74c3c' : null;
      chartTraces.push({
        x: r.data.forecast_years, y: fcVals, type: 'scatter', mode: 'lines+markers',
        name: mLabel, line: { width: isAuto ? 4 : 2, dash: isAuto ? 'dash' : 'solid' },
        marker: { size: isAuto ? 8 : 5 },
      });
    });

    body.innerHTML = tableHtml || '<tr><td colspan="4" class="placeholder">暂无预测数据</td></tr>';

    // 对比图
    if (chartTraces.length > 0) {
      const layout = {
        title: `${country} · ${label} · 多方法预测对比`,
        xaxis: { title: { text: '年份', standoff: 10 }, automargin: true },
        yaxis: { title: { text: label, standoff: 8 }, tickformat: ',.0f', automargin: true },
        legend: { orientation: 'h', y: 1.12 },
        margin: { l: 130, r: 40, t: 60, b: 50 },
      };
      await loadPlotly();
      Plotly.newPlot('compareChart', chartTraces, layout, { responsive: true });
    }

    document.getElementById('compareCard').style.display = '';
    showStatus(`✅ ${validResults.length} 种方法对比完成`);
  } catch (err) {
    showStatus('❌ 对比失败: ' + (err.response?.data?.detail || err.message));
  } finally {
    compareBtn.disabled = false;
    showLoading(false);
  }
}

// ==================== 事件绑定 ====================
if (queryBtn) queryBtn.addEventListener('click', queryAndForecast);
if (compareBtn) compareBtn.addEventListener('click', compareMethods);

// 页面加载时初始化
initCountries();

// ============ 下载按钮初始化 ============
if (typeof DownloadUtil !== 'undefined') {
  var econDlContainer = document.getElementById('econDownloadBtns');
  if (econDlContainer) {
    DownloadUtil.createButtons(econDlContainer, function () {
      var charts = [];
      var main = document.getElementById('econChart');
      if (main && main.children.length) charts.push({ plotly: true, gd: main });
      var cmp = document.getElementById('compareChart');
      if (cmp && cmp.children.length) charts.push({ plotly: true, gd: cmp });
      return charts.length ? charts : null;
    }, {
      chartType: 'plotly',
      pageSource: '经济指标预测',
      getImageName: function () { return '经济指标预测图'; },
      getPDFName: function () { return '经济指标预测报告'; },
      getTitleFn: function () { return '经济指标预测报告'; },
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
}
