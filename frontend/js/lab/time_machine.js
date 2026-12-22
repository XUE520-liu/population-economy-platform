
'use strict';
const loading = document.getElementById('loadingOverlay');
const tmErr = document.getElementById('tmErr');
const snapErr = document.getElementById('snapErr');

let provinces = [];
let indMeta = {};                 // key -> {label, short, unit}
let selectedInds = ['gdp', 'pop_total'];
let seriesData = null;            // {years: [], values: {ind: {year->v}}}
let playTimer = null;
let snapTimer = null;
const tmChart = labInitChart(document.getElementById('tmChart'));
const snapChart = labInitChart(document.getElementById('snapChart'));

/* ------------------------------ init ------------------------------ */
(async function init() {
  loading.style.display = 'flex';
  try {
    const [provList, indData] = await Promise.all([
      labGetProvinces(), labGetIndicators()
    ]);
    provinces = provList;
    indMeta = {};
    (indData.indicators || []).forEach(i => { indMeta[i.key] = i; });
    document.getElementById('srcNote').textContent = LAB_DATA_SOURCE;

    labFillSelect(document.getElementById('provinceSelect'),
      provinces.map(p => ({ value: p.code, label: p.name })), null);
    document.getElementById('provinceSelect').value = '440000';

    const years = [];
    for (let y = 2000; y <= 2025; y++) years.push(y);
    labFillSelect(document.getElementById('startYear'),
      years.map(y => ({ value: y, label: y + ' 年' })), null);
    labFillSelect(document.getElementById('endYear'),
      years.map(y => ({ value: y, label: y + ' 年' })), null);
    document.getElementById('startYear').value = '2000';
    document.getElementById('endYear').value = String(Math.max(...years));

    buildChips();
    buildSnapIndicatorSelect();
    await loadSeries();
    await loadSnapshot();
  } catch (err) {
    labShowError(tmErr, err);
  } finally {
    loading.style.display = 'none';
  }
})();

function buildChips() {
  const row = document.getElementById('indicatorChips');
  row.innerHTML = '';
  Object.keys(indMeta).forEach(key => {
    const chip = document.createElement('span');
    chip.className = 'chip' + (selectedInds.includes(key) ? ' on' : '');
    chip.textContent = indMeta[key].label;
    chip.dataset.key = key;
    chip.addEventListener('click', () => {
      const i = selectedInds.indexOf(key);
      if (i >= 0) { if (selectedInds.length <= 1) return; selectedInds.splice(i, 1); }
      else selectedInds.push(key);
      chip.classList.toggle('on');
    });
    row.appendChild(chip);
  });
}

function buildSnapIndicatorSelect() {
  labFillSelect(document.getElementById('snapIndicator'),
    Object.keys(indMeta).map(k => ({ value: k, label: indMeta[k].label })), null);
  document.getElementById('snapIndicator').value = 'gdp';
}

/* --------------------------- province lines --------------------------- */
async function loadSeries() {
  labClearError(tmErr);
  const code = document.getElementById('provinceSelect').value;
  const start = document.getElementById('startYear').value;
  const end = document.getElementById('endYear').value;
  const prov = provinces.find(p => p.code === code);
  loading.style.display = 'flex';
  try {
    const data = await labGet(getUrl('LAB', 'TIMEMACHINE')
      + '?province=' + code + '&indicators=' + selectedInds.join(',')
      + '&start=' + start + '&end=' + end);
    seriesData = data.series;
    drawSeries(data.series, prov ? prov.name : code);
  } catch (err) {
    labShowError(tmErr, err);
  } finally {
    loading.style.display = 'none';
  }
}

function drawSeries(series, provName) {
  stopPlay();
  const years = series.map(r => r.year);
  const legend = [];
  const seriesOpt = selectedInds.filter(k => indMeta[k]).map(k => {
    legend.push(indMeta[k].label);
    return {
      name: indMeta[k].label, type: 'line', smooth: true,
      symbol: 'none', data: series.map(r => r[k]),
      lineStyle: { width: 2.5 },
      markLine: k === selectedInds[0] ? {
        symbol: 'none', silent: true,
        lineStyle: { color: '#e67e22', width: 2, type: 'solid' },
        label: { show: false },
        data: []
      } : undefined
    };
  });
  tmChart.setOption({
    animationDuration: 300,
    tooltip: { trigger: 'axis' },
    legend: { top: 0, data: legend, textStyle: { fontSize: 12 } },
    grid: { left: 70, right: 24, top: 34, bottom: 40 },
    xAxis: { type: 'category', boundaryGap: false, data: years, axisLabel: { fontSize: 11 } },
    yAxis: {
      type: 'value', scale: true,
      axisLabel: { fontSize: 11, formatter: labAxisFmt },
      splitLine: { lineStyle: { color: '#eef2f7' } }
    },
    series: seriesOpt
  }, true);
  document.getElementById('yearBadge').textContent = '—';
  document.getElementById('readout').innerHTML =
    '<span class="muted">当前省份：' + provName + ' · 点击「播放回放」查看逐 年读数</span>';
}

function moveMarker(year) {
  document.getElementById('yearBadge').textContent = year;
  const row = seriesData.find(r => r.year === year);
  const readout = document.getElementById('readout');
  readout.innerHTML = selectedInds.map(k => {
    if (!indMeta[k]) return '';
    const v = row ? row[k] : null;
    return '<div class="item">' + indMeta[k].label + '：<b>' +
      labFmt(v, indMeta[k].unit) + '</b></div>';
  }).join('');
  tmChart.setOption({
    series: [{
      markLine: {
        symbol: 'none', silent: true,
        lineStyle: { color: '#e67e22', width: 2, type: 'solid' },
        label: { show: false }, animation: false,
        data: [{ xAxis: String(year) }]
      }
    }]
  });
}

function stopPlay() {
  if (playTimer) { clearInterval(playTimer); playTimer = null; }
  document.getElementById('playBtn').textContent = '▶ 播放回放';
}

document.getElementById('playBtn').addEventListener('click', () => {
  if (!seriesData || !seriesData.length) return;
  if (playTimer) { stopPlay(); return; }
  let i = 0;
  document.getElementById('playBtn').textContent = '⏸ 暂停';
  const step = () => {
    if (i >= seriesData.length) { stopPlay(); return; }
    moveMarker(seriesData[i].year);
    i++;
  };
  step();
  playTimer = setInterval(step, 550);
});

document.getElementById('applyBtn').addEventListener('click', loadSeries);
document.getElementById('provinceSelect').addEventListener('change', loadSeries);

/* ----------------------------- snapshot ------------------------------ */
async function loadSnapshot() {
  labClearError(snapErr);
  const ind = document.getElementById('snapIndicator').value;
  const year = document.getElementById('snapYear').value;
  document.getElementById('snapYearLabel').textContent = year;
  try {
    const data = await labGet(getUrl('LAB', 'SNAPSHOT') + '?year=' + year);
    drawSnapshot(data, ind);
  } catch (err) {
    snapChart.clear();
    labShowError(snapErr, err);
  }
}

function drawSnapshot(data, ind) {
  const meta = indMeta[ind];
  const rows = data.provinces
    .map(p => {
      const item = p.values.find(v => v.indicator === ind);
      return item ? { name: p.province_name, value: item.value, yoy: item.yoy_pct } : null;
    })
    .filter(Boolean)
    .sort((a, b) => b.value - a.value)
    .slice(0, 10)
    .reverse();
  snapChart.setOption({
    animationDurationUpdate: 260,
    title: {
      text: data.year + ' 年 · ' + (meta ? meta.label : ind) + ' 十强',
      left: 'center', top: 4, textStyle: { fontSize: 14, color: '#1e3a5f' }
    },
    tooltip: {
      formatter: (p) => {
        const r = rows[p.dataIndex];
        return '<b>' + r.name + '</b><br/>' + (meta ? meta.label : ind) + '：'
          + labFmt(r.value, meta ? meta.unit : '')
          + (r.yoy != null ? '<br/>同比：' + (r.yoy > 0 ? '+' : '') + r.yoy + '%' : '');
      }
    },
    grid: { left: 80, right: 90, top: 40, bottom: 30 },
    xAxis: {
      type: 'value',
      axisLabel: { fontSize: 10, formatter: labAxisFmt },
      splitLine: { lineStyle: { color: '#eef2f7' } }
    },
    yAxis: { type: 'category', data: rows.map(r => r.name), axisLabel: { fontSize: 11 } },
    series: [{
      type: 'bar', barMaxWidth: 20,
      data: rows.map(r => r.value),
      itemStyle: {
        borderRadius: [0, 6, 6, 0],
        color: new echarts.graphic.LinearGradient(0, 0, 1, 0,
          [{ offset: 0, color: '#5fb4d6' }, { offset: 1, color: '#2c7da0' }])
      },
      label: { show: true, position: 'right', fontSize: 10, color: '#5a6b7f',
        formatter: (p) => labAxisFmt(p.value) }
    }]
  }, true);
}

document.getElementById('snapYear').addEventListener('input', () => {
  document.getElementById('snapYearLabel').textContent =
    document.getElementById('snapYear').value;
});
document.getElementById('snapYear').addEventListener('change', loadSnapshot);
document.getElementById('snapIndicator').addEventListener('change', loadSnapshot);
document.getElementById('snapPrev').addEventListener('click', () => stepYear(-1));
document.getElementById('snapNext').addEventListener('click', () => stepYear(1));

function stepYear(delta) {
  const el = document.getElementById('snapYear');
  let y = parseInt(el.value, 10) + delta;
  if (y < parseInt(el.min, 10)) y = parseInt(el.max, 10);
  if (y > parseInt(el.max, 10)) y = parseInt(el.min, 10);
  el.value = String(y);
  loadSnapshot();
}

document.getElementById('snapPlay').addEventListener('click', () => {
  const btn = document.getElementById('snapPlay');
  if (snapTimer) {
    clearInterval(snapTimer); snapTimer = null;
    btn.textContent = '▶ 自动播放';
    return;
  }
  btn.textContent = '⏸ 停止播放';
  snapTimer = setInterval(() => stepYear(1), 700);
});
