/* --------------------------------------------------------------------------- *
 * lab_common.js — shared helpers for 未来实验室 pages (/lab/*.html)
 *
 * Depends on: js/config.js (API), js/utils.js (loaded by every page but not
 * required by these helpers). Charts use js/lib/echarts.min.js.
 *
 * Disclaimer texts are kept in sync with backend
 * app/services/lab/common.py — the backend response also carries them,
 * pages may prefer the API copy when available.
 * --------------------------------------------------------------------------- */
'use strict';

const LAB_DISCLAIMER_FORECAST =
  '预测结果为基于历史数据的统计外推，置信区间仅表示模型不确定性，不构成任何政策建议。';
const LAB_DISCLAIMER_CAUSAL = '以下贡献度反映的是模型关注点，不等于因果关系。';
const LAB_DATA_SOURCE = '数据来源：国家统计局分省年度数据库（经数据管道自动下载与融合）';

const _labCache = {};

/* ------------------------------- fetch ----------------------------------- */
async function labGet(url) {
  const res = await fetch(url, {
    headers: { 'Accept': 'application/json' }, cache: 'no-store'
  });
  const body = await res.json();
  if (body.code !== 200) throw new Error(body.msg || ('HTTP ' + body.code));
  return body.data;
}

async function labPost(url, payload) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
    body: JSON.stringify(payload)
  });
  const body = await res.json();
  if (body.code !== 200) throw new Error(body.msg || ('HTTP ' + body.code));
  return body.data;
}

const LAB_STATIC_CACHE_TTL = 30 * 60 * 1000;

async function labGetProvinces(force) {
  if (!force && _labCache.provinces) return _labCache.provinces;
  if (!force && typeof cacheGet === 'function') {
    const cached = cacheGet('lab:provinces');
    if (cached) {
      _labCache.provinces = cached;
      return cached;
    }
  }
  const data = await labGet(getUrl('LAB', 'PROVINCES'));
  _labCache.provinces = data.provinces || [];
  if (typeof cacheSet === 'function') cacheSet('lab:provinces', _labCache.provinces, LAB_STATIC_CACHE_TTL);
  return _labCache.provinces;
}

async function labGetIndicators(force) {
  if (!force && _labCache.indicators) return _labCache.indicators;
  if (!force && typeof cacheGet === 'function') {
    const cached = cacheGet('lab:indicators');
    if (cached) {
      _labCache.indicators = cached;
      return cached;
    }
  }
  const data = await labGet(getUrl('LAB', 'INDICATORS'));
  _labCache.indicators = data;
  if (typeof cacheSet === 'function') cacheSet('lab:indicators', data, LAB_STATIC_CACHE_TTL);
  return data;
}

/* ------------------------------ formatting -------------------------------- */
function labFmt(v, unit) {
  if (v == null || !isFinite(v)) return '-';
  const u = unit || '';
  const n = Number(v);
  if (u === '亿元') {
    return (Math.abs(n) >= 1e4 ? (n / 1e4).toFixed(2) + ' 万亿元'
      : n.toLocaleString('zh-CN', { maximumFractionDigits: 1 }) + ' 亿元');
  }
  if (u === '万人') {
    return (Math.abs(n) >= 1e4 ? (n / 1e4).toFixed(2) + ' 亿人'
      : n.toLocaleString('zh-CN', { maximumFractionDigits: 1 }) + ' 万人');
  }
  if (u === '元') {
    if (Math.abs(n) >= 1e8) return (n / 1e8).toFixed(2) + ' 亿元';
    if (Math.abs(n) >= 1e4) return (n / 1e4).toFixed(2) + ' 万元';
    return n.toLocaleString('zh-CN', { maximumFractionDigits: 0 }) + ' 元';
  }
  return n.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + (u ? ' ' + u : '');
}

function labAxisFmt(v) {
  if (v == null || !isFinite(v)) return '-';
  const abs = Math.abs(v);
  if (abs >= 1e8) return (v / 1e8).toFixed(1) + '亿';
  if (abs >= 1e4) return (v / 1e4).toFixed(1) + '万';
  return String(Number(v.toFixed(1)));
}

/* ------------------------------- charts ----------------------------------- */
function labInitChart(el) {
  const chart = echarts.init(el);
  new ResizeObserver(() => chart.resize()).observe(el);
  return chart;
}

/* History line + forecast median + P10-P90 cone band. */
function labBandOption(cfg) {
  const histName = cfg.histName || '历史值';
  const name = cfg.name || '';
  const hy = cfg.histYears, hv = cfg.histValues;
  const junction = hv.length ? hv[hv.length - 1] : cfg.p50[0];
  const fy = [hy.length ? hy[hy.length - 1] : cfg.fcYears[0] - 1].concat(cfg.fcYears);
  const p10 = [junction].concat(cfg.p10);
  const p50 = [junction].concat(cfg.p50);
  const p90 = [junction].concat(cfg.p90);
  const band = p90.map((v, i) => v - p10[i]);
  return {
    animationDuration: 400,
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        const year = params[0].axisValue;
        const i = fy.indexOf(year);
        let html = '<b>' + year + ' 年</b><br/>';
        const hi = hy.indexOf(year);
        if (hi >= 0) html += histName + '：' + labFmt(hv[hi], cfg.unit) + '<br/>';
        if (i >= 0) {
          html += '预测中位：' + labFmt(p50[i], cfg.unit) + '<br/>';
          html += 'P10–P90：' + labFmt(p10[i], cfg.unit) + ' ~ ' + labFmt(p90[i], cfg.unit);
        }
        return html;
      }
    },
    legend: { top: 0, textStyle: { fontSize: 12 }, data: [histName, name + '·预测'] },
    grid: { left: 70, right: 24, top: 34, bottom: 40 },
    xAxis: {
      type: 'category', boundaryGap: false,
      data: hy.concat(fy.slice(1)),
      axisLabel: { fontSize: 11 }
    },
    yAxis: {
      type: 'value', scale: true,
      axisLabel: { fontSize: 11, formatter: labAxisFmt },
      splitLine: { lineStyle: { color: '#eef2f7' } }
    },
    series: [
      { name: 'P10', type: 'line', stack: 'band', data: p10, symbol: 'none',
        lineStyle: { opacity: 0 }, silent: true, tooltip: { show: false } },
      { name: 'P90-P10', type: 'line', stack: 'band', data: band, symbol: 'none',
        lineStyle: { opacity: 0 }, silent: true, tooltip: { show: false },
        areaStyle: { color: 'rgba(44,125,160,0.18)' } },
      { name: name + '·预测', type: 'line', data: p50, symbol: 'circle', symbolSize: 5,
        lineStyle: { type: 'dashed', width: 2, color: '#e67e22' },
        itemStyle: { color: '#e67e22' } },
      { name: histName, type: 'line', data: hv, symbol: 'none',
        lineStyle: { width: 2.5, color: '#2c7da0' },
        areaStyle: { color: 'rgba(44,125,160,0.06)' } }
    ]
  };
}

/* Radar for the identity card (scores 0-100). */
function labRadarOption(cfg) {
  return {
    tooltip: {
      formatter: (p) => {
        const dims = cfg.dims;
        let html = '<b>' + (p.name || '') + '</b>';
        dims.forEach((d, i) => {
          html += '<br/>' + d.name + '：' + d.valueLabel + '（' + p.value[i] + ' 分）';
        });
        return html;
      }
    },
    radar: {
      indicator: cfg.dims.map(d => ({ name: d.name, max: 100 })),
      radius: '62%', center: ['50%', '54%'],
      axisName: { fontSize: 12, color: '#5a6b7f' },
      splitArea: { areaStyle: { color: ['#f8faff', '#eef4fb'] } }
    },
    series: [{
      type: 'radar',
      data: [{
        value: cfg.dims.map(d => d.score),
        name: cfg.name || '',
        areaStyle: { color: 'rgba(44,125,160,0.25)' },
        lineStyle: { color: '#2c7da0', width: 2 },
        itemStyle: { color: '#2c7da0' }
      }]
    }]
  };
}

/* Horizontal ± bar (SHAP drivers / global importance). */
function labBarOption(cfg) {
  const labels = cfg.items.map(d => d.label).reverse();
  const values = cfg.items.map(d => d.value).reverse();
  return {
    tooltip: {
      formatter: (p) => {
        const d = cfg.items[cfg.items.length - 1 - p.dataIndex];
        let html = '<b>' + d.label + '</b>';
        if (d.valueLabel) html += '<br/>特征值：' + d.valueLabel;
        html += '<br/>' + (cfg.valueCaption || '数值') + '：' +
          d.value.toLocaleString('zh-CN', { maximumFractionDigits: 2 });
        return html;
      }
    },
    grid: { left: 130, right: 40, top: 8, bottom: 26 },
    xAxis: {
      type: 'value',
      axisLabel: { fontSize: 10, formatter: labAxisFmt },
      splitLine: { lineStyle: { color: '#eef2f7' } }
    },
    yAxis: { type: 'category', data: labels, axisLabel: { fontSize: 11 } },
    series: [{
      type: 'bar', barMaxWidth: 18,
      data: values.map(v => ({
        value: v,
        itemStyle: { color: v >= 0 ? '#e67e22' : '#2c7da0' }
      })),
      label: { show: true, position: 'right', fontSize: 10,
        formatter: (p) => labAxisFmt(p.value) }
    }]
  };
}

/* 100% stacked area for structural shares (values already sum to ~100).
 * Optional cfg.censusYears: [2010, 2020] -> dashed census markLines plus a
 * "人口普查" tag in the tooltip, so census-caliber years are distinguishable. */
function labStackedAreaOption(cfg) {
  const years = cfg.years;
  const seqs = cfg.series;
  const censusYears = cfg.censusYears || [];
  const isCensusYear = (y) => censusYears.indexOf(Number(y)) >= 0;
  return {
    animationDuration: 300,
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        let html = '<b>' + params[0].axisValue + ' 年</b>';
        if (isCensusYear(params[0].axisValue)) {
          html += ' <span style="font-size:10px;color:#8a6d3b;border:1px solid ' +
            '#d9c58a;border-radius:3px;padding:0 3px;">人口普查</span>';
        }
        params.forEach(p => {
          if (p.seriesName.startsWith('_')) return;
          html += '<br/>' + p.marker + p.seriesName + '：' +
            (p.value == null ? '-' : Number(p.value).toFixed(1) + '%');
        });
        return html;
      }
    },
    legend: {
      top: 0, textStyle: { fontSize: 12 },
      data: seqs.map(s => s.name)
    },
    grid: { left: 52, right: 24, top: 36, bottom: 38 },
    xAxis: {
      type: 'category', boundaryGap: false, data: years,
      axisLabel: { fontSize: 11 }
    },
    yAxis: {
      type: 'value', min: 0, max: 100,
      axisLabel: { fontSize: 11, formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#eef2f7' } }
    },
    series: seqs.map((s, idx) => ({
      name: s.name, type: 'line', stack: cfg.stackName || 'share',
      data: s.data, symbol: 'none', smooth: false,
      lineStyle: { width: 1.2, color: s.color },
      itemStyle: { color: s.color },
      areaStyle: { color: s.color, opacity: 0.85 },
      emphasis: { focus: 'series' },
      // vertical stage bands on the bottom layer + cursor line
      markArea: idx === 0 && cfg.stageAreas ? {
        silent: true,
        data: cfg.stageAreas.map(a => [
          { xAxis: String(a.start), itemStyle: { color: a.color || 'rgba(230,126,34,0.08)' },
            name: a.label || '' },
          { xAxis: String(a.end) }
        ]),
        label: { show: true, position: 'insideTop', fontSize: 10, color: '#8a6d3b' }
      } : undefined,
      // cursor stays at data[0] (renderReadout rewrites it via merge);
      // census marks follow so they survive cursor updates
      markLine: idx === 0 && (cfg.cursorYear || censusYears.length) ? {
        silent: true, symbol: 'none',
        lineStyle: { color: '#e67e22', type: 'solid', width: 1.6 },
        label: { show: false },
        data: (cfg.cursorYear ? [{ xAxis: String(cfg.cursorYear) }] : [])
          .concat(censusYears.map(y => ({
            xAxis: String(y),
            lineStyle: { color: '#9aa5b1', type: 'dashed', width: 1 },
            label: { show: true, formatter: '普查', position: 'insideEndTop',
              fontSize: 9, color: '#8a6d3b' }
          })))
      } : undefined
    }))
  };
}

/* Multi-line chart (e.g. three dependency ratios over time).
 * Optional cfg.censusYears behaves like in labStackedAreaOption. */
function labLinesOption(cfg) {
  const censusYears = cfg.censusYears || [];
  const isCensusYear = (y) => censusYears.indexOf(Number(y)) >= 0;
  return {
    animationDuration: 300,
    tooltip: {
      trigger: 'axis',
      formatter: (params) => {
        let html = '<b>' + params[0].axisValue + ' 年</b>';
        if (isCensusYear(params[0].axisValue)) {
          html += ' <span style="font-size:10px;color:#8a6d3b;border:1px solid ' +
            '#d9c58a;border-radius:3px;padding:0 3px;">人口普查</span>';
        }
        params.forEach(p => {
          html += '<br/>' + p.marker + p.seriesName + '：' +
            (p.value == null ? '-' : Number(p.value).toFixed(1) + (cfg.unitSuffix || '%'));
        });
        return html;
      }
    },
    legend: { top: 0, textStyle: { fontSize: 12 } },
    grid: { left: 52, right: 24, top: 36, bottom: 38 },
    xAxis: {
      type: 'category', boundaryGap: false, data: cfg.years,
      axisLabel: { fontSize: 11 }
    },
    yAxis: {
      type: 'value', scale: true,
      axisLabel: { fontSize: 11, formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#eef2f7' } }
    },
    series: cfg.series.map((s, idx) => ({
      name: s.name, type: 'line', data: s.data, symbol: 'none',
      smooth: false, lineStyle: { width: 2, color: s.color },
      itemStyle: { color: s.color },
      markLine: idx === 0 && censusYears.length ? {
        silent: true, symbol: 'none',
        data: censusYears.map(y => ({ xAxis: String(y) })),
        lineStyle: { color: '#9aa5b1', type: 'dashed', width: 1 },
        label: { show: true, formatter: '普查', position: 'insideEndTop',
          fontSize: 9, color: '#8a6d3b' }
      } : undefined
    }))
  };
}

/* ------------------------------ widgets ----------------------------------- */
function labFillSelect(sel, items, placeholder) {
  sel.innerHTML = '';
  if (placeholder) {
    const opt = document.createElement('option');
    opt.value = ''; opt.textContent = placeholder;
    sel.appendChild(opt);
  }
  items.forEach(it => {
    const opt = document.createElement('option');
    opt.value = it.value;
    opt.textContent = it.label;
    sel.appendChild(opt);
  });
}

function labDisclaimerBanner(text) {
  const div = document.createElement('div');
  div.className = 'disclaimer-banner';
  div.textContent = '⚠ ' + text;
  return div;
}

function labShowError(el, err) {
  el.textContent = '加载失败：' + (err && err.message ? err.message : err);
  el.style.display = 'block';
}

function labClearError(el) {
  el.style.display = 'none';
}
