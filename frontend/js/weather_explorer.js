/* weather_explorer.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
/* =========================================================================
   地理天气探索 · 主逻辑
   - 国家选择器、地图、人口/经济/天气三标签
   - 所有 API URL 通过 config.js 的 getGeoUrl / getPopulationUrl / getEconomyUrl
   ========================================================================= */
(function () {
  'use strict';

  /* ---------- 工具函数 ---------- */
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function safeNum(v) { var n = Number(v); return isFinite(n) ? n : null; }
  function setStatus(t) { var el = document.getElementById('navStatus'); if (el) el.textContent = t; }

  /* ---------- 天气图标模板（与 hub.html 一致的动画 SVG） ---------- */
  var ICONS = {
    sunny: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-sun-rays">'
      + '<line x1="24" y1="4" x2="24" y2="11" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="38.5" y1="9.5" x2="33.5" y2="14.5" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="44" y1="24" x2="37" y2="24" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="38.5" y1="38.5" x2="33.5" y2="33.5" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="24" y1="44" x2="24" y2="37" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="9.5" y1="38.5" x2="14.5" y2="33.5" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="4" y1="24" x2="11" y2="24" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '<line x1="9.5" y1="9.5" x2="14.5" y2="14.5" stroke="#fbbf24" stroke-width="2.5" stroke-linecap="round"/>'
      + '</g>'
      + '<circle class="w-sun-core" cx="24" cy="24" r="9" fill="#fbbf24"/>'
      + '<circle cx="24" cy="24" r="6" fill="#fde68a"/></svg>',

    cloudy: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-sun-rays" transform="translate(-4 -4) scale(0.6)">'
      + '<line x1="24" y1="4" x2="24" y2="11" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '<line x1="38.5" y1="9.5" x2="33.5" y2="14.5" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '<line x1="44" y1="24" x2="37" y2="24" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '<line x1="4" y1="24" x2="11" y2="24" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '</g>'
      + '<g class="w-cloud-bob">'
      + '<path d="M16 34 Q10 34 10 28 Q10 22 16 22 Q18 16 26 16 Q34 16 36 24 Q42 24 42 30 Q42 34 36 34 Z" '
      + 'fill="rgba(148,163,184,0.9)" stroke="rgba(148,163,184,1)" stroke-width="0.5"/></g></svg>',

    overcast: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M12 22 Q8 22 8 18 Q8 14 12 14 Q14 10 20 10 Q26 10 28 16 Q32 16 32 20 Q32 22 28 22 Z" '
      + 'fill="rgba(100,116,139,0.85)"/></g>'
      + '<g class="w-cloud-bob" style="animation-delay:1s">'
      + '<path d="M16 38 Q12 38 12 34 Q12 30 16 30 Q18 26 24 26 Q30 26 32 32 Q38 32 38 36 Q38 38 32 38 Z" '
      + 'fill="rgba(148,163,184,0.9)"/></g></svg>',

    rain: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M14 24 Q8 24 8 18 Q8 12 14 12 Q16 6 24 6 Q32 6 34 14 Q40 14 40 20 Q40 24 34 24 Z" '
      + 'fill="rgba(100,116,139,0.95)" stroke="rgba(71,85,105,1)" stroke-width="0.5"/></g>'
      + '<line class="w-rain-drop" x1="16" y1="28" x2="14" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="24" y1="28" x2="22" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="32" y1="28" x2="30" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="20" y1="28" x2="18" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/></svg>',

    thunder: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M14 22 Q8 22 8 16 Q8 10 14 10 Q16 4 24 4 Q32 4 34 12 Q40 12 40 18 Q40 22 34 22 Z" '
      + 'fill="rgba(71,85,105,0.95)" stroke="rgba(51,65,85,1)" stroke-width="0.5"/></g>'
      + '<path class="w-bolt" d="M24 24 L18 34 L22 34 L18 44 L28 30 L24 30 L28 24 Z" fill="#fbbf24" '
      + 'stroke="#f59e0b" stroke-width="0.5"/>'
      + '<line class="w-rain-drop" x1="14" y1="26" x2="12" y2="32" stroke="#38bdf8" stroke-width="1.5" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="34" y1="26" x2="32" y2="32" stroke="#38bdf8" stroke-width="1.5" stroke-linecap="round"/></svg>',

    snow: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M14 22 Q8 22 8 16 Q8 10 14 10 Q16 4 24 4 Q32 4 34 12 Q40 12 40 18 Q40 22 34 22 Z" '
      + 'fill="rgba(186,194,210,0.95)" stroke="rgba(148,163,184,1)" stroke-width="0.5"/></g>'
      + '<g class="w-snow-flake" transform="translate(14 28)"><circle cx="0" cy="0" r="1.8" fill="#e0f2fe"/></g>'
      + '<g class="w-snow-flake" transform="translate(22 28)"><circle cx="0" cy="0" r="1.8" fill="#e0f2fe"/></g>'
      + '<g class="w-snow-flake" transform="translate(30 28)"><circle cx="0" cy="0" r="1.8" fill="#e0f2fe"/></g>'
      + '<g class="w-snow-flake" transform="translate(18 28)"><circle cx="0" cy="0" r="1.5" fill="#e0f2fe"/></g></svg>',

    fog: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-fog-line" transform="translate(0 14)">'
      + '<path d="M6 4 Q14 0 22 4 Q30 8 42 4" stroke="rgba(148,163,184,0.6)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '<g class="w-fog-line" transform="translate(0 22)">'
      + '<path d="M4 4 Q14 8 24 4 Q32 0 44 4" stroke="rgba(148,163,184,0.7)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '<g class="w-fog-line" transform="translate(0 30)">'
      + '<path d="M6 4 Q14 0 22 4 Q30 8 42 4" stroke="rgba(148,163,184,0.6)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '<g class="w-fog-line" transform="translate(0 38)">'
      + '<path d="M4 4 Q14 8 24 4 Q32 0 44 4" stroke="rgba(148,163,184,0.5)" stroke-width="3" fill="none" stroke-linecap="round"/></g></svg>',

    haze: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<circle class="w-haze-ring" cx="24" cy="24" r="14" fill="none" stroke="rgba(148,163,184,0.4)" stroke-width="2"/>'
      + '<circle class="w-haze-ring" cx="24" cy="24" r="9" fill="none" stroke="rgba(148,163,184,0.5)" stroke-width="2"/>'
      + '<circle cx="24" cy="24" r="5" fill="rgba(148,163,184,0.3)"/></svg>',

    unknown: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<path d="M14 30 Q8 30 8 24 Q8 18 14 18 Q16 12 24 12 Q32 12 34 20 Q40 20 40 26 Q40 30 34 30 Z" '
      + 'fill="rgba(148,163,184,0.6)" stroke="rgba(148,163,184,0.8)" stroke-width="0.5"/>'
      + '<text x="24" y="40" text-anchor="middle" font-size="8" fill="rgba(148,163,184,0.8)">?</text></svg>'
  };
  var SMALL_ICONS = {};
  Object.keys(ICONS).forEach(function (k) {
    SMALL_ICONS[k] = ICONS[k].replace(/width="48"/g, 'width="22"').replace(/height="48"/g, 'height="22"');
  });
  function getIcon(cat) { return ICONS[cat] || ICONS.unknown; }
  function getSmallIcon(cat) { return SMALL_ICONS[cat] || SMALL_ICONS.unknown; }

  /* 生活指数 type -> 短标签 */
  var IDX_NAMES = {
    '1': '运动', '2': '洗车', '3': '穿衣', '4': '钓鱼', '5': '紫外线',
    '6': '旅游', '7': '花粉', '8': '舒适度', '9': '感冒', '10': '空气污染',
    '11': '空调', '12': '过敏', '13': '太阳镜', '14': '风寒', '15': '交通', '16': '路况'
  };

  /* ---------- 应用状态 ---------- */
  var state = {
    countries: [],
    selected: null,        // { iso3, name_zh, name_en }
    cities: [],
    map: null,
    cityLayer: null,
    popLocations: null,    // 缓存的人口 location 列表
    popChart: null,
    econChart: null,
    weatherLoaded: false
  };

  /* ---------- 经济指标列名（与后端 economy.csv 列对齐） ---------- */
  var ECON = {
    GDP_TOTAL: 'GDP_current_USD',
    GDP_PER_CAPITA: 'GDP_per_capita_current_USD',
    GDP_GROWTH: 'GDP_growth_pct'
  };

  /* =========================================================================
     初始化
     ========================================================================= */
  function init() {
    initMap();
    bindTabs();
    bindSearch();
    bindScrollButtons();
    loadCountries();
    loadPopLocations();
    setStatus('就绪');
  }

  /* ---------- 地图 ---------- */
  function initMap() {
    state.map = L.map('map', {
      center: [20, 10],
      zoom: 2,
      worldCopyJump: true,
      scrollWheelZoom: true,
      attributionControl: true
    });
    L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=2&style=8&x={x}&y={y}&z={z}', {
      subdomains: ['1', '2', '3', '4'],
      maxZoom: 18,
      attribution: '地图瓦片 &copy; 高德地图'
    }).addTo(state.map);
    state.cityLayer = L.layerGroup().addTo(state.map);
  }

  /* ---------- 标签切换 ---------- */
  function bindTabs() {
    var btns = document.querySelectorAll('.tab-btn');
    btns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-tab');
        btns.forEach(function (b) { b.classList.toggle('active', b === btn); });
        document.querySelectorAll('.tab-panel').forEach(function (p) {
          p.classList.toggle('active', p.id === 'tab-' + tab);
        });
        // 切换到天气标签时，若尚未加载则触发加载
        if (tab === 'weather') {
          if (!state.selected) {
            document.getElementById('weatherGrid').innerHTML = renderPlaceholder(
              'fa-cloud-sun-rain', '请先选择国家',
              '在上方国家列表中点击一个国家，即可加载该国各城市的实时天气。'
            );
          } else if (!state.weatherLoaded) {
            loadWeatherTab(state.selected, state.cities);
          }
        }
        // 切换标签后让地图重新计算尺寸
        if (tab === 'population' || tab === 'economy') {
          setTimeout(function () {
            if (state.popChart) state.popChart.resize();
            if (state.econChart) state.econChart.resize();
          }, 50);
        }
      });
    });
  }

  /* ---------- 搜索（下拉建议 + 键盘导航 + 高亮匹配） ---------- */
  function bindSearch() {
    var input = document.getElementById('countrySearch');
    var dropdown = document.getElementById('searchDropdown');
    var kbdIndex = -1;

    function highlight(text, query) {
      if (!query) return escapeHtml(text);
      var idx = text.toLowerCase().indexOf(query.toLowerCase());
      if (idx < 0) return escapeHtml(text);
      return escapeHtml(text.slice(0, idx)) +
        '<span class="sd-highlight">' + escapeHtml(text.slice(idx, idx + query.length)) + '</span>' +
        escapeHtml(text.slice(idx + query.length));
    }

    function filterCountries(q) {
      if (!q) return state.countries.slice(0, 10);
      var ql = q.toLowerCase();
      return state.countries.filter(function (c) {
        return (c.name_zh || '').toLowerCase().indexOf(ql) >= 0 ||
               (c.name_en || '').toLowerCase().indexOf(ql) >= 0;
      }).slice(0, 10);
    }

    function renderDropdown(q) {
      var results = filterCountries(q);
      kbdIndex = -1;
      if (!results.length) {
        dropdown.innerHTML = '<div class="sd-empty">未找到匹配的国家</div>';
        dropdown.classList.add('visible');
        return;
      }
      dropdown.innerHTML = results.map(function (c, i) {
        return '<div class="sd-item" data-iso="' + escapeHtml(c.iso3) + '" data-idx="' + i + '">' +
          '<span class="sd-name">' + highlight(c.name_zh, q) + '</span>' +
          '<span class="sd-count">' + escapeHtml(c.city_count) + '</span>' +
          '<span class="sd-en">' + highlight(c.name_en, q) + '</span>' +
          '</div>';
      }).join('');
      dropdown.classList.add('visible');

      dropdown.querySelectorAll('.sd-item').forEach(function (item) {
        item.addEventListener('click', function () {
          var iso = item.getAttribute('data-iso');
          var c = state.countries.find(function (x) { return x.iso3 === iso; });
          if (c) {
            selectCountry(c);
            input.value = '';
            dropdown.classList.remove('visible');
          }
        });
        item.addEventListener('mouseenter', function () {
          kbdIndex = parseInt(item.getAttribute('data-idx'), 10);
          updateKbdActive();
        });
      });
    }

    function updateKbdActive() {
      var items = dropdown.querySelectorAll('.sd-item');
      items.forEach(function (el, i) {
        el.classList.toggle('kbd-active', i === kbdIndex);
      });
      if (kbdIndex >= 0 && items[kbdIndex]) {
        items[kbdIndex].scrollIntoView({ block: 'nearest' });
      }
    }

    input.addEventListener('input', function () {
      var q = input.value.trim();
      if (q) {
        renderDropdown(q);
      } else {
        dropdown.classList.remove('visible');
      }
      // Also filter chips for visual consistency
      var ql = q.toLowerCase();
      document.querySelectorAll('.country-chip').forEach(function (c) {
        var zh = (c.getAttribute('data-zh') || '').toLowerCase();
        var en = (c.getAttribute('data-en') || '').toLowerCase();
        c.classList.toggle('hidden', !(q === '' || zh.indexOf(ql) >= 0 || en.indexOf(ql) >= 0));
      });
    });

    input.addEventListener('focus', function () {
      if (input.value.trim()) renderDropdown(input.value.trim());
    });

    // Keyboard navigation
    input.addEventListener('keydown', function (e) {
      var items = dropdown.querySelectorAll('.sd-item');
      if (!dropdown.classList.contains('visible') || !items.length) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        kbdIndex = Math.min(kbdIndex + 1, items.length - 1);
        updateKbdActive();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        kbdIndex = Math.max(kbdIndex - 1, 0);
        updateKbdActive();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (kbdIndex >= 0 && items[kbdIndex]) {
          items[kbdIndex].click();
        }
      } else if (e.key === 'Escape') {
        dropdown.classList.remove('visible');
        input.blur();
      }
    });

    // Close dropdown on outside click
    document.addEventListener('click', function (e) {
      if (!e.target.closest('.country-search')) {
        dropdown.classList.remove('visible');
      }
    });
  }

  /* ---------- 滑动按钮 ---------- */
  function bindScrollButtons() {
    var box = document.getElementById('countryChips');
    var leftBtn = document.getElementById('chipsScrollLeft');
    var rightBtn = document.getElementById('chipsScrollRight');

    function updateBtnState() {
      leftBtn.disabled = box.scrollLeft <= 2;
      rightBtn.disabled = box.scrollLeft >= box.scrollWidth - box.clientWidth - 2;
    }

    leftBtn.addEventListener('click', function () {
      box.scrollBy({ left: -box.clientWidth * 0.7, behavior: 'smooth' });
    });
    rightBtn.addEventListener('click', function () {
      box.scrollBy({ left: box.clientWidth * 0.7, behavior: 'smooth' });
    });
    box.addEventListener('scroll', updateBtnState, { passive: true });
    // Initial state + after chips render
    setTimeout(updateBtnState, 100);
    // Also update when window resizes
    window.addEventListener('resize', updateBtnState);
  }

  /* =========================================================================
     国家列表
     ========================================================================= */
  function loadCountries() {
    var box = document.getElementById('countryChips');
    fetch(getGeoUrl('COUNTRIES'))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var list = (d && d.data && d.data.countries) ? d.data.countries : [];
        state.countries = list.slice().sort(function (a, b) {
          return (a.name_zh || '').localeCompare(b.name_zh || '', 'zh');
        });
        renderChips(state.countries);
        if (!state.countries.length) {
          box.innerHTML = '<div class="chips-empty">暂无国家数据，请检查后端 /api/geo/countries 接口。</div>';
        } else {
          setStatus('已加载 ' + state.countries.length + ' 个国家');
          // Auto-select China so the user sees data immediately on all tabs.
          var defaultCountry = state.countries.find(function (c) { return c.iso3 === 'CHN'; })
            || state.countries[0];
          selectCountry(defaultCountry);
          // Scroll the chip into view so users can see which country is active.
          var activeChip = box.querySelector('.country-chip.active');
          if (activeChip && activeChip.scrollIntoView) {
            activeChip.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
          }
        }
      })
      .catch(function () {
        box.innerHTML = '<div class="chips-empty">国家列表加载失败，请稍后重试。</div>';
      });
  }

  function renderChips(list) {
    var box = document.getElementById('countryChips');
    var html = list.map(function (c) {
      return '<button class="country-chip" data-iso="' + escapeHtml(c.iso3) + '" data-zh="' + escapeHtml(c.name_zh) +
        '" data-en="' + escapeHtml(c.name_en) + '">' +
        '<span>' + escapeHtml(c.name_zh) + '</span>' +
        '<span class="cc-count">' + escapeHtml(c.city_count) + '</span></button>';
    }).join('');
    box.innerHTML = html;
    box.querySelectorAll('.country-chip').forEach(function (chip) {
      chip.addEventListener('click', function () {
        var iso = chip.getAttribute('data-iso');
        var c = state.countries.find(function (x) { return x.iso3 === iso; });
        if (c) selectCountry(c);
      });
    });
    // Update scroll button states after rendering
    var leftBtn = document.getElementById('chipsScrollLeft');
    var rightBtn = document.getElementById('chipsScrollRight');
    if (leftBtn) leftBtn.disabled = box.scrollLeft <= 2;
    if (rightBtn) rightBtn.disabled = box.scrollWidth <= box.clientWidth;
  }

  /* =========================================================================
     选择国家
     ========================================================================= */
  function selectCountry(country) {
    state.selected = country;
    state.weatherLoaded = false;
    // 高亮芯片
    document.querySelectorAll('.country-chip').forEach(function (c) {
      c.classList.toggle('active', c.getAttribute('data-iso') === country.iso3);
    });
    // 滚动到地图
    document.querySelector('.map-card').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    setStatus('加载 ' + country.name_zh + ' ...');
    // 加载城市 + 地图标记
    loadCities(country);
    // 加载人口 & 经济
    loadPopulationTab(country);
    loadEconomyTab(country);
    // 清空天气网格（稍后切到天气标签时按需加载）
    document.getElementById('weatherGrid').innerHTML = renderPlaceholder(
      'fa-cloud-sun-rain', '点击「城市天气」标签加载', '选择国家后将自动拉取各城市实时天气。'
    );
  }

  /* =========================================================================
     城市 & 地图标记
     ========================================================================= */
  function loadCities(country) {
    var hint = document.getElementById('mapHint');
    hint.innerHTML = '<i class="fas fa-spinner fa-pulse"></i>正在加载 ' + escapeHtml(country.name_zh) + ' 的城市...';
    fetch(getGeoUrl('COUNTRY_CITIES') + '?country=' + encodeURIComponent(country.iso3))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.data || !d.data.cities || !d.data.cities.length) {
          state.cities = [];
          state.cityLayer.clearLayers();
          hint.innerHTML = '<i class="fas fa-triangle-exclamation"></i>未找到 ' + escapeHtml(country.name_zh) + ' 的城市数据。';
          return;
        }
        state.cities = d.data.cities;
        renderCityMarkers(country, d.data.cities);
        hint.innerHTML = '<i class="fas fa-circle-info"></i>' + escapeHtml(country.name_zh) +
          ' 共 ' + d.data.cities.length + ' 个城市，点击标记查看实时天气。';
      })
      .catch(function () {
        state.cities = [];
        state.cityLayer.clearLayers();
        hint.innerHTML = '<i class="fas fa-triangle-exclamation"></i>城市数据加载失败。';
      });
  }

  function renderCityMarkers(country, cities) {
    var layer = state.cityLayer;
    layer.clearLayers();
    var pts = [];
    cities.forEach(function (c) {
      var lat = safeNum(c.lat), lon = safeNum(c.lon);
      if (lat == null || lon == null) return;
      pts.push([lat, lon]);
      var icon = L.divIcon({
        className: 'city-marker-wrap',
        html: '<div class="city-marker">' +
          '<div class="cm-pin"><i class="fas fa-location-dot"></i></div>' +
          '<div class="cm-label">' + escapeHtml(c.name_zh || c.name_en || '') + '</div>' +
          '</div>',
        iconSize: [30, 40],
        iconAnchor: [15, 40]
      });
      var marker = L.marker([lat, lon], { icon: icon });
      var nameZh = c.name_zh || c.name_en || '';
      marker.on('click', function () {
        marker.setPopupContent(buildCityPopup(country, nameZh, true));
        marker.openPopup();
        fetchCityWeather(country, nameZh).then(function (w) {
          marker.setPopupContent(buildCityPopup(country, nameZh, false, w));
          marker.openPopup();
        });
      });
      layer.addLayer(marker);
    });
    if (pts.length) {
      state.map.fitBounds(L.latLngBounds(pts).pad(0.2));
    }
  }

  function buildCityPopup(country, cityName, loading, w) {
    if (loading) {
      return '<div style="text-align:center;padding:6px 10px;color:var(--text-dim);font-size:0.8rem;">' +
        '<i class="fas fa-spinner fa-pulse"></i> 加载 ' + escapeHtml(cityName) + ' 天气...</div>';
    }
    if (!w) {
      return '<div style="padding:4px 6px;color:var(--red);font-size:0.8rem;"><i class="fas fa-cloud-slash"></i> ' +
        escapeHtml(cityName) + ' 天气获取失败</div>';
    }
    var now = w.now || {};
    var iconCat = now.iconCategory || 'unknown';
    var temp = (now.temp != null) ? now.temp : '--';
    var text = now.text || '';
    return '<div style="min-width:180px;">' +
      '<div style="font-weight:700;color:#fff;margin-bottom:4px;font-size:0.9rem;">' + escapeHtml(cityName) + '</div>' +
      '<div style="display:flex;align-items:center;gap:10px;">' +
        '<div style="width:40px;height:40px;">' + getIcon(iconCat).replace('width="48"', 'width="40"').replace('height="48"', 'height="40"') + '</div>' +
        '<div><div style="font-size:1.4rem;font-weight:800;color:#fff;">' + escapeHtml(temp) + '<small style="font-size:0.8rem;color:var(--text-dim);">°C</small></div>' +
        '<div style="font-size:0.76rem;color:var(--cyan);font-weight:600;">' + escapeHtml(text) + '</div></div>' +
      '</div></div>';
  }

  /* =========================================================================
     人口统计标签
     ========================================================================= */
  function loadPopLocations() {
    var cached = (typeof getCachedLocations === 'function') ? getCachedLocations() : null;
    if (cached) {
      state.popLocations = cached;
      return;
    }
    fetch(getPopulationUrl('LOCATIONS'))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var list = (d && d.data && d.data.locations) ? d.data.locations
          : (d && d.locations) ? d.locations : null;
        state.popLocations = list;
        if (list && typeof setCachedLocations === 'function') setCachedLocations(list);
      })
      .catch(function () { state.popLocations = null; });
  }

  function loadPopulationTab(country) {
    var kpiBox = document.getElementById('popKpi');
    var chartBox = document.getElementById('popChart');
    kpiBox.innerHTML = '';
    if (state.popChart) { state.popChart.clear(); }
    chartBox.innerHTML = '<div class="loading-block"><div class="spinner"></div>加载 ' +
      escapeHtml(country.name_zh) + ' 人口数据...</div>';

    // 通过 matchLocation 把 name_en 解析为数据集中精确的 location 名
    var resolved = null;
    var waited = 0;
    function go() {
      if (state.popLocations) {
        resolved = (typeof matchLocation === 'function')
          ? matchLocation(country.name_en, state.popLocations)
          : country.name_en;
        fetchPopulationData(country, resolved);
      } else if (waited < 20) {
        waited++; setTimeout(go, 250);
      } else {
        fetchPopulationData(country, country.name_en);
      }
    }
    go();
  }

  function fetchPopulationData(country, location) {
    var kpiBox = document.getElementById('popKpi');
    var chartBox = document.getElementById('popChart');
    var loc = location || country.name_en;
    var trendUrl = getPopulationUrl('BASE') + '?location=' + encodeURIComponent(loc);
    var densityUrl = getPopulationUrl('ATTRIBUTE_SERIES') + '?location=' + encodeURIComponent(loc) + '&attribute=PopDensity';

    Promise.all([
      fetch(trendUrl).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
      fetch(densityUrl).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
    ]).then(function (res) {
      var pop = res[0], dens = res[1];
      if (!pop || !pop.time || !pop.time.length) {
        kpiBox.innerHTML = '';
        chartBox.innerHTML = renderPlaceholder('fa-people-group', '暂无人口数据',
          '未在数据集中找到「' + escapeHtml(loc) + '」的人口记录。');
        return;
      }
      renderPopulationKpi(pop, dens, country);
      renderPopulationChart(pop, country);
    });
  }

  function renderPopulationKpi(pop, dens, country) {
    var total = pop.population[pop.population.length - 1];
    // 人口密度：优先取属性序列最新值，否则置空
    var density = (dens && dens.values && dens.values.length) ? dens.values[dens.values.length - 1] : null;
    // 增长率：用最近两年计算
    var n = pop.population.length, growth = null;
    if (n >= 2 && pop.population[n - 2]) {
      growth = ((pop.population[n - 1] - pop.population[n - 2]) / pop.population[n - 2]) * 100;
    }
    var latestYear = pop.time[pop.time.length - 1];
    var fmt = (typeof formatNumber === 'function') ? formatNumber : function (v) { return v; };

    document.getElementById('popKpi').innerHTML =
      kpiCard('fa-people-group', 'icon-cyan', '总人口', fmt(total), '人', latestYear + ' 年') +
      kpiCard('fa-grip', 'icon-magenta', '人口密度', (density != null ? fmt(density, 1) : '--'), '人/km²', latestYear + ' 年', 'kpi-magenta') +
      kpiCard('fa-arrow-trend-up', 'icon-gold', '增长率', (growth != null ? growth.toFixed(2) : '--'), '%', '同比 ' + latestYear + ' 年', 'kpi-gold');
  }

  function renderPopulationChart(pop, country) {
    var box = document.getElementById('popChart');
    box.innerHTML = '';
    if (!state.popChart) state.popChart = echarts.init(box);
    state.popChart.clear();

    var years = pop.time;
    var values = pop.population;
    var peaks = pop.peaks || [];
    var troughs = pop.troughs || [];
    var peakPts = [], troughPts = [];
    years.forEach(function (y, i) {
      if (peaks.indexOf(y) >= 0) peakPts.push([y, values[i]]);
      if (troughs.indexOf(y) >= 0) troughPts.push([y, values[i]]);
    });

    state.popChart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 12, right: 24, top: 30, bottom: 12, containLabel: true },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(2,6,16,0.92)',
        borderColor: 'rgba(5,213,255,0.4)',
        textStyle: { color: '#e2e8ff' },
        formatter: function (p) {
          var s = p[0].axisValue + ' 年<br>';
          p.forEach(function (it) { s += it.marker + ' ' + it.seriesName + ': <b>' + it.value.toLocaleString() + '</b><br>'; });
          return s;
        }
      },
      xAxis: {
        type: 'category', data: years, boundaryGap: false,
        axisLine: { lineStyle: { color: 'rgba(148,163,184,0.3)' } },
        axisLabel: { color: '#94a3b8' }
      },
      yAxis: {
        type: 'value',
        axisLine: { show: false },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } },
        axisLabel: { color: '#94a3b8', formatter: function (v) { return formatNumber(v); } }
      },
      series: [
        {
          name: '总人口', type: 'line', smooth: true, data: values,
          symbol: 'none',
          lineStyle: { width: 2.5, color: '#05d5ff' },
          areaStyle: {
            color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [{ offset: 0, color: 'rgba(5,213,255,0.35)' }, { offset: 1, color: 'rgba(5,213,255,0.02)' }] }
          }
        },
        { name: '峰值', type: 'scatter', data: peakPts, symbolSize: 9, itemStyle: { color: '#d946ef' } },
        { name: '谷值', type: 'scatter', data: troughPts, symbolSize: 9, itemStyle: { color: '#fbbf24' } }
      ]
    });
    state.popChart.resize();
  }

  /* =========================================================================
     经济指标标签
     ========================================================================= */
  function loadEconomyTab(country) {
    var kpiBox = document.getElementById('econKpi');
    var chartBox = document.getElementById('econChart');
    kpiBox.innerHTML = '';
    if (state.econChart) { state.econChart.clear(); }
    chartBox.innerHTML = '<div class="loading-block"><div class="spinner"></div>加载 ' +
      escapeHtml(country.name_zh) + ' 经济数据...</div>';

    var base = getEconomyUrl(); // -> /api/economy
    var urls = [
      base + '/trend?country=' + encodeURIComponent(country.iso3) + '&indicator=' + ECON.GDP_TOTAL,
      base + '/trend?country=' + encodeURIComponent(country.iso3) + '&indicator=' + ECON.GDP_PER_CAPITA,
      base + '/trend?country=' + encodeURIComponent(country.iso3) + '&indicator=' + ECON.GDP_GROWTH
    ];

    Promise.all(urls.map(function (u) {
      return fetch(u).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
    })).then(function (res) {
      // 统一响应格式：{ code, msg, data } —— 解包 data 负载
      var gdp = res[0] ? res[0].data : null;
      var perCap = res[1] ? res[1].data : null;
      var growth = res[2] ? res[2].data : null;
      if (!gdp || !gdp.years || !gdp.years.length) {
        kpiBox.innerHTML = '';
        chartBox.innerHTML = renderPlaceholder('fa-coins', '暂无经济数据',
          '未找到「' + escapeHtml(country.iso3) + '」的 GDP 记录，可能数据集未覆盖该国。');
        return;
      }
      renderEconomyKpi(gdp, perCap, growth);
      renderEconomyChart(gdp, country);
    });
  }

  function renderEconomyKpi(gdp, perCap, growth) {
    var fmt = (typeof formatNumber === 'function') ? formatNumber : function (v) { return v; };
    var gdpVal = lastOf(gdp), perVal = lastOf(perCap), groVal = lastOf(growth);
    var gdpYear = lastYear(gdp), perYear = lastYear(perCap), groYear = lastYear(growth);

    document.getElementById('econKpi').innerHTML =
      kpiCard('fa-coins', 'icon-gold', 'GDP 总量', (gdpVal != null ? fmt(gdpVal, 2) : '--'), (gdp ? (gdp.unit || '美元') : '美元'), gdpYear + ' 年', 'kpi-gold') +
      kpiCard('fa-user', 'icon-cyan', '人均 GDP', (perVal != null ? fmt(perVal, 1) : '--'), (perCap ? (perCap.unit || '美元/人') : '美元/人'), perYear + ' 年') +
      kpiCard('fa-arrow-trend-up', 'icon-magenta', 'GDP 增长率', (groVal != null ? Number(groVal).toFixed(2) : '--'), '%', groYear + ' 年', 'kpi-magenta');
  }

  function renderEconomyChart(gdp, country) {
    var box = document.getElementById('econChart');
    box.innerHTML = '';
    if (!state.econChart) state.econChart = echarts.init(box);
    state.econChart.clear();

    var years = gdp.years;
    var values = gdp.values;

    state.econChart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 12, right: 24, top: 30, bottom: 12, containLabel: true },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(2,6,16,0.92)',
        borderColor: 'rgba(5,213,255,0.4)',
        textStyle: { color: '#e2e8ff' },
        formatter: function (p) {
          var s = p[0].axisValue + ' 年<br>';
          p.forEach(function (it) { s += it.marker + ' ' + it.seriesName + ': <b>$' + Number(it.value).toLocaleString() + '</b><br>'; });
          return s;
        }
      },
      xAxis: {
        type: 'category', data: years,
        axisLine: { lineStyle: { color: 'rgba(148,163,184,0.3)' } },
        axisLabel: { color: '#94a3b8' }
      },
      yAxis: {
        type: 'value',
        axisLine: { show: false },
        splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } },
        axisLabel: { color: '#94a3b8', formatter: function (v) { return formatNumber(v); } }
      },
      series: [{
        name: 'GDP (当前美元)', type: 'bar', data: values,
        barWidth: '60%',
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: [{ offset: 0, color: '#d946ef' }, { offset: 1, color: '#05d5ff' }] }
        }
      }]
    });
    state.econChart.resize();
  }

  function lastOf(d) { return (d && d.values && d.values.length) ? d.values[d.values.length - 1] : null; }
  function lastYear(d) { return (d && d.years && d.years.length) ? d.years[d.years.length - 1] : '--'; }

  /* ---------- KPI 卡片渲染 ---------- */
  function kpiCard(icon, iconCls, label, value, unit, sub, extraCls) {
    return '<div class="kpi ' + (extraCls || '') + '">' +
      '<div class="kpi-label"><i class="fas ' + icon + '"></i>' + escapeHtml(label) + '</div>' +
      '<div class="kpi-value">' + escapeHtml(value) + '<small>' + escapeHtml(unit) + '</small></div>' +
      '<div class="kpi-sub">' + escapeHtml(sub) + '</div>' +
      '</div>';
  }

  function renderPlaceholder(icon, title, desc) {
    return '<div class="placeholder-msg"><i class="fas ' + icon + '"></i>' +
      '<h3>' + escapeHtml(title) + '</h3><p>' + escapeHtml(desc) + '</p></div>';
  }

  /* =========================================================================
     城市天气标签 — 批量端点 + 逐个渲染
     ========================================================================= */
  function loadWeatherTab(country, cities) {
    var grid = document.getElementById('weatherGrid');
    if (!cities.length) {
      grid.innerHTML = renderPlaceholder('fa-cloud-sun-rain', '暂无城市数据',
        '请先选择国家以加载城市列表。');
      return;
    }
    state.weatherLoaded = true;

    // Show skeleton cards immediately
    grid.innerHTML = cities.map(function (c) {
      var name = c.name_zh || c.name_en;
      return '<div class="w-card" data-city="' + escapeHtml(name) + '">' +
        '<div class="w-card-loading"><div class="spinner"></div>加载 ' + escapeHtml(name) + '...</div>' +
        '</div>';
    }).join('');

    setStatus('正在加载 ' + country.name_zh + ' 城市天气...');

    // Single batch request — backend fetches all cities in parallel
    var url = getGeoUrl('COUNTRY_WEATHER') + '?country=' + encodeURIComponent(country.iso3);
    fetch(url)
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.data || !d.data.cities) {
          grid.innerHTML = renderPlaceholder('fa-cloud-sun-rain', '天气加载失败',
            '无法获取 ' + escapeHtml(country.name_zh) + ' 的城市天气数据。');
          return;
        }
        // Render each card as data arrives (all at once from batch, but map over them)
        d.data.cities.forEach(function (w, i) {
          var c = cities[i] || { name_zh: w.location.name, name_en: w.location.name_en };
          renderWeatherCard(c, w, country);
        });
        setStatus('已加载 ' + country.name_zh + ' · ' + d.data.cities.length + ' 个城市天气');
      })
      .catch(function () {
        grid.innerHTML = renderPlaceholder('fa-cloud-sun-rain', '天气加载失败',
          '网络错误，请稍后重试。');
      });
  }

  function fetchCityWeather(country, cityName) {
    var url = getGeoUrl('CITY_WEATHER') + '?city=' + encodeURIComponent(cityName) + '&country=' + encodeURIComponent(country.iso3);
    return fetch(url).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { return d ? d.data : null; });
  }

  function renderWeatherCard(city, w, country) {
    var card = document.querySelector('.w-card[data-city="' + cssEscape(city.name_zh || city.name_en) + '"]');
    if (!card) return;
    if (!w || !w.now) {
      card.innerHTML = '<div class="w-card-error"><i class="fas fa-cloud-slash"></i>' + escapeHtml(city.name_zh || city.name_en) + '<br>天气获取失败</div>';
      return;
    }
    var now = w.now;
    var iconCat = now.iconCategory || 'unknown';
    var temp = (now.temp != null) ? now.temp : '--';
    var text = now.text || '';
    var loc = w.location || {};

    // County/district info from reverse geocode
    var countyHtml = '';
    if (loc.district || loc.province) {
      var countyText = loc.district || loc.province || '';
      if (countyText && countyText !== loc.name) {
        countyHtml = '<div class="w-card-county"><i class="fas fa-location-crosshairs"></i>' +
          escapeHtml(loc.province ? loc.province + ' · ' : '') + escapeHtml(countyText) + '</div>';
      }
    }

    var chips = [];
    if (w.air && w.air.aqi != null) {
      var aqiCat = w.air.category || '';
      var warn = !(aqiCat.indexOf('优') >= 0 || aqiCat.indexOf('良') >= 0);
      chips.push('<span class="wc-chip' + (warn ? ' wc-warn' : '') + '"><i class="fas fa-wind"></i>AQI ' +
        escapeHtml(w.air.aqi) + ' ' + escapeHtml(aqiCat) + '</span>');
    }
    if (now.windDir && now.windScale) {
      chips.push('<span class="wc-chip"><i class="fas fa-leaf"></i>' + escapeHtml(now.windDir) +
        '风 ' + escapeHtml(now.windScale) + '级</span>');
    }
    if (now.humidity) {
      chips.push('<span class="wc-chip"><i class="fas fa-droplet"></i>湿度 ' + escapeHtml(now.humidity) + '%</span>');
    }
    if (now.pressure) {
      chips.push('<span class="wc-chip"><i class="fas fa-gauge"></i>气压 ' + escapeHtml(now.pressure) + 'hPa</span>');
    }
    if (now.vis) {
      chips.push('<span class="wc-chip"><i class="fas fa-eye"></i>能见度 ' + escapeHtml(now.vis) + 'km</span>');
    }

    card.innerHTML =
      '<div class="w-card-head">' +
        '<div>' +
          '<div class="w-card-city">' + escapeHtml(city.name_zh || city.name_en) +
            (city.name_en ? '<small>' + escapeHtml(city.name_en) + '</small>' : '') + '</div>' +
          countyHtml +
        '</div>' +
        '<div class="w-card-icon">' + getIcon(iconCat) + '</div>' +
      '</div>' +
      '<div class="w-card-body">' +
        '<div class="w-card-temp">' + escapeHtml(temp) + '<small>°C</small></div>' +
        '<div class="w-card-text">' + escapeHtml(text) + '</div>' +
      '</div>' +
      (chips.length ? '<div class="w-card-chips">' + chips.join('') + '</div>' : '') +
      '<div class="w-card-expand"><div class="w-card-expand-inner">' +
        buildForecastSection(w) + buildIndicesSection(w) +
      '</div></div>' +
      '<div class="wc-toggle"><span>展开详情</span><i class="fas fa-chevron-down"></i></div>';

    // 点击切换展开
    card.addEventListener('click', function (e) {
      // 防止冒泡到地图等
      e.stopPropagation();
      card.classList.toggle('expanded');
      var span = card.querySelector('.wc-toggle span');
      if (span) span.textContent = card.classList.contains('expanded') ? '收起详情' : '展开详情';
    });
  }

  function buildForecastSection(w) {
    if (!w.forecast || !w.forecast.length) return '';
    var rows = w.forecast.map(function (f) {
      var day = f.fxDate ? f.fxDate.slice(5) : '--';
      var icon = getSmallIcon(f.iconDayCategory);
      var t = (f.tempMax != null && f.tempMin != null) ? (f.tempMax + '° / ' + f.tempMin + '°') : '--';
      var tx = f.textDay || '';
      return '<div class="wc-fc-row">' +
        '<span class="wc-fc-day">' + escapeHtml(day) + '</span>' +
        '<span class="wc-fc-icon">' + icon + '</span>' +
        '<span class="wc-fc-temp">' + escapeHtml(t) + '</span>' +
        '<span class="wc-fc-text">' + escapeHtml(tx) + '</span>' +
      '</div>';
    }).join('');
    return '<section><div class="wc-sec-title"><i class="fas fa-calendar-days"></i>未来 3 天</div>' + rows + '</section>';
  }

  function buildIndicesSection(w) {
    if (!w.indices || !w.indices.length) return '';
    var shown = {}, items = [];
    var priority = ['3', '8', '9', '5', '6'];
    priority.forEach(function (t) {
      for (var i = 0; i < w.indices.length; i++) {
        if (w.indices[i].type === t && !shown[t]) { shown[t] = true; items.push(w.indices[i]); break; }
      }
    });
    if (!items.length) items = w.indices.slice(0, 3);
    var rows = items.map(function (idx) {
      var label = IDX_NAMES[idx.type] || idx.name || '--';
      var detail = (idx.level || '') + ' ' + (idx.text || '');
      if (detail.length > 46) detail = detail.slice(0, 46) + '…';
      return '<div class="wc-idx-row"><strong>' + escapeHtml(label) + ':</strong>' + escapeHtml(detail) + '</div>';
    }).join('');
    return '<section><div class="wc-sec-title"><i class="fas fa-list-check"></i>生活指数</div>' + rows + '</section>';
  }

  /* 简易 CSS 选择器转义（城市名可能含特殊字符） */
  function cssEscape(s) {
    return String(s == null ? '' : s).replace(/["\\]/g, '\\$&');
  }

  /* ---------- 窗口尺寸变化时重排图表 ---------- */
  window.addEventListener('resize', function () {
    if (state.popChart) state.popChart.resize();
    if (state.econChart) state.econChart.resize();
    if (state.map) state.map.invalidateSize();
  });

  /* ---------- 启动 ---------- */
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
