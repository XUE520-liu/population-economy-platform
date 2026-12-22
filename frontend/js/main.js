axios.defaults.baseURL = API.BASE;

// ========== DOM 元素 ==========
const selectEl = document.getElementById('regionSelect');
const chartDiv = document.getElementById('chart');
const spotlightContainer = document.getElementById('spotlightGroupsContainer');
const countryASelect = document.getElementById('countryA');
const countryBSelect = document.getElementById('countryB');
const compareBtn = document.getElementById('compareBtn');
const resetSingleBtn = document.getElementById('resetSingleBtn');
const quickRankingDiv = document.getElementById('quickRankingButtons');
const indicatorCountrySelect = document.getElementById('indicatorCountry');
const startYearInput = document.getElementById('startYear');
const endYearInput = document.getElementById('endYear');
const queryIndicatorsBtn = document.getElementById('queryIndicatorsBtn');
const indicatorsTableContainer = document.getElementById('indicatorsTableContainer');

let allLocations = [];
let realCountryMap = new Map();
let currentMode = 'single';
let currentSingleCountry = 'World';
let currentComparePair = { a: null, b: null };
let countryLatestPop = new Map();
let countryGrowthRate = new Map();

// 三维地球库约 1.8MB，滚动接近地球区域时再按需加载，避免首屏下载
let globeLibPromise = null;
function loadGlobeLib() {
  if (window.Globe) return Promise.resolve();
  if (globeLibPromise) return globeLibPromise;
  globeLibPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'js/lib/globe.gl.min.js';
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      globeLibPromise = null;
      reject(new Error('globe.gl 加载失败'));
    };
    document.head.appendChild(script);
  });
  return globeLibPromise;
}

function renderGlobe(globeData) {
  loadGlobeLib()
    .then(() => initGlobe(globeData))
    .catch((err) => {
      console.warn('三维地球组件加载失败:', err);
      const box = document.getElementById('globe-container');
      if (box) box.innerHTML = '<div class="error-state">❌ 三维地球组件加载失败，请刷新页面重试</div>';
    });
}

const COUNTRY_GROUPS = [
  {
    title: "🇺🇳 五常 & 核心大国",
    icon: "fas fa-landmark",
    desc: "高国际地位 · 全球影响力",
    countries: [
      { nameEn: "China", display: "中国", emoji: "🇨🇳" },
      { nameEn: "United States", display: "美国", emoji: "🇺🇸" },
      { nameEn: "Russia", display: "俄罗斯", emoji: "🇷🇺" },
      { nameEn: "United Kingdom", display: "英国", emoji: "🇬🇧" },
      { nameEn: "France", display: "法国", emoji: "🇫🇷" }
    ]
  },
  {
    title: "📈 人口快速增长 (飙升)",
    icon: "fas fa-rocket",
    desc: "高生育率 / 人口红利",
    countries: [
      { nameEn: "India", display: "印度", emoji: "🇮🇳" },
      { nameEn: "Nigeria", display: "尼日利亚", emoji: "🇳🇬" },
      { nameEn: "Democratic Republic of the Congo", display: "刚果(金)", emoji: "🇨🇩" },
      { nameEn: "Ethiopia", display: "埃塞俄比亚", emoji: "🇪🇹" },
      { nameEn: "Pakistan", display: "巴基斯坦", emoji: "🇵🇰" }
    ]
  },
  {
    title: "📉 人口显著下降 (老龄化/负增长)",
    icon: "fas fa-chart-line",
    desc: "低生育率 · 人口萎缩",
    countries: [
      { nameEn: "Japan", display: "日本", emoji: "🇯🇵" },
      { nameEn: "Germany", display: "德国", emoji: "🇩🇪" },
      { nameEn: "Italy", display: "意大利", emoji: "🇮🇹" },
      { nameEn: "Poland", display: "波兰", emoji: "🇵🇱" },
      { nameEn: "Ukraine", display: "乌克兰", emoji: "🇺🇦" }
    ]
  }
];

function renderGroupButtons() {
  if (!spotlightContainer) return;
  spotlightContainer.innerHTML = '';
  let hasAny = false;
  for (const group of COUNTRY_GROUPS) {
    const groupDiv = document.createElement('div');
    groupDiv.className = 'spot-group';
    groupDiv.innerHTML = `
      <div class="group-header">
        <i class="${group.icon}"></i>
        <h3>${group.title}</h3>
        <div class="group-desc">${group.desc}</div>
      </div>
      <div class="country-buttons" id="group-${group.title.replace(/\s/g, '')}"></div>
    `;
    spotlightContainer.appendChild(groupDiv);
    const btnContainer = groupDiv.querySelector('.country-buttons');
    let groupHasCountry = false;
    for (const c of group.countries) {
      const realName = matchLocation(c.nameEn, allLocations);
      if (realName) {
        groupHasCountry = true;
        hasAny = true;
        realCountryMap.set(c.display, realName);
        const btn = document.createElement('button');
        btn.className = 'country-btn';
        btn.innerHTML = `<span class="emoji">${c.emoji}</span> <span>${c.display}</span>`;
        btn.setAttribute('data-display', c.display);
        btn.setAttribute('data-realname', realName);
        btn.addEventListener('click', () => {
          if (indicatorCountrySelect) indicatorCountrySelect.value = realName;
          if (selectEl) selectEl.value = realName;
          plotPopulation();
        });
        btnContainer.appendChild(btn);
      }
    }
    if (!groupHasCountry) btnContainer.innerHTML = '<div style="font-size:0.8rem;">⚠️ 暂无匹配数据</div>';
  }
  if (!hasAny) spotlightContainer.innerHTML = '<div class="spot-group" style="text-align:center;">暂无可用重点国家</div>';
}

function highlightActiveButton(selectedRealName) {
  document.querySelectorAll('.country-btn').forEach(btn => {
    const real = btn.getAttribute('data-realname');
    if (real === selectedRealName) btn.classList.add('active');
    else btn.classList.remove('active');
  });
}

function initAttributeSelector() {
  const controlsDiv = document.querySelector('.indicators-controls');
  if (!controlsDiv) return;
  const pill = document.createElement('div');
  pill.className = 'select-pill';
  pill.innerHTML = '<i class="fas fa-chart-bar"></i>';
  const attrSelect = document.createElement('select');
  attrSelect.id = 'attributeSelect';
  Object.entries(COLUMN_LABEL_MAP).forEach(([value, label]) => {
    if (value === 'Time') return;
    const option = document.createElement('option');
    option.value = value;
    option.textContent = label;
    attrSelect.appendChild(option);
  });
  attrSelect.value = 'TPopulation1July';
  attrSelect.addEventListener('change', () => {
    if (currentMode === 'single') plotPopulation();
  });
  pill.appendChild(attrSelect);
  controlsDiv.appendChild(pill);
}

async function plotPopulation() {
  let location = indicatorCountrySelect?.value || selectEl?.value || 'World';
  if (!location) location = 'World';
  const attribute = document.getElementById('attributeSelect')?.value || 'TPopulation1July';
  const startYear = startYearInput?.value ? parseInt(startYearInput.value) : null;
  const endYear = endYearInput?.value ? parseInt(endYearInput.value) : null;

  currentMode = 'single';
  currentSingleCountry = location;

  chartDiv.innerHTML = '<div class="loading-state"><i class="fas fa-spinner fa-pulse"></i> 加载中...</div>';

  try {
    await loadPlotly();
    const params = { location, attribute };
    if (startYear) params.start_year = startYear;
    if (endYear) params.end_year = endYear;

    console.log('请求 /api/attribute-series', params);
    const response = await axios.get(API.POPULATION.ATTRIBUTE_SERIES, { params });
    const data = response.data;
    console.log('attribute-series 返回:', data);

    if (!data.time || data.time.length === 0) throw new Error('无数据');

    const maxVal = Math.max(...data.values);
    let scaleFactor = 1;
    let unitSuffix = '';
    
    if (maxVal >= 100000000) {
      scaleFactor = 100000000;
      unitSuffix = '（亿人）';
    } else if (maxVal >= 10000) {
      scaleFactor = 10000;
      unitSuffix = '（万人）';
    }

    const scaledValues = data.values.map(v => v / scaleFactor);
    const yearToValue = {};
    data.time.forEach((y, idx) => { yearToValue[y] = scaledValues[idx]; });

    const peaks = data.peaks || [];
    const troughs = data.troughs || [];
    const attrLabel = COLUMN_LABEL_MAP[data.attribute] || data.attribute;

    const mainTrace = {
      x: data.time, y: scaledValues, mode: 'lines+markers',
      name: `${location} ${attrLabel}${unitSuffix}`,
      line: { width: 2.5, color: '#2c7da0' },
      marker: { size: 3 }
    };
    const peakTrace = {
      x: peaks, y: peaks.map(y => yearToValue[y]),
      mode: 'markers+text',
      marker: { color: '#d9534f', size: 11, symbol: 'triangle-up' },
      text: peaks.map(() => '🔺 峰'), textposition: 'top center', name: '峰值'
    };
    const troughTrace = {
      x: troughs, y: troughs.map(y => yearToValue[y]),
      mode: 'markers+text',
      marker: { color: '#5cb85c', size: 11, symbol: 'triangle-down' },
      text: troughs.map(() => '🔻 谷'), textposition: 'bottom center', name: '谷值'
    };

    const yaxisTitle = `人口${unitSuffix}`;
    
    const layout = {
      title: { text: `${location} ${attrLabel} (${startYear || '1950'}–${endYear || '2100'})`, x: 0.5 },
      xaxis: { title: { text: '年份', standoff: 10 }, dtick: 10, automargin: true },
      yaxis: { 
        title: { text: yaxisTitle, standoff: 8 },
        tickformat: '.2f',
        automargin: true,
        tickangle: 0,
        showticklabels: true
      },
      hovermode: 'closest',
      legend: { orientation: 'h', y: 1.05 },
      margin: { l: 100, r: 40, t: 70, b: 80, pad: 4 },
      autosize: true
    };

    await Plotly.newPlot(chartDiv, [mainTrace, peakTrace, troughTrace], layout, { responsive: false });
    setTimeout(() => {
      if (window.Plotly) {
        Plotly.relayout(chartDiv, { autosize: true });
        // Plotly.resize 在精简版 plotly.js 中可能缺失，做能力检测避免报错
        if (typeof Plotly.resize === 'function') Plotly.resize(chartDiv);
      }
    }, 300);
    highlightActiveButton(location);
  } catch (error) {
    console.error('plotPopulation 错误:', error);
    chartDiv.innerHTML = `<div class="error-state">❌ 加载失败: ${error.message || '未知错误'}（查看控制台）</div>`;
  }
}

async function plotComparison(countryA, countryB) {
  if (!countryA || !countryB) return;
  currentMode = 'compare';
  currentComparePair = { a: countryA, b: countryB };
  chartDiv.innerHTML = '<div class="loading-state"><i class="fas fa-spinner fa-pulse"></i> 对比加载中...</div>';
  try {
    await loadPlotly();
    const [respA, respB] = await Promise.all([
      axios.get(`${API.POPULATION.BASE}?location=${encodeURIComponent(countryA)}`),
      axios.get(`${API.POPULATION.BASE}?location=${encodeURIComponent(countryB)}`)
    ]);
    const dataA = respA.data, dataB = respB.data;
    if (!dataA.time || !dataB.time) throw new Error('数据缺失');

    const allValues = [...dataA.population, ...dataB.population];
    const maxVal = Math.max(...allValues);
    let scaleFactor = 1;
    let unitSuffix = '';
    
    if (maxVal >= 100000000) {
      scaleFactor = 100000000;
      unitSuffix = '（亿人）';
    } else if (maxVal >= 10000) {
      scaleFactor = 10000;
      unitSuffix = '（万人）';
    }

    const popA = new Map(dataA.time.map((y, i) => [y, dataA.population[i] / scaleFactor]));
    const popB = new Map(dataB.time.map((y, i) => [y, dataB.population[i] / scaleFactor]));
    const commonYears = [...new Set([...dataA.time, ...dataB.time])].sort((a,b)=>a-b);
    const years = commonYears;
    const valuesA = years.map(y => popA.get(y) ?? null);
    const valuesB = years.map(y => popB.get(y) ?? null);

    const intersections = [];
    for (let i = 0; i < years.length - 1; i++) {
      const y1 = years[i], y2 = years[i+1];
      const a1 = valuesA[i], a2 = valuesA[i+1];
      const b1 = valuesB[i], b2 = valuesB[i+1];
      if (a1 === null || a2 === null || b1 === null || b2 === null) continue;
      if ((a1 - b1) * (a2 - b2) <= 0) {
        const t = (b1 - a1) / ((a2 - a1) - (b2 - b1));
        const interpYear = y1 + t * (y2 - y1);
        const interpPop = a1 + t * (a2 - a1);
        intersections.push({ year: interpYear, pop: interpPop });
      }
    }

    const peaksA = (dataA.peaks || []).map(y => ({ year: y, pop: popA.get(y), type: 'peak', country: countryA }));
    const troughsA = (dataA.troughs || []).map(y => ({ year: y, pop: popA.get(y), type: 'trough', country: countryA }));
    const peaksB = (dataB.peaks || []).map(y => ({ year: y, pop: popB.get(y), type: 'peak', country: countryB }));
    const troughsB = (dataB.troughs || []).map(y => ({ year: y, pop: popB.get(y), type: 'trough', country: countryB }));
    const allMarkers = [...peaksA, ...troughsA, ...peaksB, ...troughsB];

    const traceA = { x: years, y: valuesA, mode: 'lines+markers', name: `${countryA}${unitSuffix}`, line: { color: '#1f77b4' } };
    const traceB = { x: years, y: valuesB, mode: 'lines+markers', name: `${countryB}${unitSuffix}`, line: { color: '#ff7f0e' } };
    const intersectionTrace = {
      x: intersections.map(p => p.year), y: intersections.map(p => p.pop), mode: 'markers+text',
      marker: { color: '#d62728', size: 12, symbol: 'diamond' },
      text: intersections.map(() => '✖️ 交叉'), textposition: 'top center', name: '交叉点'
    };
    const markerTrace = {
      x: allMarkers.map(m => m.year), y: allMarkers.map(m => m.pop), mode: 'markers+text',
      marker: { color: allMarkers.map(m => m.type === 'peak' ? '#d9534f' : '#5cb85c'), size: 10,
                symbol: allMarkers.map(m => m.type === 'peak' ? 'triangle-up' : 'triangle-down') },
      text: allMarkers.map(m => `${m.country} ${m.type === 'peak' ? '🔺峰' : '🔻谷'}`),
      textposition: 'top center', name: '峰/谷值'
    };
    const layout = {
      title: { text: `${countryA}  vs  ${countryB} 人口对比${unitSuffix}`, x: 0.5 },
      xaxis: { title: { text: '年份', standoff: 10 }, dtick: 10, automargin: true },
      yaxis: { 
        title: { text: `人口${unitSuffix}`, standoff: 8 },
        tickformat: '.2f',
        automargin: true,
        tickangle: 0,
        showticklabels: true
      }, 
      hovermode: 'closest',
      legend: { orientation: 'h', y: 1.05 },
      margin: { l: 200, r: 60, t: 80, b: 120, pad: 10 },
      width: null,
      height: 580
    };
    await Plotly.newPlot(chartDiv, [traceA, traceB, intersectionTrace, markerTrace], layout, { responsive: false });
  } catch (error) {
    console.error('对比失败:', error);
    chartDiv.innerHTML = `<div class="error-state">❌ 对比失败: ${error.message}</div>`;
  }
}

async function buildRankingData() {
  try {
    const response = await axios.get(API.POPULATION.RANKING);
    const ranking = response.data.ranking;
    ranking.forEach(item => {
      countryLatestPop.set(item.location, item.latest_population);
      countryGrowthRate.set(item.location, item.growth_rate_percent);
    });
  } catch (error) {
    console.error('获取排名数据失败:', error);
  }
}

function renderQuickRankingButtons() {
  if (!quickRankingDiv) return;
  if (countryLatestPop.size === 0) {
    quickRankingDiv.innerHTML = '<span style="font-size:0.8rem;">排行榜加载中...</span>';
    return;
  }
  const sortedByPop = [...countryLatestPop.entries()].sort((a,b) => b[1] - a[1]);
  const maxPopCountry = sortedByPop[0]?.[0];
  const minPopCountry = sortedByPop[sortedByPop.length-1]?.[0];
  const sortedByGrowth = [...countryGrowthRate.entries()].sort((a,b) => b[1] - a[1]);
  const maxGrowthCountry = sortedByGrowth[0]?.[0];
  const minGrowthCountry = sortedByGrowth[sortedByGrowth.length-1]?.[0];

  const buttons = [
    { label: '👑 人口最多', country: maxPopCountry, title: `人口最多: ${maxPopCountry}` },
    { label: '📉 人口最少', country: minPopCountry, title: `人口最少: ${minPopCountry}` },
    { label: '🚀 增速最快', country: maxGrowthCountry, title: `增速最快: ${maxGrowthCountry}` },
    { label: '⬇️ 下降最快', country: minGrowthCountry, title: `下降最快: ${minGrowthCountry}` }
  ];

  quickRankingDiv.innerHTML = '';
  buttons.forEach(btn => {
    if (!btn.country) return;
    const btnEl = document.createElement('button');
    btnEl.className = 'quick-btn';
    btnEl.innerHTML = btn.label;
    btnEl.title = btn.title;
    btnEl.addEventListener('click', () => {
      if (indicatorCountrySelect) indicatorCountrySelect.value = btn.country;
      if (selectEl) selectEl.value = btn.country;
      plotPopulation();
    });
    quickRankingDiv.appendChild(btnEl);
  });
}

function initIndicatorSelect() {
  if (!indicatorCountrySelect) return;
  indicatorCountrySelect.innerHTML = '<option value="">请选择国家</option>';
  allLocations.forEach(loc => {
    const option = document.createElement('option');
    option.value = loc;
    option.textContent = loc;
    indicatorCountrySelect.appendChild(option);
  });
}

async function queryIndicators() {
  const location = indicatorCountrySelect.value;
  if (!location) {
    alert('请先选择国家');
    return;
  }
  const startYear = parseInt(startYearInput.value) || null;
  const endYear = parseInt(endYearInput.value) || null;
  if (startYear && endYear && startYear > endYear) {
    alert('起始年不能大于结束年');
    return;
  }

  indicatorsTableContainer.innerHTML = '<div style="text-align:center; padding:20px;"><i class="fas fa-spinner fa-pulse"></i> 加载指标数据中...</div>';

  try {
    const params = { location };
    if (startYear) params.start_year = startYear;
    if (endYear) params.end_year = endYear;

    const response = await axios.get(API.POPULATION.INDICATORS, { params });
    const data = response.data.data;

    if (!data.time || data.time.length === 0) {
      indicatorsTableContainer.innerHTML = '<div class="error-state">该条件下无数据</div>';
      return;
    }

    const columns = data.columns;
    const colNames = Object.keys(columns);

    let html = '<table class="indicator-table"><thead><tr><th>年份</th>';
    colNames.forEach(col => { html += `<th>${COLUMN_LABEL_MAP[col] || col}</th>`; });
    html += '</tr></thead><tbody>';

    for (let i = 0; i < data.time.length; i++) {
      html += '<tr>';
      html += `<td>${data.time[i]}</td>`;
      colNames.forEach(col => {
        let val = columns[col][i];
        let display = '-';
        if (val !== null && val !== undefined) {
          display = typeof val === 'number' ? val.toLocaleString() : val;
        }
        html += `<td>${display}</td>`;
      });
      html += '</tr>';
    }
    html += '</tbody></table>';
    indicatorsTableContainer.innerHTML = html;
  } catch (error) {
    console.error('指标查询失败:', error);
    let errorMsg = '查询失败，请检查网络或后端服务';
    if (error.response?.status === 404) errorMsg = `未找到 "${location}" 的数据`;
    indicatorsTableContainer.innerHTML = `<div class="error-state">❌ ${errorMsg}</div>`;
  }
}

async function loadLocations() {
  try {
    let locations = getCachedLocations();
    if (!locations) {
      const response = await axios.get(API.POPULATION.LOCATIONS);
      locations = response.data.data.locations;
      setCachedLocations(locations);
    }
    if (!locations.length) throw new Error('无地区数据');
    allLocations = locations;

    [selectEl, countryASelect, countryBSelect].forEach(select => {
      if (!select) return;
      select.innerHTML = '';
    });
    locations.forEach(loc => {
      const option = document.createElement('option');
      option.value = loc;
      option.textContent = loc;
      selectEl?.appendChild(option);
      countryASelect?.appendChild(option.cloneNode(true));
      countryBSelect?.appendChild(option.cloneNode(true));
    });

    let defaultRegion = 'World';
    if (!locations.includes(defaultRegion) && locations.length) defaultRegion = locations[0];
    selectEl.value = defaultRegion;

    initAttributeSelector();
    renderGroupButtons();
    initIndicatorSelect();
    if (indicatorCountrySelect) indicatorCountrySelect.value = defaultRegion;

    // 首屏三个请求互不依赖，并行发起，避免串行等待
    const globeTask = axios
      .get(API.POPULATION.GLOBE_DATA, { params: { year: 2026 } })
      .catch((e) => {
        console.warn('地球数据加载失败:', e);
        return null;
      });

    await Promise.all([plotPopulation(), buildRankingData()]);
    renderQuickRankingButtons();

    // 地球数据
    const globeResp = await globeTask;
    if (globeResp) {
      console.log('地球接口返回:', globeResp.data);
      const globeData = globeResp.data?.data?.countries || null;
      if (globeData) {
        // 地球位于页面下方，滚动接近时再加载地球库并初始化 WebGL
        const globeEl = document.getElementById('globe-container');
        if (globeEl && 'IntersectionObserver' in window) {
          const io = new IntersectionObserver((entries) => {
            if (entries.some((en) => en.isIntersecting)) {
              io.disconnect();
              renderGlobe(globeData);
            }
          }, { rootMargin: '300px' });
          io.observe(globeEl);
        } else {
          renderGlobe(globeData);
        }
      }
    }

  } catch (error) {
    console.error('初始化失败:', error);
    chartDiv.innerHTML = '<div class="error-state">❌ 无法连接后端服务，请确认 http://127.0.0.1:8000 已启动</div>';
  }
}

selectEl?.addEventListener('change', (e) => {
  if (indicatorCountrySelect) indicatorCountrySelect.value = e.target.value;
  plotPopulation();
});

indicatorCountrySelect?.addEventListener('change', (e) => {
  if (selectEl) selectEl.value = e.target.value;
  plotPopulation();
});

startYearInput?.addEventListener('change', () => {
  if (currentMode === 'single') plotPopulation();
});
endYearInput?.addEventListener('change', () => {
  if (currentMode === 'single') plotPopulation();
});

compareBtn?.addEventListener('click', () => {
  const a = countryASelect.value;
  const b = countryBSelect.value;
  if (!a || !b) return alert('请选择两个不同的国家');
  if (a === b) return alert('对比需要两个不同的国家');
  plotComparison(a, b);
});

resetSingleBtn?.addEventListener('click', () => {
  if (currentSingleCountry) {
    if (indicatorCountrySelect) indicatorCountrySelect.value = currentSingleCountry;
    if (selectEl) selectEl.value = currentSingleCountry;
    plotPopulation();
  } else {
    plotPopulation();
  }
});

queryIndicatorsBtn?.addEventListener('click', queryIndicators);

window.addEventListener('DOMContentLoaded', loadLocations);