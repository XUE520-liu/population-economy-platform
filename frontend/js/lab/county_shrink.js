
'use strict';
const STATUS_STYLE = {
  shrinking: { color: '#d64545', label: '持续收缩', tag: 'tag-shrinking' },
  plateau: { color: '#e6a23c', label: '横盘', tag: 'tag-plateau' },
  growing: { color: '#3a9d5d', label: '增长', tag: 'tag-growing' }
};
let meta = null, natChart, rankChart, provChart;
const rankCache = {};
const provCache = {};
const $ = (id) => document.getElementById(id);

function declineAreas(series) {
  // contiguous shrinking-year bands
  const areas = [], ys = series.filter(r => r.status === 'shrinking').map(r => r.year);
  let s = null, prev = null;
  ys.forEach(y => {
    if (s === null) { s = y; prev = y; }
    else if (y === prev + 1) { prev = y; }
    else { areas.push([{ xAxis: String(s), itemStyle: { color: 'rgba(214,69,69,0.10)' } }, { xAxis: String(prev) }]); s = y; prev = y; }
  });
  if (s !== null) areas.push([{ xAxis: String(s), itemStyle: { color: 'rgba(214,69,69,0.10)' } }, { xAxis: String(prev) }]);
  return areas;
}

function populationOption(series, opts) {
  const years = series.map(r => String(r.year));
  const values = series.map(r => r.value);
  const peak = series.reduce((a, b) => (b.value > a.value ? b : a), series[0]);
  const declineYs = new Set(series.filter(r => r.status === 'shrinking').map(r => r.year));
  return {
    animationDuration: 300,
    tooltip: { trigger: 'axis', formatter: (ps) => {
      const i = ps[0].dataIndex, r = series[i];
      return '<b>' + r.year + ' 年</b><br/>常住人口：' + Number(r.value).toLocaleString('zh-CN') + ' 万人' +
        (r.yoy_pct == null ? '' : '<br/>同比：' + (r.yoy_pct > 0 ? '+' : '') + Number(r.yoy_pct).toFixed(2) + '%');
    }},
    grid: { left: 70, right: 30, top: 40, bottom: 38 },
    xAxis: { type: 'category', boundaryGap: false, data: years, axisLabel: { fontSize: 11 } },
    yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 11, formatter: labAxisFmt },
      splitLine: { lineStyle: { color: '#eef1f4' } } },
    series: [
      { name: '常住人口', type: 'line', data: values, symbol: 'none', smooth: false,
        lineStyle: { width: 2.6, color: opts && opts.color || '#5a7184' },
        itemStyle: { color: opts && opts.color || '#5a7184' },
        areaStyle: { color: 'rgba(90,113,132,0.07)' },
        markArea: { silent: true, data: declineAreas(series) },
        markPoint: { silent: true, symbolSize: 46,
          data: [{ coord: [String(peak.year), peak.value],
            itemStyle: { color: '#e6a23c' },
            label: { formatter: '峰值', fontSize: 9, color: '#fff' } }] }
      },
      { name: '减少年份', type: 'scatter',
        data: series.map(r => declineYs.has(r.year) ? r.value : null),
        symbolSize: 7, itemStyle: { color: '#d64545' },
        tooltip: { show: false } }
    ]
  };
}

function statCard(k, v, cls, suffix) {
  return '<div class="stat"><div class="k">' + k + '</div><div class="v ' + (cls || '') + '">' +
    v + (suffix ? '<small>' + suffix + '</small>' : '') + '</div></div>';
}
function pctFmt(v, digits) {
  if (v == null) return '-';
  return (v > 0 ? '+' : '') + Number(v).toFixed(digits == null ? 2 : digits);
}

async function loadNational() {
  const d = await labGet(API.BASE + API.LAB.ANOMALY_NATIONAL);
  natChart.setOption(populationOption(d.series, { color: '#4a6473' }), true);
  const latest = d.series[d.series.length - 1];
  const cls = latest.yoy_pct < 0 ? 'down' : 'up';
  $('natStats').innerHTML =
    statCard('最新年份', latest.year) +
    statCard('合计常住人口', Number(latest.value).toLocaleString('zh-CN', { maximumFractionDigits: 0 }), '', ' 万人') +
    statCard('最新同比', pctFmt(latest.yoy_pct), cls, '%') +
    statCard('历史峰值年', d.peak_year) +
    statCard('峰值人口', Number(d.peak_value).toLocaleString('zh-CN', { maximumFractionDigits: 0 }), '', ' 万人') +
    statCard('本轮减少起点', d.streak_start || '未出现') +
    statCard('较峰值', pctFmt(d.drawdown_pct), d.drawdown_pct < 0 ? 'down' : '', '%');
}

async function loadRanking(year) {
  try {
    if (!rankCache[year]) {
      rankCache[year] = await labGet(API.BASE + API.LAB.ANOMALY_RANKING + (year ? '?year=' + year : ''));
    }
    const d = rankCache[year];
    const rows = d.provinces.slice().reverse();  // most negative on top
    $('rankHeadline').innerHTML = d.n_shrinking > 0
      ? d.year + ' 年，<b class="down">' + d.n_shrinking + '</b> / ' + d.n_total + ' 个省级行政区常住人口同比减少'
      : d.year + ' 年，31 个省级行政区常住人口均未出现同比减少';
    rankChart.setOption({
      animationDuration: 250,
      tooltip: { formatter: (p) => {
        const r = rows[p.dataIndex];
        return '<b>' + r.province_name + '</b>（' + r.year + '）<br/>常住人口：' +
          Number(r.value).toLocaleString('zh-CN') + ' 万人<br/>同比：' +
          pctFmt(r.yoy_pct) + '%<br/>连续减少：' + r.decline_streak + ' 年' +
          (r.streak_start ? '<br/>本轮减少起点：' + r.streak_start : '') +
          '<br/>较峰值：' + pctFmt(r.drawdown_pct) + '%';
      }},
      grid: { left: 76, right: 56, top: 8, bottom: 28 },
      xAxis: { type: 'value', axisLabel: { formatter: '{value}%', fontSize: 10 },
        splitLine: { lineStyle: { color: '#eef1f4' } } },
      yAxis: { type: 'category', data: rows.map(r => r.province_name), axisLabel: { fontSize: 10 } },
      series: [{
        type: 'bar', barMaxWidth: 13,
        data: rows.map(r => ({ value: r.yoy_pct,
          itemStyle: { color: (STATUS_STYLE[r.status] || {}).color || '#999' } })),
        label: { show: true,
          position: (p) => (p.value >= 0 ? 'right' : 'left'),
          fontSize: 9, formatter: (p) => pctFmt(p.value, 2) + '%' }
      }]
    }, true);
  } catch (err) { labShowError($('errBox'), err); }
}

async function loadProvince(code) {
  try {
    labClearError($('errBox'));
    if (!provCache[code]) provCache[code] = await labGet(API.BASE + API.LAB.ANOMALY_PROVINCE(code));
    const d = provCache[code];
    const st = STATUS_STYLE[d.status] || { label: '-', tag: '' };
    $('provTag').innerHTML = '<span class="tag ' + st.tag + '">' + st.label + '</span>';
    provChart.setOption(populationOption(d.series, { color: '#5a7184' }), true);
    const yoyCls = d.latest_yoy_pct < 0 ? 'down' : (d.latest_yoy_pct > 0 ? 'up' : '');
    $('provStats').innerHTML =
      statCard(d.latest_year + ' 常住人口', Number(d.latest_value).toLocaleString('zh-CN', { maximumFractionDigits: 0 }), '', ' 万人') +
      statCard('最新同比', pctFmt(d.latest_yoy_pct), yoyCls, '%') +
      statCard('历史峰值', d.peak_year + ' 年') +
      statCard('较峰值回撤', pctFmt(d.drawdown_pct), d.drawdown_pct < 0 ? 'down' : '', '%') +
      statCard('连续减少', d.decline_streak, d.decline_streak > 0 ? 'down' : '', ' 年') +
      statCard('本轮减少起点', d.streak_start || '未出现') +
      statCard('近5年累计', pctFmt(d.change_5y_pct), d.change_5y_pct < 0 ? 'down' : (d.change_5y_pct > 0 ? 'up' : ''), '%') +
      statCard('近10年累计', pctFmt(d.change_10y_pct), d.change_10y_pct < 0 ? 'down' : (d.change_10y_pct > 0 ? 'up' : ''), '%');
  } catch (err) { labShowError($('errBox'), err); }
}

async function init() {
  natChart = labInitChart($('natChart'));
  rankChart = labInitChart($('rankChart'));
  provChart = labInitChart($('provChart'));
  try {
    meta = await labGet(API.BASE + API.LAB.ANOMALY_META);
    $('caliberNote').innerHTML = '📌 <b>数据口径与边界：</b>' + meta.caliber_note;
    $('disclaimerNote').textContent = '⚠ ' + meta.disclaimer;
    $('srcNote').textContent = LAB_DATA_SOURCE + '（年末常住人口，2000–2024）';

    const provinces = await labGetProvinces();
    const opts = provinces.map(p => ({ value: p.code, label: p.name }));
    labFillSelect($('provinceSelect'), opts);
    $('provinceSelect').value = '230000';   // Heilongjiang: textbook contraction
    $('provinceSelect').addEventListener('change', e => loadProvince(e.target.value));

    // year options: 2024 back to 2001 + "最新"
    const ys = [''];
    for (let y = 2024; y >= 2001; y--) ys.push(String(y));
    $('rankYear').innerHTML = ys.map((y, i) =>
      '<option value="' + y + '"' + (i === 1 ? ' selected' : '') + '>' +
      (y === '' ? '各省最新年份' : y + ' 年') + '</option>').join('');
    $('rankYear').addEventListener('change', e => {
      const v = e.target.value;
      loadRanking(v === '' ? null : Number(v));
    });

    await Promise.all([
      loadNational(),
      loadRanking(2024),
      loadProvince('230000')
    ]);
  } catch (err) { labShowError($('errBox'), err); }
}
init();
