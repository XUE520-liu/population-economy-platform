
'use strict';
let meta = null, years = [], curYear = null, provinces = [], timer = null;
let provChart = null;

const SIG_EMOJI = { sunny: '☀️', cloudy: '⛅', rainy: '🌧️' };
const SIG_COLOR = { sunny: '#f5a623', cloudy: '#8a97a8', rainy: '#3b7dd8' };
const SIG_NAME = { sunny: '晴', cloudy: '多云', rainy: '雨' };
const IND_ORDER = ['pop_total', 'gdp', 'gdp_per_capita', 'urban_rate', 'birth_rate', 'death_rate'];
// indicators whose *increase* is bad (arrow color flips)
const FLIP = { death_rate: true };

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
function fmtChange(key, ch) {
  if (ch == null) return '—';
  const unit = meta.indicators[key].kind === 'pct' ? '%'
    : (key === 'urban_rate' ? 'pct' : '‰');
  return (ch > 0 ? '+' : '') + Number(ch).toFixed(2) + (unit === 'pct' ? '个百分点' : unit);
}
function describe(items) {
  const parts = { rainy: [], cloudy: [], sunny: [] };
  IND_ORDER.forEach(k => {
    const s = items[k].signal;
    if (s && parts[s]) parts[s].push(items[k].label);
  });
  const segs = [];
  if (parts.rainy.length) segs.push('雨：' + parts.rainy.join('、'));
  if (parts.cloudy.length) segs.push('多云：' + parts.cloudy.join('、'));
  if (parts.sunny.length) segs.push('晴：' + parts.sunny.join('、'));
  return segs.length ? ('信号分布 — ' + segs.join('；') + '。')
                      : '该年份数据不足，无法播报。';
}

function lightCard(item) {
  const key = item.key;
  const sig = item.signal;
  const card = el('div', 'light-card ' + (sig || 'none'));
  const top = el('div', 'top');
  top.appendChild(el('span', null, item.label));
  top.appendChild(el('span', null, sig ? SIG_EMOJI[sig] : '⚪'));
  card.appendChild(top);
  const chgEl = el('div', 'change', fmtChange(key, item.change));
  if (item.change != null) {
    const up = item.change > 0;
    const good = FLIP[key] ? !up : up;
    chgEl.classList.add(good ? 'chg-flip-up' : 'chg-flip-down');
  }
  card.appendChild(chgEl);
  const unitTxt = item.value == null ? '数据暂缺'
    : (Number(item.value).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + ' ' + item.unit);
  card.appendChild(el('div', 'value', unitTxt));
  card.title = item.rule;
  return card;
}

async function loadNational(year) {
  const err = document.getElementById('natErr');
  labClearError(err);
  try {
    const d = await labGet(getUrl('LAB', 'SIGNAL_NATIONAL') + '?year=' + year);
    curYear = d.year;
    document.getElementById('yearBadge').textContent = d.year;
    const sig = d.overall.signal;
    document.getElementById('natSky').textContent = sig ? SIG_EMOJI[sig] : '⚪';
    document.getElementById('natSkyName').textContent = sig ? SIG_NAME[sig] : '数据不足';
    document.getElementById('natDesc').textContent = describe(d.items);
    document.getElementById('nowMain').style.background =
      'linear-gradient(150deg,' + (meta.signals[sig] ? meta.signals[sig].bg : '#f4f6f9') + ',#eef3fb)';
    const box = document.getElementById('natLights');
    box.innerHTML = '';
    IND_ORDER.forEach(k => box.appendChild(lightCard({ key: k, ...d.items[k] })));
    renderStrip(d.series, d.year);
  } catch (e) { labShowError(err, e); }
}

function renderStrip(series, activeYear) {
  const strip = document.getElementById('yearStrip');
  strip.innerHTML = '';
  series.forEach(r => {
    const sig = r.overall.signal;
    const y = el('div', 'yr ' + (sig || 'null') + (r.year === activeYear ? ' active' : ''),
      String(r.year).slice(2));
    y.style.background = sig ? SIG_COLOR[sig] : undefined;
    y.title = r.year + ' 年：' + (sig ? SIG_NAME[sig] + '（' + r.overall.score + '分）' : '数据不足');
    y.onclick = () => selectYear(r.year);
    strip.appendChild(y);
  });
}

async function loadRanking(year) {
  const err = document.getElementById('rankErr');
  labClearError(err);
  try {
    const r = await labGet(getUrl('LAB', 'SIGNAL_RANKING') + '?year=' + year);
    document.getElementById('rankHeadline').innerHTML =
      `${r.year} 年，31 个省级行政区中：` +
      `<b style="color:#d98e15">${r.sunny} 晴</b> · ` +
      `<b style="color:#8a97a8">${r.cloudy} 多云</b> · ` +
      `<b style="color:#2f6bc0">${r.rainy} 雨</b>（按综合得分由雨到晴排序，点击行看轨迹）`;
    const body = document.getElementById('rankBody');
    body.innerHTML = '';
    r.provinces.forEach(p => {
      const tr = el('tr');
      tr.appendChild(el('td', null, p.rank));
      tr.appendChild(el('td', 'prov', p.province_name));
      IND_ORDER.forEach(k => {
        const s = p.signals[k];
        const dot = el('span', 'mini-dot ' + (s || 'none'), s ? SIG_NAME[s] : '—');
        if (s) { dot.style.background = SIG_COLOR[s]; dot.title = fmtChange(k, p.changes[k]); }
        const td = el('td'); td.appendChild(dot); tr.appendChild(td);
      });
      const pill = el('span', 'score-pill', (p.score > 0 ? '+' : '') + p.score);
      pill.style.background = (meta.signals[p.overall] || {}).bg || '#eef1f5';
      pill.style.color = SIG_COLOR[p.overall] || '#8a97a8';
      const td = el('td'); td.appendChild(pill); tr.appendChild(td);
      tr.onclick = () => {
        document.getElementById('provinceSelect').value = p.province_code;
        loadProvince(p.province_code);
      };
      body.appendChild(tr);
    });
  } catch (e) { labShowError(err, e); }
}

function selectYear(year) {
  if (timer) { stopPlay(); }
  curYear = year;
  loadNational(year);
  loadRanking(year);
  loadProvince(document.getElementById('provinceSelect').value, year);
}

function stopPlay() {
  clearInterval(timer); timer = null;
  document.getElementById('playBtn').textContent = '▶ 播放';
}
function togglePlay() {
  if (timer) { stopPlay(); return; }
  document.getElementById('playBtn').textContent = '⏸ 暂停';
  timer = setInterval(() => {
    const idx = years.indexOf(curYear);
    if (idx < 0 || idx >= years.length - 1) { stopPlay(); return; }
    const y = years[idx + 1];
    curYear = y;
    loadNational(y); loadRanking(y);
    loadProvince(document.getElementById('provinceSelect').value, y);
  }, 1100);
}

async function loadProvince(code, year) {
  const err = document.getElementById('provErr');
  labClearError(err);
  if (!code) return;
  try {
    const d = await labGet(API.BASE + API.LAB.SIGNAL_PROVINCE(code) +
      (year ? '?year=' + year : ''));
    const sig = d.overall.signal;
    document.getElementById('provSky').textContent = sig ? SIG_EMOJI[sig] : '⚪';
    document.getElementById('provSkyName').textContent = sig ? SIG_NAME[sig] : '数据不足';
    document.getElementById('provYear').textContent =
      d.province_name + ' · ' + d.year + ' 年 · 综合得分 ' +
      (d.overall.score > 0 ? '+' : '') + d.overall.score;
    const box = document.getElementById('provLights');
    box.innerHTML = '';
    IND_ORDER.forEach(k => box.appendChild(lightCard({ key: k, ...d.items[k] })));
    renderProvChart(d);
  } catch (e) { labShowError(err, e); }
}

function renderProvChart(d) {
  if (!provChart) provChart = labInitChart(document.getElementById('provChart'));
  const yrs = d.series.map(r => r.year);
  const pick = k => d.series.map(r => r.changes[k]);
  const seriesDefs = [
    { key: 'pop_total', name: '常住人口同比', color: '#3b7dd8', unit: '%' },
    { key: 'gdp', name: 'GDP同比', color: '#f5a623', unit: '%' },
    { key: 'birth_rate', name: '出生率年度变化', color: '#e05a8b', unit: '‰' },
    { key: 'death_rate', name: '死亡率年度变化', color: '#7a5cc0', unit: '‰' }
  ];
  const rgba = (hex, a) => {
    const n = parseInt(hex.slice(1), 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' +
      (n & 255) + ',' + a + ')';
  };
  // merge consecutive same-signal years into mark areas
  const areas = [];
  let start = null, prev = null;
  d.series.forEach((r, i) => {
    const s = r.overall.signal;
    if (s !== prev) {
      if (start != null && prev) areas.push([
        { xAxis: String(yrs[start]), itemStyle: { color: rgba(SIG_COLOR[prev], 0.16) } },
        { xAxis: String(yrs[i - 1]) }]);
      start = i; prev = s;
    }
  });
  if (start != null && prev) areas.push([
    { xAxis: String(yrs[start]), itemStyle: { color: rgba(SIG_COLOR[prev], 0.16) } },
    { xAxis: String(yrs[yrs.length - 1]) }]);

  provChart.setOption({
    animationDuration: 300,
    tooltip: {
      trigger: 'axis',
      formatter: params => {
        let html = '<b>' + params[0].axisValue + ' 年</b>';
        params.forEach(p => {
          const def = seriesDefs.find(x => x.name === p.seriesName);
          if (!def) return;
          html += '<br/>' + p.marker + p.seriesName + '：' +
            (p.value == null ? '-' : Number(p.value).toFixed(2) + def.unit);
        });
        return html;
      }
    },
    legend: { top: 0, textStyle: { fontSize: 12 },
      data: seriesDefs.map(d => d.name) },
    grid: { left: 56, right: 24, top: 36, bottom: 38 },
    xAxis: { type: 'category', boundaryGap: false, data: yrs, axisLabel: { fontSize: 11 } },
    yAxis: { type: 'value', scale: true, axisLabel: { fontSize: 11, formatter: '{value}' }, splitLine: { lineStyle: { color: '#eef2f7' } } },
    series: seriesDefs.map((def, i) => ({
      name: def.name, type: 'line', data: pick(def.key), symbol: 'none',
      lineStyle: { width: 2, color: def.color }, itemStyle: { color: def.color },
      connectNulls: false,
      // overall-weather background bands ride on the first real series
      ...(i === 0 ? { markArea: { silent: true, data: areas } } : {})
    }))
  }, true);
}

(async function init() {
  try {
    meta = await labGet(getUrl('LAB', 'SIGNAL_META'));
    document.getElementById('caliberNote').innerHTML =
      '<b>📌 信号规则：</b>' + meta.caliber_note;
    document.getElementById('disclaimerNote').textContent = meta.disclaimer;
    provinces = await labGetProvinces();
    labFillSelect(document.getElementById('provinceSelect'),
      provinces.map(p => ({ value: p.code, label: p.name })));
    document.getElementById('provinceSelect').value = '230000';
    const r0 = await labGet(getUrl('LAB', 'SIGNAL_RANKING'));
    years = r0.full_years;
    curYear = r0.year;
    document.getElementById('yearBadge').textContent = curYear;
    await Promise.all([loadNational(curYear), loadRanking(curYear), loadProvince('230000', curYear)]);
  } catch (e) {
    labShowError(document.getElementById('natErr'), e);
  }
  document.getElementById('playBtn').onclick = togglePlay;
  document.getElementById('provinceSelect').addEventListener('change', e =>
    loadProvince(e.target.value, curYear));
  window.addEventListener('resize', () => provChart && provChart.resize());
})();
