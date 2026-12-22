/* hub.html 主逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
// ===== 原内联脚本块 1 =====
(function () {
  'use strict';

  /* ---------------- 认证状态 (see js/utils.js) ---------------- */

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  var adminSection = document.getElementById('adminSection');
  var adminCards = document.getElementById('adminCards');

  function setAdminVisible(isAdmin) {
    Array.prototype.forEach.call(document.querySelectorAll('.nav-admin-group'), function (el) {
      el.style.display = isAdmin ? '' : 'none';
    });
    adminSection.style.display = isAdmin ? '' : 'none';
    adminCards.style.display = isAdmin ? 'grid' : 'none';
  }

  async function doLogout() {
    try {
      var token = localStorage.getItem(AUTH_KEY);
      if (token) {
        await fetch(API.AUTH.LOGOUT, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token }
        });
      }
    } catch (e) { /* 忽略网络错误，本地仍清除 */ }
    localStorage.removeItem(AUTH_KEY);
    localStorage.removeItem('auth_refresh_token');
    localStorage.removeItem(USER_KEY);
    window.location.href = '/';
  }

  function buildUserMenu(idx, auth) {
    var name = (auth.user.username || auth.user.email || '用户') + '#' + auth.user.uid;
    var mid = 'userMenu_' + idx;
    var tid = 'userChip_' + idx;
    var lid = 'navLogout_' + idx;
    var html =
      '<div class="user-menu" id="' + mid + '">' +
      '  <button class="user-chip" type="button" id="' + tid + '">' +
      '    <i class="fas fa-circle-user"></i>' +
      '    <span class="user-name">' + esc(name) + '</span>' +
      '    <i class="fas fa-chevron-down"></i>' +
      '  </button>' +
      '  <div class="user-dropdown">' +
      '    <a href="profile.html"><i class="fas fa-id-card"></i> 个人中心</a>' +
      '    <a href="community.html"><i class="fas fa-users"></i> 我的社区</a>' +
      '    <div class="dd-sep"></div>' +
      '    <button type="button" class="logout-item" id="' + lid + '"><i class="fas fa-right-from-bracket"></i> 退出登录</button>' +
      '  </div>' +
      '</div>';
    return { html: html, mid: mid, tid: tid, lid: lid };
  }

  /* ---------------- 通知铃铛 ---------------- */
  function buildNotifBell(idx) {
    return '<div class="notif-wrap" id="notifWrap_' + idx + '">' +
      '<button class="notif-bell" type="button" id="notifBell_' + idx + '" aria-label="通知">' +
        '<i class="fas fa-bell"></i>' +
        '<span class="notif-badge" id="notifBadge_' + idx + '" style="display:none;">0</span>' +
      '</button>' +
      '<div class="notif-panel">' +
        '<div class="notif-head"><strong><i class="fas fa-bell"></i> 消息通知</strong>' +
          '<button type="button" class="notif-readall" id="notifReadAll_' + idx + '">全部已读</button></div>' +
        '<div class="notif-list" id="notifList_' + idx + '">' +
          '<div class="notif-empty"><i class="fas fa-bell-slash"></i>暂无消息</div></div>' +
      '</div>' +
    '</div>';
  }

  var NOTIF_TYPE_META = {
    like: { tag: '点赞', href: '' },
    comment: { tag: '评论', href: '' },
    bookmark: { tag: '收藏', href: '' },
    report_handled: { tag: '举报处理', href: '' },
    reputation_change: { tag: '信誉变动', href: 'profile.html' },
    jury_apply: { tag: '评审员申请', href: 'admin_moderation.html' },
    jury_result: { tag: '评审结果', href: 'community.html' },
    system: { tag: '系统', href: '' }
  };

  function notifTimeAgo(iso) {
    try {
      var d = new Date(iso);
      var diff = (Date.now() - d.getTime()) / 1000;
      if (isNaN(diff)) return '';
      if (diff < 60) return '刚刚';
      if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
      if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
      if (diff < 86400 * 30) return Math.floor(diff / 86400) + ' 天前';
      var p = function (n) { return String(n).padStart(2, '0'); };
      return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
    } catch (e) { return ''; }
  }

  function initNotifBell(idx, auth) {
    var wrap = document.getElementById('notifWrap_' + idx);
    if (!wrap) return;
    var bell = document.getElementById('notifBell_' + idx);
    var badge = document.getElementById('notifBadge_' + idx);
    var list = document.getElementById('notifList_' + idx);
    var readAllBtn = document.getElementById('notifReadAll_' + idx);
    var token = auth.token;

    async function fetchList() {
      try {
        var res = await fetch(API.COMMUNITY.NOTIFICATIONS + '?limit=30', {
          headers: { 'Authorization': 'Bearer ' + token }
        });
        var data = await res.json();
        if (data && data.code === 200 && data.data) return data.data;
      } catch (e) { /* ignore */ }
      return null;
    }

    function render(data) {
      if (!data) return;
      var unread = data.unread_count || 0;
      if (unread > 0) {
        badge.style.display = '';
        badge.textContent = unread > 99 ? '99+' : String(unread);
      } else {
        badge.style.display = 'none';
      }
      var notifs = data.notifications || [];
      if (!notifs.length) {
        list.innerHTML = '<div class="notif-empty"><i class="fas fa-bell-slash"></i>暂无消息</div>';
        return;
      }
      list.innerHTML = notifs.map(function (n) {
        var meta = NOTIF_TYPE_META[n.type] || { tag: '消息', href: '' };
        return '<div class="notif-item' + (n.is_read ? '' : ' unread') + '" data-id="' + n.id + '" data-type="' + esc(n.type) + '">' +
          '<span class="ni-dot"></span>' +
          '<div class="ni-body">' +
            '<span class="ni-tag">' + esc(meta.tag) + '</span>' +
            '<div class="ni-text">' + esc(n.content) + '</div>' +
            '<span class="ni-time">' + notifTimeAgo(n.created_at) + '</span>' +
          '</div>' +
        '</div>';
      }).join('');
    }

    function refresh() { return fetchList().then(render); }

    bell.addEventListener('click', function (e) {
      e.stopPropagation();
      var open = wrap.classList.toggle('open');
      if (open) refresh();
    });
    document.addEventListener('click', function (e) {
      if (!wrap.contains(e.target)) wrap.classList.remove('open');
    });

    readAllBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      fetch(API.COMMUNITY.NOTIFICATION_READ_ALL, {
        method: 'PUT',
        headers: { 'Authorization': 'Bearer ' + token }
      }).then(refresh).catch(function () { });
    });

    list.addEventListener('click', function (e) {
      var item = e.target.closest ? e.target.closest('.notif-item') : null;
      if (!item) return;
      var id = item.getAttribute('data-id');
      var type = item.getAttribute('data-type');
      var meta = NOTIF_TYPE_META[type] || { href: '' };
      fetch(API.COMMUNITY.NOTIFICATION_READ(id), {
        method: 'PUT',
        headers: { 'Authorization': 'Bearer ' + token }
      }).then(function () {
        if (meta.href) { window.location.href = meta.href; }
        else { refresh(); wrap.classList.remove('open'); }
      }).catch(function () {
        if (meta.href) { window.location.href = meta.href; }
      });
    });

    refresh();
    // 后台标签页不轮询通知，避免无谓请求
    setInterval(function () { if (!document.hidden) refresh(); }, 60000);
  }

  function renderAuthTo(container, idx, auth) {
    if (auth) {
      var r = buildUserMenu(idx, auth);
      container.innerHTML = buildNotifBell(idx) + r.html;
      var menu = document.getElementById(r.mid);
      var chip = document.getElementById(r.tid);
      initNotifBell(idx, auth);
      chip.addEventListener('click', function (e) {
        e.stopPropagation();
        menu.classList.toggle('open');
      });
      document.addEventListener('click', function (e) {
        if (!menu.contains(e.target)) menu.classList.remove('open');
      });
      document.getElementById(r.lid).addEventListener('click', function () { doLogout(); });
    } else {
      container.innerHTML =
        '<a class="btn-auth btn-login" href="login.html"><i class="fas fa-right-to-bracket"></i> 登录</a>' +
        '<a class="btn-auth btn-register" href="register.html">注册</a>';
    }
  }

  function renderAuth() {
    var auth = getAuth();
    var isAdmin = !!(auth && auth.user.role === 1);
    setAdminVisible(isAdmin);
    var i = 0;
    Array.prototype.forEach.call(document.querySelectorAll('.nav-auth'), function (c) {
      renderAuthTo(c, i++, auth);
    });
  }

  renderAuth();

  /* ---------------- 页面内搜索 ---------------- */
  var PAGES = [
    { name: '人口趋势洞察', url: 'index.html', icon: 'fa-chart-line', color: 'icon-cyan', group: '数据洞察', keywords: '人口 趋势 折线 对比 排行 地球 首页 洞察' },
    { name: '全球人口经济对比', url: 'global_comparison.html', icon: 'fa-earth-americas', color: 'icon-blue', group: '数据洞察', keywords: '全球 对比 GDP 柱状 散点 年份 国家 KPI' },
    { name: '人口密度地图', url: 'population_density_map.html', icon: 'fa-map', color: 'icon-green', group: '数据洞察', keywords: '密度 地图 瓦片 热力 空间 分布 城市' },
    { name: '三维趋势预测', url: 'three_d_trend.html', icon: 'fa-cube', color: 'icon-orange', group: '数据洞察', keywords: '3D 三维 柱状 立体 旋转 趋势' },
    { name: '地理天气探索', url: 'weather_explorer.html', icon: 'fa-cloud-sun-rain', color: 'icon-cyan', group: '数据洞察', keywords: '地理 天气 城市 国家 地图 人口 经济 探索 预报' },
    { name: '人口数据预测', url: 'prediction.html', icon: 'fa-crystal-ball', color: 'icon-magenta', group: '预测分析', keywords: '人口 预测 XGBoost SHAP 机器学习 模型' },
    { name: '经济指标预测', url: 'economic_prediction.html', icon: 'fa-coins', color: 'icon-gold', group: '预测分析', keywords: '经济 GDP 增长率 人均 预测 多项式' },
    { name: '自定义人口预测', url: 'user_prediction.html', icon: 'fa-flask', color: 'icon-purple', group: '预测分析', keywords: '自定义 实验 出生率 死亡率 场景 模拟 参数' },
    { name: '省域时间机器', url: 'lab/time_machine.html', icon: 'fa-hourglass-half', color: 'icon-cyan', group: '未来实验室', keywords: '时间机器 回放 历史 快照 排名 演变 播放 年份 省份' },
    { name: '未来模拟器', url: 'lab/future_simulator.html', icon: 'fa-wand-magic-sparkles', color: 'icon-orange', group: '未来实验室', keywords: '未来 模拟 情景 预测 分位 置信区间 滑杆 推演 中位' },
    { name: 'AI 揭秘', url: 'lab/ai_insight.html', icon: 'fa-brain', color: 'icon-purple', group: '未来实验室', keywords: 'AI 揭秘 SHAP 解释 贡献度 特征重要性 黑箱 模型' },
    { name: '省份身份证', url: 'lab/city_id.html', icon: 'fa-address-card', color: 'icon-green', group: '未来实验室', keywords: '省份 身份证 雷达 位次 档案 画像 排名 六维' },
    { name: '年龄结构时间机器', url: 'lab/age_machine.html', icon: 'fa-user-clock', color: 'icon-magenta', group: '未来实验室', keywords: '年龄结构 老龄化 少子化 抚养比 65岁 0-14 年轻型 老龄社会 超老龄 门槛 阶段' },
    { name: '消失的县城', url: 'lab/county_shrink.html', icon: 'fa-arrow-trend-down', color: 'icon-indigo', group: '未来实验室', keywords: '县城 收缩 人口减少 连降 峰值回撤 黑龙江 东北 省级口径 县域 消失' },
    { name: '数据侦探', url: 'lab/detective.html', icon: 'fa-user-secret', color: 'icon-purple', group: '未来实验室', keywords: '侦探 问答 事实库 语义检索 数据出处 依据 大模型 追问 离线' },
    { name: '人口经济天气预报', url: 'lab/eco_weather.html', icon: 'fa-traffic-light', color: 'icon-gold', group: '未来实验室', keywords: '天气预报 信号灯 晴 多云 雨 GDP 出生率 死亡率 城镇化 预警 播放 排行' },
    { name: '社区论坛', url: 'community.html', icon: 'fa-users', color: 'icon-green', group: '社区 · AI', keywords: '社区 论坛 发帖 评论 点赞 收藏 举报 互动' },
    { name: 'AI 智能助手', url: 'ai_assistant.html', icon: 'fa-robot', color: 'icon-purple', group: '社区 · AI', keywords: 'AI 助手 问答 机器人 对话 大模型' },
    { name: '个人中心', url: 'profile.html', icon: 'fa-id-card', color: 'icon-cyan', group: '账户', keywords: '个人 中心 资料 账号 设置 密码' },
    { name: '访问统计', url: 'analytics.html', icon: 'fa-chart-radar', color: 'icon-magenta', group: '管理', keywords: '统计 PV UV 在线 访问 看板', admin: true },
    { name: '举报工单处理', url: 'admin_moderation.html', icon: 'fa-gavel', color: 'icon-red', group: '管理', keywords: '举报 工单 评审 处罚 封禁 风控', admin: true },
    { name: '下载日志管理', url: 'admin_downloads.html', icon: 'fa-download', color: 'icon-indigo', group: '管理', keywords: '下载 日志 审计 追溯 记录', admin: true },
    { name: 'API 文档', url: '/docs', icon: 'fa-code', color: 'icon-cyan', group: '管理', keywords: 'API 文档 swagger 接口 开发', admin: true },
    { name: 'ReDoc 文档', url: '/redoc', icon: 'fa-book', color: 'icon-magenta', group: '管理', keywords: 'redoc 文档 接口 规范 开发', admin: true }
  ];

  function visiblePages() {
    var auth = getAuth();
    var isAdmin = !!(auth && auth.user.role === 1);
    return PAGES.filter(function (p) { return !p.admin || isAdmin; });
  }

  function matchPage(p, q) {
    return (p.name + ' ' + p.keywords + ' ' + p.group).toLowerCase().indexOf(q) !== -1;
  }

  function resultsHtml(q) {
    var list = visiblePages();
    if (q) list = list.filter(function (p) { return matchPage(p, q); });
    if (!list.length) {
      return '<div class="search-empty"><i class="fas fa-robot"></i>未找到相关功能页面<br>换个关键词试试，如「人口」「GDP」「社区」</div>';
    }
    return list.slice(0, 8).map(function (p, i) {
      return '<a class="search-item' + (i === 0 ? ' active' : '') + '" href="' + p.url + '">' +
        '<span class="si-icon ' + p.color + '"><i class="fas ' + p.icon + '"></i></span>' +
        '<span><span class="si-name">' + p.name + '</span>' +
        '<span class="si-group">' + p.group + '</span></span></a>';
    }).join('');
  }

  var filterBar = document.getElementById('filterBar');
  var filterCount = document.getElementById('filterCount');
  var filterKeyword = document.getElementById('filterKeyword');
  var coreCards = Array.prototype.slice.call(document.querySelectorAll('#coreCards .card'));
  var lastInput = null;
  (function setCoreCount() {
    var secTitle = document.querySelector('.section-title .count');
    if (secTitle) secTitle.textContent = coreCards.length + ' 个功能页面';
  })();

  function filterCards(q) {
    var shown = 0;
    coreCards.forEach(function (card) {
      var hay = (card.getAttribute('data-search') || '').toLowerCase();
      var hit = !q || hay.indexOf(q) !== -1;
      card.classList.toggle('hidden', !hit);
      if (hit) shown++;
    });
    if (q) {
      filterBar.classList.add('show');
      filterCount.textContent = shown;
      filterKeyword.textContent = lastInput ? lastInput.value.trim() : '';
    } else {
      filterBar.classList.remove('show');
    }
  }

  function bindSearch(inputEl, resultsEl) {
    inputEl.addEventListener('input', function () {
      var q = inputEl.value.trim().toLowerCase();
      lastInput = inputEl;
      if (q) {
        resultsEl.innerHTML = resultsHtml(q);
      } else {
        resultsEl.innerHTML = '';
      }
      resultsEl.classList.toggle('show', !!q);
      filterCards(q);
    });
    inputEl.addEventListener('focus', function () {
      var q = inputEl.value.trim().toLowerCase();
      if (q) {
        resultsEl.innerHTML = resultsHtml(q);
        resultsEl.classList.add('show');
      }
    });
    inputEl.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        var first = resultsEl.querySelector('.search-item');
        if (first) { window.location.href = first.getAttribute('href'); }
      } else if (e.key === 'Escape') {
        inputEl.value = '';
        resultsEl.classList.remove('show');
        resultsEl.innerHTML = '';
        filterCards('');
        inputEl.blur();
      }
    });
  }

  // 桌面端搜索
  var searchInput = document.getElementById('navSearchInput');
  var searchResults = document.getElementById('searchResults');
  bindSearch(searchInput, searchResults);

  // 移动端搜索
  var mSearchInput = document.querySelector('.navSearchInputMobile');
  var mSearchResults = document.querySelector('.searchResultsMobile');
  if (mSearchInput && mSearchResults) {
    bindSearch(mSearchInput, mSearchResults);
  }

  document.addEventListener('click', function (e) {
    if (!e.target.closest('.nav-search')) {
      Array.prototype.forEach.call(document.querySelectorAll('.search-results'), function (r) {
        r.classList.remove('show');
      });
    }
  });

  document.getElementById('filterClear').addEventListener('click', function () {
    searchInput.value = '';
    if (mSearchInput) mSearchInput.value = '';
    searchResults.classList.remove('show');
    if (mSearchResults) mSearchResults.classList.remove('show');
    filterCards('');
  });

  /* ---------------- 轮播图 ---------------- */
  var carousel = document.getElementById('carousel');
  var slides = Array.prototype.slice.call(carousel.querySelectorAll('.slide'));
  var dotsBox = document.getElementById('carDots');
  var curIdx = 0, timer = null;

  slides.forEach(function (_, i) {
    var dot = document.createElement('button');
    dot.className = 'car-dot' + (i === 0 ? ' active' : '');
    dot.setAttribute('aria-label', '第 ' + (i + 1) + ' 张');
    dot.addEventListener('click', function () { go(i); });
    dotsBox.appendChild(dot);
  });
  var dots = Array.prototype.slice.call(dotsBox.children);

  function ensureBg(i) {
    var el = slides[i];
    if (!el) return;
    var bg = el.getAttribute('data-bg');
    if (bg && !el.style.backgroundImage) {
      el.style.backgroundImage = 'url("' + bg + '")';
      el.removeAttribute('data-bg');
    }
  }

  function go(i, userAction) {
    var len = slides.length;
    var nextIdx = ((i % len) + len) % len;
    if (nextIdx === curIdx && userAction) {
      // 刷新停留计时
      lastTickMs = Date.now();
      return;
    }
    curIdx = nextIdx;
    ensureBg(curIdx);
    // 当前张展示后再预取下一张，利用 5 秒停留时间加载，切换时不空白
    setTimeout(function () { ensureBg((curIdx + 1) % len); }, 500);
    slides.forEach(function (s, k) { s.classList.toggle('active', k === curIdx); });
    dots.forEach(function (d, k) { d.classList.toggle('active', k === curIdx); });
    lastTickMs = Date.now();
  }
  function next() { go(curIdx + 1, false); }

  // 用单一 setTimeout 循环：避免反复 clearInterval/setInterval 造成抖动
  var timer = null, paused = false;
  var INTERVAL_MS = 5000;
  var lastTickMs = Date.now();

  function tick() {
    stopLoop();
    timer = setTimeout(function () {
      if (!paused && !document.hidden) {
        var now = Date.now();
        if (now - lastTickMs >= INTERVAL_MS) {
          next();
          lastTickMs = Date.now();
        }
      }
      tick();
    }, 200);
  }
  function stopLoop() { if (timer) { clearTimeout(timer); timer = null; } }
  function startLoop() {
    lastTickMs = Date.now();
    tick();
  }
  function pause() { paused = true; }
  function resume() {
    paused = false;
    lastTickMs = Date.now();
  }

  document.getElementById('carPrev').addEventListener('click', function () { go(curIdx - 1, true); });
  document.getElementById('carNext').addEventListener('click', function () { go(curIdx + 1, true); });
  carousel.addEventListener('mouseenter', pause);
  carousel.addEventListener('mouseleave', resume);
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { pause(); stopLoop(); } else { startLoop(); }
  });
  // 首屏只加载第一张和下一张；其余图片在切换前按需加载
  ensureBg((curIdx + 1) % slides.length);
  startLoop();

  /* ---------------- 移动端菜单 ---------------- */
  var navToggle = document.getElementById('navToggle');
  var navMain = document.getElementById('navMain');

  navToggle.addEventListener('click', function () {
    var open = navMain.classList.toggle('open');
    navToggle.innerHTML = open ? '<i class="fas fa-xmark"></i>' : '<i class="fas fa-bars"></i>';
    navMain.setAttribute('aria-hidden', String(!open));
  });

  // 仅 navMain 内部的分组按钮生效（桌面端分组改为纯 :hover 悬浮展开）
  Array.prototype.forEach.call(document.querySelectorAll('#navMain .nav-group > .nav-item[type="button"]'), function (btn) {
    btn.addEventListener('click', function (e) {
      if (window.innerWidth <= 980) {
        e.preventDefault();
        btn.parentElement.classList.toggle('open');
      }
    });
  });

  // 点击菜单内链接后收起移动端面板
  navMain.addEventListener('click', function (e) {
    if (e.target.closest('a') && window.innerWidth <= 980) {
      navMain.classList.remove('open');
      navToggle.innerHTML = '<i class="fas fa-bars"></i>';
      navMain.setAttribute('aria-hidden', 'true');
    }
  });

})();

/* ================= 天气小组件 ================= */
(function () {
  'use strict';

  var widget = document.getElementById('weatherWidget');
  if (!widget) return;

  // --- animated SVG icon templates ---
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
      + '<circle cx="24" cy="24" r="6" fill="#fde68a"/>'
      + '</svg>',

    cloudy: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-sun-rays" transform="translate(-4 -4) scale(0.6)">'
      + '<line x1="24" y1="4" x2="24" y2="11" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '<line x1="38.5" y1="9.5" x2="33.5" y2="14.5" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '<line x1="44" y1="24" x2="37" y2="24" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '<line x1="4" y1="24" x2="11" y2="24" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>'
      + '</g>'
      + '<g class="w-cloud-bob">'
      + '<path d="M16 34 Q10 34 10 28 Q10 22 16 22 Q18 16 26 16 Q34 16 36 24 Q42 24 42 30 Q42 34 36 34 Z" '
      + 'fill="rgba(148,163,184,0.9)" stroke="rgba(148,163,184,1)" stroke-width="0.5"/>'
      + '</g>'
      + '</svg>',

    overcast: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M12 22 Q8 22 8 18 Q8 14 12 14 Q14 10 20 10 Q26 10 28 16 Q32 16 32 20 Q32 22 28 22 Z" '
      + 'fill="rgba(100,116,139,0.85)"/>'
      + '</g>'
      + '<g class="w-cloud-bob" style="animation-delay:1s">'
      + '<path d="M16 38 Q12 38 12 34 Q12 30 16 30 Q18 26 24 26 Q30 26 32 32 Q38 32 38 36 Q38 38 32 38 Z" '
      + 'fill="rgba(148,163,184,0.9)"/>'
      + '</g>'
      + '</svg>',

    rain: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M14 24 Q8 24 8 18 Q8 12 14 12 Q16 6 24 6 Q32 6 34 14 Q40 14 40 20 Q40 24 34 24 Z" '
      + 'fill="rgba(100,116,139,0.95)" stroke="rgba(71,85,105,1)" stroke-width="0.5"/>'
      + '</g>'
      + '<line class="w-rain-drop" x1="16" y1="28" x2="14" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="24" y1="28" x2="22" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="32" y1="28" x2="30" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="20" y1="28" x2="18" y2="34" stroke="#38bdf8" stroke-width="2" stroke-linecap="round"/>'
      + '</svg>',

    thunder: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M14 22 Q8 22 8 16 Q8 10 14 10 Q16 4 24 4 Q32 4 34 12 Q40 12 40 18 Q40 22 34 22 Z" '
      + 'fill="rgba(71,85,105,0.95)" stroke="rgba(51,65,85,1)" stroke-width="0.5"/>'
      + '</g>'
      + '<path class="w-bolt" d="M24 24 L18 34 L22 34 L18 44 L28 30 L24 30 L28 24 Z" fill="#fbbf24" '
      + 'stroke="#f59e0b" stroke-width="0.5"/>'
      + '<line class="w-rain-drop" x1="14" y1="26" x2="12" y2="32" stroke="#38bdf8" stroke-width="1.5" stroke-linecap="round"/>'
      + '<line class="w-rain-drop" x1="34" y1="26" x2="32" y2="32" stroke="#38bdf8" stroke-width="1.5" stroke-linecap="round"/>'
      + '</svg>',

    snow: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-cloud-bob">'
      + '<path d="M14 22 Q8 22 8 16 Q8 10 14 10 Q16 4 24 4 Q32 4 34 12 Q40 12 40 18 Q40 22 34 22 Z" '
      + 'fill="rgba(186,194,210,0.95)" stroke="rgba(148,163,184,1)" stroke-width="0.5"/>'
      + '</g>'
      + '<g class="w-snow-flake" transform="translate(14 28)"><circle cx="0" cy="0" r="1.8" fill="#e0f2fe"/></g>'
      + '<g class="w-snow-flake" transform="translate(22 28)"><circle cx="0" cy="0" r="1.8" fill="#e0f2fe"/></g>'
      + '<g class="w-snow-flake" transform="translate(30 28)"><circle cx="0" cy="0" r="1.8" fill="#e0f2fe"/></g>'
      + '<g class="w-snow-flake" transform="translate(18 28)"><circle cx="0" cy="0" r="1.5" fill="#e0f2fe"/></g>'
      + '</svg>',

    fog: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<g class="w-fog-line" transform="translate(0 14)">'
      + '<path d="M6 4 Q14 0 22 4 Q30 8 42 4" stroke="rgba(148,163,184,0.6)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '<g class="w-fog-line" transform="translate(0 22)">'
      + '<path d="M4 4 Q14 8 24 4 Q32 0 44 4" stroke="rgba(148,163,184,0.7)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '<g class="w-fog-line" transform="translate(0 30)">'
      + '<path d="M6 4 Q14 0 22 4 Q30 8 42 4" stroke="rgba(148,163,184,0.6)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '<g class="w-fog-line" transform="translate(0 38)">'
      + '<path d="M4 4 Q14 8 24 4 Q32 0 44 4" stroke="rgba(148,163,184,0.5)" stroke-width="3" fill="none" stroke-linecap="round"/></g>'
      + '</svg>',

    haze: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<circle class="w-haze-ring" cx="24" cy="24" r="14" fill="none" stroke="rgba(148,163,184,0.4)" stroke-width="2"/>'
      + '<circle class="w-haze-ring" cx="24" cy="24" r="9" fill="none" stroke="rgba(148,163,184,0.5)" stroke-width="2"/>'
      + '<circle cx="24" cy="24" r="5" fill="rgba(148,163,184,0.3)"/>'
      + '</svg>',

    unknown: '<svg viewBox="0 0 48 48" width="48" height="48">'
      + '<path d="M14 30 Q8 30 8 24 Q8 18 14 18 Q16 12 24 12 Q32 12 34 20 Q40 20 40 26 Q40 30 34 30 Z" '
      + 'fill="rgba(148,163,184,0.6)" stroke="rgba(148,163,184,0.8)" stroke-width="0.5"/>'
      + '<text x="24" y="40" text-anchor="middle" font-size="8" fill="rgba(148,163,184,0.8)">?</text>'
      + '</svg>'
  };

  // small icon for forecast rows
  var SMALL_ICONS = {};
  Object.keys(ICONS).forEach(function (k) {
    SMALL_ICONS[k] = ICONS[k].replace(/width="48"/g, 'width="20"').replace(/height="48"/g, 'height="20"');
  });

  // --- QWeather indices name map (type -> short label) ---
  var IDX_NAMES = {
    '1': '运动', '2': '洗车', '3': '穿衣', '4': '钓鱼', '5': '紫外线',
    '6': '旅游', '7': '花粉', '8': '舒适度', '9': '感冒', '10': '空气污染',
    '11': '空调', '12': '过敏', '13': '太阳镜', '14': '风寒', '15': '交通', '16': '路况'
  };

  // --- helpers ---
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function getIcon(category) {
    return ICONS[category] || ICONS.unknown;
  }

  function getSmallIcon(category) {
    return SMALL_ICONS[category] || SMALL_ICONS.unknown;
  }

  function buildLocationName(loc) {
    if (!loc) return '未知位置';
    var parts = [];
    if (loc.adm1 && loc.adm1 !== loc.name) parts.push(loc.adm1);
    if (loc.adm2 && loc.adm2 !== loc.name && loc.adm2 !== loc.adm1) parts.push(loc.adm2);
    if (loc.name) parts.push(loc.name);
    // prefer county-level: if adm2 is county-level, use it
    if (loc.adm2 && loc.adm2 !== loc.name) return loc.adm2;
    return parts.join(' · ') || loc.name || '未知位置';
  }

  // --- render ---
  function render(d) {
    if (!d || !d.now) {
      widget.className = 'w-widget w-error';
      widget.innerHTML = '<i class="fas fa-cloud-slash"></i> <span>天气数据获取失败</span>';
      return;
    }

    var now = d.now;
    var loc = buildLocationName(d.location);
    var iconCat = now.iconCategory || 'unknown';
    var temp = now.temp || '--';
    var text = now.text || '';

    // chips: air quality + key indices
    var chips = [];
    if (d.air && d.air.aqi) {
      var aqiCat = d.air.category || '';
      var aqiColor = aqiCat.indexOf('优') >= 0 ? '' :
        (aqiCat.indexOf('良') >= 0 ? '' : ' w-chip-warn');
      chips.push('<span class="w-chip' + aqiColor + '"><i class="fas fa-wind"></i>AQI ' +
        esc(d.air.aqi) + ' ' + esc(aqiCat) + '</span>');
    }

    // find UV index (type 5)
    if (d.indices && d.indices.length) {
      for (var i = 0; i < d.indices.length; i++) {
        var idx = d.indices[i];
        if (idx.type === '5' || idx.name === '紫外线指数') {
          chips.push('<span class="w-chip"><i class="fas fa-sun"></i>UV ' +
            esc(idx.level || idx.category || '--') + '</span>');
          break;
        }
      }
    }

    // wind chip
    if (now.windDir && now.windScale) {
      chips.push('<span class="w-chip"><i class="fas fa-leaf"></i>' +
        esc(now.windDir) + '风 ' + esc(now.windScale) + '级</span>');
    }

    // humidity chip
    if (now.humidity) {
      chips.push('<span class="w-chip"><i class="fas fa-droplet"></i>湿度 ' +
        esc(now.humidity) + '%</span>');
    }

    // --- detail section ---
    var detail = '';

    // forecast
    if (d.forecast && d.forecast.length) {
      detail += '<div class="w-sec"><div class="w-sec-title">未来天气</div>';
      d.forecast.forEach(function (f) {
        var dayLabel = f.fxDate ? f.fxDate.slice(5) : '--';
        var icon = getSmallIcon(f.iconDayCategory);
        detail += '<div class="w-fc-row">' +
          '<span class="w-fc-day">' + esc(dayLabel) + '</span>' +
          '<span class="w-fc-icon">' + icon + '</span>' +
          '<span class="w-fc-temp">' + esc(f.tempMax || '--') + '° / ' + esc(f.tempMin || '--') + '°</span>' +
          '</div>';
      });
      detail += '</div>';
    }

    // astronomy
    if (d.astronomy) {
      detail += '<div class="w-sec"><div class="w-sec-title">天文</div><div class="w-astro">';
      if (d.astronomy.sun) {
        var sr = (d.astronomy.sun.sunrise || '').replace(/^.*T/, '').replace(/\+.*$/, '');
        var ss = (d.astronomy.sun.sunset || '').replace(/^.*T/, '').replace(/\+.*$/, '');
        detail += '<span><i class="fas fa-sun"></i> ' + esc(sr || '--') +
          ' - ' + esc(ss || '--') + '</span>';
      }
      if (d.astronomy.moon) {
        detail += '<span><i class="fas fa-moon"></i> ' + esc(d.astronomy.moon.moonPhase || '--') + '</span>';
      }
      detail += '</div></div>';
    }

    // indices (show 3 most useful: clothing, comfort, cold)
    if (d.indices && d.indices.length) {
      var shown = {};
      var priority = ['3', '8', '9'];
      var idxItems = [];
      d.indices.forEach(function (idx) {
        if (priority.indexOf(idx.type) >= 0 && !shown[idx.type]) {
          shown[idx.type] = true;
          idxItems.push(idx);
        }
      });
      if (idxItems.length) {
        detail += '<div class="w-sec"><div class="w-sec-title">生活指数</div>';
        idxItems.forEach(function (idx) {
          var label = IDX_NAMES[idx.type] || idx.name || '--';
          detail += '<div style="font-size:0.7rem;color:var(--text-dim);padding:2px 0;">' +
            '<strong style="color:var(--cyan)">' + esc(label) + ':</strong> ' +
            esc(idx.level || '') + ' ' + esc(idx.text || '').slice(0, 40) + '…</div>';
        });
        detail += '</div>';
      }
    }

    // warnings
    if (d.warning && d.warning.length) {
      detail += '<div class="w-sec"><div class="w-sec-title">天气预警</div>';
      d.warning.forEach(function (w) {
        var wType = (w.eventType && w.eventType.name) || w.typeName || '';
        var wColor = (w.color && w.color.code) || w.level || '';
        var wDesc = w.description || w.text || '';
        detail += '<div class="w-warn-item"><strong>' + esc(wType) + ' ' +
          esc(wColor) + '色预警</strong><br>' + esc(wDesc).slice(0, 60) + '…</div>';
      });
      detail += '</div>';
    }

    widget.className = 'w-widget';
    widget.innerHTML =
      '<div class="w-main">' +
        '<div class="w-icon">' + getIcon(iconCat) + '</div>' +
        '<div class="w-info">' +
          '<div class="w-temp">' + esc(temp) + '<small>°C</small></div>' +
          '<div class="w-text">' + esc(text) + '</div>' +
        '</div>' +
      '</div>' +
      '<div class="w-loc"><i class="fas fa-location-dot"></i>' + esc(loc) + '</div>' +
      (chips.length ? '<div class="w-chips">' + chips.join('') + '</div>' : '') +
      '<button class="w-toggle" type="button" id="wToggleBtn">展开详情 <i class="fas fa-chevron-down"></i></button>' +
      '<div class="w-detail"><div class="w-detail-inner">' + detail + '</div></div>';

    var btn = document.getElementById('wToggleBtn');
    if (btn) {
      btn.addEventListener('click', function () {
        widget.classList.toggle('w-open');
        var isOpen = widget.classList.contains('w-open');
        btn.innerHTML = (isOpen ? '收起' : '展开详情') + ' <i class="fas fa-chevron-down"></i>';
      });
    }
  }

  // --- geolocation + fetch ---
  // Default fallback location (Beijing: 39.9042, 116.4074) used as the final
  // fallback when both browser geolocation AND server-side IP locating fail.
  var DEFAULT_LAT = 39.9042;
  var DEFAULT_LON = 116.4074;
  var DEFAULT_NAME = '北京';

  function init() {
    // Show Beijing weather immediately so the widget is never blank while
    // we resolve the user's actual location in the background.
    fetchWeather(DEFAULT_LAT, DEFAULT_LON, DEFAULT_NAME);

    // Strategy 1: Browser Geolocation API (most accurate when HTTPS grants)
    var geoStarted = false;
    try {
      if (navigator.geolocation) {
        geoStarted = true;
        navigator.geolocation.getCurrentPosition(
          function (pos) {
            fetchWeather(pos.coords.latitude, pos.coords.longitude);
          },
          function () { tryIpLocate(); },
          { timeout: 5000, enableHighAccuracy: false, maximumAge: 600000 }
        );
      }
    } catch (e) { /* security error in non-HTTPS contexts */ }

    // Strategy 2: IP-based geolocation via backend (works on HTTP)
    // Run in parallel as backup; if browser geolocation succeeds first,
    // its result will already be rendered.
    if (!geoStarted) tryIpLocate();
    else setTimeout(tryIpLocate, 6000); // only if geo hasn't returned yet
  }

  function tryIpLocate() {
    var base = (typeof API !== 'undefined' ? API.BASE : '');
    fetch(base + (typeof getGeoUrl === 'function' ? getGeoUrl('IP_LOCATE') : '/api/geo/ip-locate'))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var info = d && d.data;
        if (info && info.available && info.lat != null && info.lon != null) {
          var name = info.district || info.city || info.province || '当前位置';
          fetchWeather(info.lat, info.lon, name);
        }
      })
      .catch(function () { /* keep Beijing fallback */ });
  }

  function fetchWeather(lat, lon, fallbackName) {
    var base = (typeof API !== 'undefined' ? API.BASE : '');
    var weatherUrl = (typeof API !== 'undefined' ? API.BASE + API.WEATHER.ALL : base + '/api/weather/all') + '?lat=' + lat + '&lon=' + lon;
    var geoUrl = (typeof getGeoUrl === 'function' ? getGeoUrl('REVERSE_GEOCODE') : base + '/api/geo/reverse-geocode') + '?lat=' + lat + '&lon=' + lon;

    Promise.all([
      fetch(weatherUrl).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
      fetch(geoUrl).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
    ]).then(function (results) {
      var d = results[0] && results[0].data;
      var geo = results[1] && results[1].data;
      if (d && geo && geo.city) {
        d.location = {
          name: geo.district || geo.city,
          adm1: geo.province || '',
          adm2: geo.district || '',
          country: geo.country || ''
        };
      } else if (d && fallbackName) {
        d.location = { name: fallbackName, adm1: '', adm2: '', country: '' };
      }
      if (d) render(d);
      else {
        widget.className = 'w-widget w-error';
        widget.innerHTML = '<i class="fas fa-cloud-slash"></i> <span>天气数据获取失败</span>';
      }
    });

    // auto-refresh every 15 minutes
    setTimeout(function () { fetchWeather(lat, lon, fallbackName); }, 900000);
  }

  // delay init slightly to not block initial page render
  setTimeout(init, 500);
})();

// ===== 原内联脚本块 2 =====
// Hero KPI cards — fetch real-time population & economy data
(function () {
  'use strict';
  var base = (typeof API !== 'undefined' ? API.BASE : '');

  function formatBig(n, suffix) {
    suffix = suffix || '';
    if (n >= 1e12) return (n / 1e12).toFixed(2) + ' 万亿' + suffix;
    if (n >= 1e8) return (n / 1e8).toFixed(2) + ' 亿' + suffix;
    if (n >= 1e4) return (n / 1e4).toFixed(2) + ' 万' + suffix;
    return Math.round(n).toString() + suffix;
  }

  function setText(id, text) {
    var el = document.getElementById(id);
    if (el) el.textContent = text;
  }

  var popYear = new Date().getFullYear();

  // World population for the current year
  fetch(getPopulationUrl('BASE') + '?location=World&start_year=' + popYear + '&end_year=' + popYear)
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (d) {
      if (d && d.population && d.population.length) {
        // API returns actual population counts (already scaled)
        var val = d.population[d.population.length - 1];
        setText('statWorldPop', formatBig(val, ' 人'));
        setText('statPopYear', String(d.time[d.time.length - 1]));
      } else {
        setText('statWorldPop', '暂无');
        setText('statPopYear', String(popYear));
      }
    })
    .catch(function () {
      setText('statWorldPop', '暂无');
      setText('statPopYear', String(popYear));
    });

  // China GDP latest available year
  fetch(getEconomyUrl('SUMMARY') + '?country=China&indicator=GDP_current_USD')
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (d) {
      if (d && d.data && d.data.latest != null) {
        setText('statChinaGdp', '$' + formatBig(d.data.latest, ''));
        setText('statGdpYear', String(d.data.latest_year));
      } else {
        setText('statChinaGdp', '暂无');
        setText('statGdpYear', '--');
      }
    })
    .catch(function () {
      setText('statChinaGdp', '暂无');
      setText('statGdpYear', '--');
    });

  // Count of locations in the population dataset
  var cachedLocations = (typeof getCachedLocations === 'function') ? getCachedLocations() : null;
  if (cachedLocations) {
    setText('statLocations', String(cachedLocations.length));
  } else {
    fetch(getPopulationUrl('LOCATIONS'))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var list = d && d.data && d.data.locations ? d.data.locations : [];
        if (list.length && typeof setCachedLocations === 'function') setCachedLocations(list);
        setText('statLocations', String(list.length) || '--');
      })
      .catch(function () { setText('statLocations', '--'); });
  }

  // Count of countries in the economy dataset（数据基本不变，会话内复用）
  var cachedCountryCount = typeof cacheGet === 'function' ? cacheGet('hub:countryCount') : null;
  if (cachedCountryCount) {
    setText('statCountries', String(cachedCountryCount));
  } else {
    fetch(getEconomyUrl('COUNTRIES'))
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        var n = d && d.data && d.data.countries ? d.data.countries.length : 0;
        setText('statCountries', String(n) || '--');
        if (n && typeof cacheSet === 'function') cacheSet('hub:countryCount', n, 30 * 60 * 1000);
      })
      .catch(function () { setText('statCountries', '--'); });
  }
})();

// ===== 原内联脚本块 3 =====
/* ================= 资讯收藏（账号级，与小程序互通） ================= */
(function () {
  'use strict';

  var buttons = Array.prototype.slice.call(document.querySelectorAll('.news-fav'));
  if (!buttons.length) return;

  var toastEl = document.createElement('div');
  toastEl.className = 'hub-toast';
  document.body.appendChild(toastEl);
  var toastTimer = null;
  function showToast(msg, type) {
    toastEl.textContent = msg;
    toastEl.className = 'hub-toast show' + (type === 'error' ? ' error' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove('show'); }, 3200);
  }

  function setActive(btn, active) {
    btn.classList.toggle('active', active);
    var icon = btn.querySelector('i');
    if (icon) icon.className = active ? 'fas fa-bookmark' : 'fa-regular fa-bookmark';
    btn.setAttribute('aria-label', active ? '取消收藏' : '收藏该资讯');
  }

  function favId(btn) { return btn.getAttribute('data-fav-id'); }

  function loadState() {
    if (!getAuth()) return;
    apiRequest(API.USER_CONTENT.FAVORITES + '?item_type=news')
      .then(function (data) {
        var ids = (data && data.items ? data.items : []).map(function (it) { return it.item_id; });
        buttons.forEach(function (btn) {
          setActive(btn, ids.indexOf(favId(btn)) !== -1);
        });
      })
      .catch(function () { /* 静默：收藏状态非关键路径 */ });
  }

  buttons.forEach(function (btn) {
    btn.addEventListener('click', async function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (btn.disabled) return;
      if (!getAuth()) {
        showToast('请先登录后再收藏', 'error');
        setTimeout(function () { window.location.href = 'login.html'; }, 900);
        return;
      }
      btn.disabled = true;
      try {
        var res = await apiRequest(API.USER_CONTENT.FAVORITE_TOGGLE, {
          method: 'POST',
          body: { item_type: 'news', item_id: favId(btn) }
        });
        var favorited = !!(res && res.favorited);
        setActive(btn, favorited);
        showToast(favorited ? '已收藏，可在个人中心查看' : '已取消收藏');
      } catch (err) {
        showToast(err.message || '操作失败，请稍后重试', 'error');
      } finally {
        btn.disabled = false;
      }
    });
  });

  loadState();
})();
