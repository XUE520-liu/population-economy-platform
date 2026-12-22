
'use strict';
const loading = document.getElementById('loadingOverlay');
const cidErr = document.getElementById('cidErr');

let provinces = [];
let indMeta = {};
const radarChart = labInitChart(document.getElementById('cidRadar'));
const histChart = labInitChart(document.getElementById('cidHistory'));

/* ------------------------------ init ------------------------------ */
(async function init() {
  loading.style.display = 'flex';
  try {
    const [provList, indData] = await Promise.all([
      labGetProvinces(), labGetIndicators()
    ]);
    provinces = provList;
    (indData.indicators || []).forEach(i => { indMeta[i.key] = i; });

    labFillSelect(document.getElementById('provinceSelect'),
      provinces.map(p => ({ value: p.code, label: p.name })), null);
    document.getElementById('provinceSelect').value = '440000';
    document.getElementById('srcNote').textContent = LAB_DATA_SOURCE;
    await loadProfile();
  } catch (err) {
    labShowError(cidErr, err);
  } finally {
    loading.style.display = 'none';
  }
})();

document.getElementById('provinceSelect').addEventListener('change', loadProfile);

async function loadProfile() {
  labClearError(cidErr);
  const code = document.getElementById('provinceSelect').value;
  loading.style.display = 'flex';
  try {
    const data = await labGet(API.BASE + API.LAB.PROFILE(code));
    renderProfile(data);
  } catch (err) {
    labShowError(cidErr, err);
  } finally {
    loading.style.display = 'none';
  }
}

function rankBadge(rankInfo) {
  if (!rankInfo) return '';
  const top3 = rankInfo.rank <= 3 ? ' top' : '';
  return '<span class="rank-badge' + top3 + '">第 ' + rankInfo.rank + ' / ' +
    rankInfo.of + '</span>';
}

function renderProfile(p) {
  document.getElementById('idName').textContent = p.province_name;
  document.getElementById('idCode').textContent = '区划代码 ' + p.province_code;
  document.getElementById('idYear').textContent =
    '数据截至 ' + p.latest_year + ' 年';

  /* radar */
  const dims = p.radar.map(r => ({
    name: (indMeta[r.indicator] ? indMeta[r.indicator].short : r.indicator),
    score: r.score,
    valueLabel: labFmt(r.value, indMeta[r.indicator] ? indMeta[r.indicator].unit : '')
  }));
  radarChart.setOption(labRadarOption({ dims: dims, name: p.province_name }), true);

  /* stat tiles (radar dims first, then any other indicator) */
  const keys = p.radar.map(r => r.indicator).concat(
    Object.keys(indMeta).filter(k => !p.radar.some(r => r.indicator === k)
      && p.latest_values[k] != null));
  document.getElementById('statGrid').innerHTML = keys.map(k => {
    const meta = indMeta[k] || {};
    const v = p.latest_values[k];
    const yr = p.latest_years[k];
    const mean = p.mean_5y[k];
    return '<div class="stat-tile">' +
      '<div class="stat-label">' + (meta.label || k) + '</div>' +
      '<div class="stat-value">' + labFmt(v, meta.unit) + '</div>' +
      '<div class="stat-meta">' + yr + ' 年值' + rankBadge(p.rank[k]) + '</div>' +
      (mean != null ? '<div class="stat-meta">近 5 年均值：' +
        labFmt(mean, meta.unit) + '</div>' : '') +
      '</div>';
  }).join('');

  /* history: pop_total (left axis) + gdp (right axis) */
  const hist = p.history || [];
  const years = hist.map(h => h.year);
  histChart.setOption({
    animationDuration: 400,
    tooltip: { trigger: 'axis' },
    legend: { top: 0, textStyle: { fontSize: 12 } },
    grid: { left: 70, right: 76, top: 34, bottom: 40 },
    xAxis: { type: 'category', boundaryGap: false, data: years, axisLabel: { fontSize: 11 } },
    yAxis: [
      { type: 'value', scale: true, name: '常住人口',
        axisLabel: { fontSize: 10, formatter: labAxisFmt },
        splitLine: { lineStyle: { color: '#eef2f7' } } },
      { type: 'value', scale: true, name: 'GDP',
        axisLabel: { fontSize: 10, formatter: labAxisFmt },
        splitLine: { show: false } }
    ],
    series: [
      { name: '常住人口（万人）', type: 'line', smooth: true, symbol: 'none',
        data: hist.map(h => h.pop_total),
        lineStyle: { width: 2.5, color: '#2c7da0' },
        itemStyle: { color: '#2c7da0' },
        areaStyle: { color: 'rgba(44,125,160,0.07)' } },
      { name: '地区生产总值（亿元）', type: 'line', smooth: true, symbol: 'none',
        yAxisIndex: 1, data: hist.map(h => h.gdp),
        lineStyle: { width: 2.5, color: '#e67e22' },
        itemStyle: { color: '#e67e22' } }
    ]
  }, true);

  document.getElementById('resultCard').style.display = 'block';
  document.getElementById('historyCard').style.display = 'block';
  radarChart.resize();
  histChart.resize();
}
