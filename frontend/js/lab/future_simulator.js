
'use strict';
const loading = document.getElementById('loadingOverlay');
const runErr = document.getElementById('runErr');

let provinces = [];
let paramMeta = {};               // ind key -> {label, short, unit, kind, ...}
let targetMeta = {};              // key -> meta from /indicators
let scenario = {};                // ind -> delta (non-zero only)
let presets = [];
const fcChart = labInitChart(document.getElementById('fcChart'));

/* ------------------------------ init ------------------------------ */
(async function init() {
  loading.style.display = 'flex';
  try {
    const [provList, params, indData, presetData] = await Promise.all([
      labGetProvinces(),
      labGet(getUrl('LAB', 'FORECAST_PARAMS')),
      labGetIndicators(),
      labGet(getUrl('LAB', 'FORECAST_PRESETS'))
    ]);
    provinces = provList;
    presets = presetData.presets || [];
    paramMeta = {};
    (params.adjustable || []).forEach(a => { paramMeta[a.key] = a; });
    (indData.indicators || []).forEach(i => { targetMeta[i.key] = i; });

    labFillSelect(document.getElementById('provinceSelect'),
      provinces.map(p => ({ value: p.code, label: p.name })), null);
    document.getElementById('provinceSelect').value = '440000';

    labFillSelect(document.getElementById('targetSelect'),
      (params.targets || []).filter(t => targetMeta[t])
        .map(t => ({ value: t, label: targetMeta[t].label + '（' + targetMeta[t].unit + '）' })), null);

    document.getElementById('horizonVal').textContent =
      document.getElementById('horizon').value;
    buildPresets();
    buildSliders();
    document.getElementById('disclaimerBox').appendChild(
      labDisclaimerBanner(LAB_DISCLAIMER_FORECAST));
    document.getElementById('srcNote').textContent = LAB_DATA_SOURCE;
  } catch (err) {
    labShowError(runErr, err);
  } finally {
    loading.style.display = 'none';
  }
})();

function buildPresets() {
  const row = document.getElementById('presetRow');
  row.innerHTML = '';
  presets.forEach((p, idx) => {
    const btn = document.createElement('button');
    btn.className = 'ghost preset' + (idx === 0 ? ' on' : '');
    btn.textContent = p.name;
    btn.title = p.description;
    btn.addEventListener('click', () => applyPreset(p.key));
    btn.dataset.key = p.key;
    row.appendChild(btn);
  });
}

function applyPreset(key) {
  const p = presets.find(x => x.key === key);
  if (!p) return;
  scenario = Object.assign({}, p.scenario || {});
  document.querySelectorAll('.preset').forEach(b =>
    b.classList.toggle('on', b.dataset.key === key));
  refreshSliderUI();
}

function buildSliders() {
  const grid = document.getElementById('sliderGrid');
  grid.innerHTML = '';
  Object.keys(paramMeta).forEach(key => {
    const m = paramMeta[key];
    const card = document.createElement('div');
    card.className = 'slider-card';
    card.innerHTML =
      '<div class="slider-head"><span class="slider-name">' + m.label + '</span>' +
      '<span class="slider-kind">' + (m.kind === 'rate' ? '水平偏移' : '增速偏移') + '</span></div>' +
      '<div class="slider-val" id="sv_' + key + '"></div>' +
      '<input type="range" id="sl_' + key + '" min="' + m.delta_range[0] +
      '" max="' + m.delta_range[1] + '" step="' + m.step + '" value="0" />';
    grid.appendChild(card);
    const input = card.querySelector('input');
    input.addEventListener('input', () => {
      const v = parseFloat(input.value);
      if (v === 0) delete scenario[key]; else scenario[key] = v;
      document.querySelectorAll('.preset').forEach(b => b.classList.remove('on'));
      refreshSliderUI();
    });
  });
  refreshSliderUI();
}

function refreshSliderUI() {
  Object.keys(paramMeta).forEach(key => {
    const m = paramMeta[key];
    const input = document.getElementById('sl_' + key);
    const valEl = document.getElementById('sv_' + key);
    if (!input) return;
    const v = scenario[key] || 0;
    input.value = String(v);
    const dir = v > 0 ? '↑+' : (v < 0 ? '' : '');
    valEl.innerHTML = '偏移 <b>' + dir + v + '</b>　' +
      '<span class="muted">' + m.delta_meaning + '</span>';
  });
}

document.getElementById('horizon').addEventListener('input', (e) => {
  document.getElementById('horizonVal').textContent = e.target.value;
});

document.getElementById('resetBtn').addEventListener('click', () => {
  scenario = {};
  refreshSliderUI();
  document.querySelectorAll('.preset').forEach((b, i) =>
    b.classList.toggle('on', i === 0));
});

/* ------------------------------- run ------------------------------- */
document.getElementById('runBtn').addEventListener('click', runSim);

async function runSim() {
  labClearError(runErr);
  loading.style.display = 'flex';
  try {
    const payload = {
      province: document.getElementById('provinceSelect').value,
      target: document.getElementById('targetSelect').value,
      horizon: parseInt(document.getElementById('horizon').value, 10),
      scenario: scenario
    };
    const data = await labPost(getUrl('LAB', 'FORECAST_RUN'), payload);
    renderResult(data);
  } catch (err) {
    labShowError(runErr, err);
  } finally {
    loading.style.display = 'none';
  }
}

function renderResult(data) {
  const meta = targetMeta[data.target] || {};
  const histResp = seriesForHistory(data.province_code, data.target);
  histResp.then(hist => {
    const histYears = hist.map(r => r.year);
    const histValues = hist.map(r => r[data.target]);
    fcChart.setOption(labBandOption({
      histYears: histYears.slice(-15),
      histValues: histValues.slice(-15),
      fcYears: data.series.map(r => r.year),
      p10: data.series.map(r => r.p10),
      p50: data.series.map(r => r.p50),
      p90: data.series.map(r => r.p90),
      name: meta.label || data.target,
      unit: meta.unit || ''
    }), true);
  }).catch(() => {
    fcChart.setOption(labBandOption({
      histYears: [], histValues: [],
      fcYears: data.series.map(r => r.year),
      p10: data.series.map(r => r.p10),
      p50: data.series.map(r => r.p50),
      p90: data.series.map(r => r.p90),
      name: meta.label || data.target,
      unit: meta.unit || ''
    }), true);
  });

  const tbody = document.getElementById('fcTableBody');
  tbody.innerHTML = data.series.map(r =>
    '<tr><td>' + r.year + '</td><td>' + labFmt(r.p10, meta.unit) +
    '</td><td><b>' + labFmt(r.p50, meta.unit) + '</b></td><td>' +
    labFmt(r.p90, meta.unit) + '</td></tr>').join('');

  const bt = data.backtest || {};
  const qBox = document.getElementById('qualityBox');
  if (bt.years) {
    qBox.style.display = 'block';
    qBox.innerHTML = '模型回测（' + bt.years + ' 年留出验证，n=' + bt.n_test +
      '）：R² = <b>' + bt.r2 + '</b>　·　平均绝对误差 = <b>' +
      bt.mae.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) +
      '</b>　·　P10-P90 区间覆盖率 = <b>' +
      (bt.coverage_p10_p90 * 100).toFixed(1) + '%</b>' +
      '<br/><span class="muted">区间覆盖率为历史回测值，不代表未来保证。</span>';
  } else {
    qBox.style.display = 'none';
  }
  document.getElementById('resultCard').style.display = 'block';
  fcChart.resize();
}

async function seriesForHistory(code, target) {
  const data = await labGet(getUrl('LAB', 'TIMEMACHINE')
    + '?province=' + code + '&indicators=' + target);
  return data.series;
}
