
'use strict';
const STAGE_COLOR_BAR = {
  young: '#7bc96f', aging: '#f6bd16', aged: '#fa8c16', super_aged: '#f5222d'
};
const STAGE_AREA = {
  young: 'rgba(123,201,111,0.10)',
  aging: 'rgba(246,189,22,0.14)',
  aged: 'rgba(250,140,22,0.16)',
  super_aged: 'rgba(245,34,45,0.13)'
};

let meta = null;
let seriesData = null;          // current province payload
let availYears = [];            // years with real data (survey or census)
let timelineYears = [];         // full calendar range
let gapYears = new Set();       // years with neither survey nor census data
let censusYears = new Set();    // census-overlay years (2010/2020)
let cursorYear = 2024;
let playTimer = null;
const snapCache = {};            // year -> full snapshot payload
let stackChart, ratioChart, snapChart;

const $ = (id) => document.getElementById(id);

function setText(id, txt) { $(id).textContent = txt; }

function isGapYear(year) {
  if (gapYears.has(year)) return true;
  const r = recAt(year);
  return !!(r && r.is_gap);
}

function stageBadge(key, gap) {
  const el = $('stageBadge');
  if (gap) {
    el.textContent = '人口普查年 · 无抽样数据';
    el.className = 'stage-badge stage-gap';
    return;
  }
  const labelMap = { young: '年轻型', aging: '老龄化社会', aged: '老龄社会', super_aged: '超老龄社会' };
  el.textContent = labelMap[key] || '—';
  el.className = 'stage-badge stage-' + (key || 'aging');
}

function recAt(year) {
  if (!seriesData) return null;
  return seriesData.series.find(r => r.year === year) || null;
}

function buildStageAreas(records) {
  // census-gap records carry stage=null; bands span across them
  const real = records.filter(r => r.aging_stage);
  const areas = [];
  let segStart = null, key = null;
  const labels = { young: '年轻型', aging: '老龄化社会', aged: '老龄社会', super_aged: '超老龄社会' };
  real.forEach((r, i) => {
    if (r.aging_stage !== key) {
      if (key !== null) {
        const end = i > 0 ? real[i].year - 1 : r.year;
        areas.push({ start: segStart, end, color: STAGE_AREA[key], label: labels[key] });
      }
      key = r.aging_stage; segStart = r.year;
    }
  });
  if (key !== null) {
    areas.push({ start: segStart, end: real[real.length - 1].year,
      color: STAGE_AREA[key], label: labels[key] });
  }
  return areas;
}

function renderReadout(year) {
  const r = recAt(year);
  const gap = !r || isGapYear(year);
  setText('yearBadge', year);
  setText('snapYearLabel', year);
  const idx = timelineYears.indexOf(year);
  if (idx >= 0) $('yearSlider').value = idx;
  // cursor line still moves on the trend charts (the lines visibly break
  // at census years); render it before the early return
  stackChart.setOption({ series: [{ markLine: { data: [{ xAxis: String(year) }] } }] });
  const censusTag = $('censusTag');
  if (gap) {
    stageBadge(null, true);
    censusTag.style.display = 'none';
    ['v014', 'v1564', 'v65', 'vDepYouth', 'vDepOld', 'vDepTotal']
      .forEach(id => { $(id).textContent = '—'; });
    return;
  }
  stageBadge(r.aging_stage);
  // census-caliber year: real census data, tagged as a different instrument
  if (r.data_basis === 'census') {
    censusTag.style.display = 'inline-block';
    censusTag.textContent = '人口普查';
    censusTag.title = (r.census_round_label || '人口普查') +
      ' · 普查时点全覆盖口径，与抽样调查年份不宜直接作精度对比';
  } else {
    censusTag.style.display = 'none';
  }
  const pct = (v) => v == null ? '-' : Number(v).toFixed(1);
  setText('v014', pct(r.share_0_14));
  setText('v1564', pct(r.share_15_64));
  setText('v65', pct(r.share_65_plus));
  setText('vDepYouth', pct(r.dep_youth));
  setText('vDepOld', pct(r.dep_old));
  setText('vDepTotal', pct(r.dep_total));
  // restore the <small>%</small> suffix
  ['v014', 'v1564', 'v65', 'vDepYouth', 'vDepOld', 'vDepTotal'].forEach(id => {
    if ($(id).textContent !== '-') $(id).innerHTML = $(id).textContent + '<small>%</small>';
  });
}

function renderProvince() {
  const recs = seriesData.series;
  const years = recs.map(r => String(r.year));
  const cYears = recs.filter(r => r.data_basis === 'census').map(r => r.year);
  stackChart.setOption(labStackedAreaOption({
    years,
    cursorYear,
    censusYears: cYears,
    stageAreas: buildStageAreas(recs),
    series: [
      { name: '0-14岁', color: '#5b8ff9', data: recs.map(r => r.share_0_14) },
      { name: '15-64岁', color: '#61ddaa', data: recs.map(r => r.share_15_64) },
      { name: '65岁及以上', color: '#f6bd16', data: recs.map(r => r.share_65_plus) }
    ]
  }), true);
  ratioChart.setOption(labLinesOption({
    years,
    censusYears: cYears,
    series: [
      { name: '少年儿童抚养比', color: '#5b8ff9', data: recs.map(r => r.dep_youth) },
      { name: '老年人口抚养比', color: '#f6bd16', data: recs.map(r => r.dep_old) },
      { name: '总抚养比', color: '#ff6b6b', data: recs.map(r => r.dep_total) }
    ]
  }), true);
  const m = seriesData.milestones;
  const setMile = (id, y) => {
    const el = $(id);
    if (y == null) { el.textContent = '尚未进入'; el.className = 'y none'; }
    else { el.textContent = y + ' 年'; el.className = 'y done'; }
  };
  setMile('m7', m.first_aging_year);
  setMile('m14', m.first_aged_year);
  setMile('m20', m.first_super_aged_year);
}

async function loadSnapshot(year) {
  const mask = $('snapGap');
  const censusTag = $('snapCensusTag');
  const censusNote = $('snapCensusNote');
  // true gap years (neither survey nor census data): explicit placeholder
  // instead of firing a request or leaving a stale chart
  if (isGapYear(year)) {
    const which = year === 2010 ? '第六次' : (year === 2020 ? '第七次' : '');
    setText('snapGapText',
      year + ' 年为' + (which ? which + '全国人口普查年' : '人口普查年') +
      '，未开展人口变动情况抽样调查，普查年龄构成数据暂未载入，全国排行留空。');
    mask.classList.add('show');
    censusTag.style.display = 'none';
    censusNote.style.display = 'none';
    snapChart.clear();
    return;
  }
  mask.classList.remove('show');
  try {
    if (!snapCache[year]) {
      snapCache[year] = await labGet(API.BASE + API.LAB.AGE_SNAPSHOT + '?year=' + year);
    }
    labClearError($('errBox'));
    const snap = snapCache[year];
    const provinces = snap.provinces || [];
    // census-year cross section: same bars, but tagged as census caliber
    const isCensus = snap.data_basis === 'census';
    censusTag.style.display = isCensus ? 'inline-block' : 'none';
    if (isCensus) {
      censusNote.style.display = 'block';
      censusNote.textContent = (snap.census_round_label || '人口普查') +
        '：普查时点全覆盖口径，与常规年份1‰抽样调查为不同调查方式，' +
        '占比可用于观察结构，不宜直接作精度对比。';
    } else {
      censusNote.style.display = 'none';
    }
    const rows = provinces.slice().reverse();   // bar chart: largest on top
    snapChart.setOption({
      animationDuration: 250,
      tooltip: {
        formatter: (p) => {
          const r = rows[p.dataIndex];
          const labels = { young: '年轻型', aging: '老龄化社会', aged: '老龄社会', super_aged: '超老龄社会' };
          return '<b>' + r.province_name + '</b>' +
            (r.census_round_label ? ' <span style="font-size:10px;color:#8a6d3b;">' + r.census_round_label + '</span>' : '') +
            '<br/>65岁及以上：' +
            Number(r.share_65_plus).toFixed(2) + '%<br/>阶段：' +
            (labels[r.aging_stage] || '-') +
            '<br/>老年抚养比：' + (r.dep_old == null ? '-' : Number(r.dep_old).toFixed(1) + '%');
        }
      },
      grid: { left: 76, right: 48, top: 8, bottom: 26 },
      xAxis: { type: 'value', max: 25, axisLabel: { formatter: '{value}%', fontSize: 10 },
        splitLine: { lineStyle: { color: '#f0ead8' } } },
      yAxis: { type: 'category', data: rows.map(r => r.province_name),
        axisLabel: { fontSize: 10 } },
      series: [{
        type: 'bar', barMaxWidth: 13,
        data: rows.map(r => ({
          value: r.share_65_plus,
          itemStyle: { color: STAGE_COLOR_BAR[r.aging_stage] || '#bbb' }
        })),
        label: { show: true, position: 'right', fontSize: 9,
          formatter: (p) => Number(p.value).toFixed(1) + '%' }
      }]
    }, true);
  } catch (err) {
    labShowError($('errBox'), err);
  }
}

async function loadProvince(code) {
  try {
    labClearError($('errBox'));
    seriesData = await labGet(API.BASE + API.LAB.AGE_SERIES + '?province=' + code);
    availYears = seriesData.available_years ||
      seriesData.series.filter(r => r.share_65_plus != null).map(r => r.year);
    gapYears = new Set(seriesData.gap_years || []);
    censusYears = new Set(seriesData.census_years || []);
    // slider spans the full calendar range; census years carry real census
    // data now, and any true hole is rendered as an explicit placeholder
    timelineYears = seriesData.series.map(r => r.year);
    $('yearSlider').min = 0;
    $('yearSlider').max = timelineYears.length - 1;
    cursorYear = seriesData.end_year;
    renderProvince();
    renderReadout(cursorYear);
    loadSnapshot(cursorYear);
  } catch (err) {
    labShowError($('errBox'), err);
  }
}

function stopPlay() {
  if (playTimer) { clearInterval(playTimer); playTimer = null; }
  $('playBtn').textContent = '▶ 播放';
}
function togglePlay() {
  if (playTimer) { stopPlay(); return; }
  let pos = timelineYears.indexOf(cursorYear);
  if (pos < 0 || pos >= timelineYears.length - 1) pos = -1;
  $('playBtn').textContent = '⏸ 暂停';
  playTimer = setInterval(() => {
    pos += 1;
    if (pos >= timelineYears.length) { stopPlay(); return; }
    cursorYear = timelineYears[pos];
    renderReadout(cursorYear);
    loadSnapshot(cursorYear);
  }, 650);
}

async function init() {
  stackChart = labInitChart($('stackChart'));
  ratioChart = labInitChart($('ratioChart'));
  snapChart = labInitChart($('snapChart'));
  try {
    meta = await labGet(API.BASE + API.LAB.AGE_META);
    setText('caliberNote', '📌 口径说明：' + meta.caliber_note);
    setText('disclaimerNote', '⚠ ' + meta.disclaimer);
    let src = LAB_DATA_SOURCE + '（人口年龄构成和抚养比，' +
      meta.start_year + '–' + meta.end_year + '）';
    if (meta.census_sources && meta.census_sources.length) {
      src += '；普查年数据：' + meta.census_sources
        .map(s => s.round_label.replace(/（\d{4}年）/, '') + '资料' + s.table)
        .join('；');
    }
    setText('srcNote', src);
    gapYears = new Set(meta.gap_years || []);
    censusYears = new Set(meta.census_years || []);
    timelineYears = [];
    for (let y = meta.start_year; y <= meta.end_year; y++) timelineYears.push(y);
    $('yearSlider').min = 0;
    $('yearSlider').max = timelineYears.length - 1;
    $('yearSlider').value = timelineYears.indexOf(meta.end_year);

    const provinces = await labGetProvinces();
    const ageProvinces = provinces.filter(p =>
      p.indicators && p.indicators.indexOf('pop_sample_total') >= 0);
    labFillSelect($('provinceSelect'),
      (ageProvinces.length ? ageProvinces : provinces).map(p => ({ value: p.code, label: p.name })));
    $('provinceSelect').value = '110000';

    $('provinceSelect').addEventListener('change', (e) => loadProvince(e.target.value));
    $('yearSlider').addEventListener('input', (e) => {
      stopPlay();
      cursorYear = timelineYears[Number(e.target.value)];
      renderReadout(cursorYear);
      loadSnapshot(cursorYear);
    });
    $('playBtn').addEventListener('click', togglePlay);

    await loadProvince('110000');
  } catch (err) {
    labShowError($('errBox'), err);
  }
}
init();
