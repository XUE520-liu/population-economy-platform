/* analytics.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
(function() {
  'use strict';

  // 统一使用 js/config.js 中的 API.ANALYTICS / API.AUTH，避免页面内硬编码路径
  const API_ANALYTICS = {
    ...API.ANALYTICS,
    ME: API.AUTH.ME,
  };

  let ws = null;
  let wsReconnectTimer = null;
  let wsReconnectAttempts = 0;
  let lastRefreshAt = 0;
  let currentUser = null;
  let displayedLogIds = new Set();  // track which log rows are already rendered

  // ============================================================
  // Toast
  // ============================================================
  let toastTimer;
  function showToast(msg, type = 'info') {
    const t = document.getElementById('toast');
    t.className = 'toast show ' + type;
    t.textContent = msg;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 4200);
  }

  // ============================================================
  // Auth (see js/utils.js)
  // ============================================================

  // 访问统计是管理员页面，在统一请求层（js/utils.js）之上补充 401/403 的页面级提示
  async function apiRequest(path, options = {}) {
    try {
      return await window.apiRequest(path, options);
    } catch (err) {
      if (err.code === 401) {
        showToast('请先登录管理员账号再查看访问统计', 'error');
        setTimeout(() => { location.href = 'login.html?redirect=' + encodeURIComponent(location.pathname); }, 900);
        throw err;
      }
      if (err.code === 403) {
        showToast('该页面仅允许管理员查看', 'error');
        const tbody = document.querySelector('#logTable tbody');
        tbody.innerHTML = `<tr><td colspan="9"><div class="empty"><i class="fas fa-lock"></i>权限不足：需要管理员角色 (role=1) 才能查看访问日志。</div></td></tr>`;
        stopRealtime();
        throw err;
      }
      throw err;
    }
  }

  // ============================================================
  // Rendering helpers
  // ============================================================
  function fmtTime(iso) {
    try {
      const d = new Date(iso);
      return d.toLocaleString('zh-CN', { hour12: false });
    } catch { return iso; }
  }
  function fmtNum(n) {
    if (n == null || !isFinite(n)) return '0';
    if (n >= 1e8) return (n / 1e8).toFixed(2) + '亿';
    if (n >= 1e4) return (n / 1e4).toFixed(1) + '万';
    return Number(n).toLocaleString('zh-CN');
  }
  function methodClass(m) {
    switch ((m || '').toUpperCase()) {
      case 'GET': return 'method m-get';
      case 'POST': return 'method m-post';
      case 'PUT': return 'method m-put';
      case 'PATCH': return 'method m-put';
      case 'DELETE': return 'method m-delete';
      default: return 'method m-other';
    }
  }
  function statusClass(code) {
    const s = Number(code) || 0;
    if (s >= 500) return 'status s-5xx';
    if (s >= 400) return 'status s-4xx';
    if (s >= 300) return 'status s-3xx';
    return 'status s-2xx';
  }

  function renderKPIs(data) {
    document.getElementById('kpiTotalPV').textContent = fmtNum(data.total_pv);
    document.getElementById('kpiTotalUV').textContent = fmtNum(data.total_uv);
    document.getElementById('kpiTodayPV').textContent = fmtNum(data.today_pv);
    document.getElementById('kpiTodayUV').textContent = fmtNum(data.today_uv);
    document.getElementById('kpiOnline').textContent = fmtNum(data.online_now);
    document.getElementById('kpiUpdated').textContent = fmtTime(data.updated_at);
  }

  function renderBars(containerId, items, labelKey, countKey) {
    const c = document.getElementById(containerId);
    if (!items || items.length === 0) {
      c.innerHTML = `<div class="empty"><i class="fas fa-inbox"></i>暂无数据</div>`;
      return;
    }
    const max = Math.max(1, ...items.map(x => x[countKey] || 0));
    c.innerHTML = items.map(it => {
      const w = Math.max(2, Math.round((it[countKey] / max) * 100));
      return `
        <div class="bar-row">
          <div class="bar-label" title="${it[labelKey] || ''}">${truncate(it[labelKey], 18)}</div>
          <div class="bar-track"><div class="bar-fill" style="width:${w}%"></div></div>
          <div class="bar-count">${fmtNum(it[countKey])}</div>
        </div>`;
    }).join('');
  }

  function truncate(s, n) {
    s = String(s || '');
    return s.length > n ? s.slice(0, n - 1) + '…' : s;
  }

  function renderTimeSeriesDays(data) {
    const c = document.getElementById('ts7d');
    if (!data || data.length === 0) {
      c.innerHTML = `<div class="empty"><i class="fas fa-inbox"></i>暂无数据</div>`;
      document.getElementById('sum7d').textContent = '0';
      return;
    }
    const max = Math.max(1, ...data.map(x => x.pv || 0));
    const sum = data.reduce((s, x) => s + (x.pv || 0), 0);
    document.getElementById('sum7d').textContent = fmtNum(sum);
    c.innerHTML = data.map(d => {
      const h = Math.max(2, Math.round((d.pv / max) * 100));
      const shortDate = d.date.slice(5).replace('-', '/');
      return `
        <div class="ts-bar-wrap">
          <div class="ts-bar" style="height:${h}%" data-tip="${d.date} · ${fmtNum(d.pv)} PV"></div>
          <div class="ts-bar-label">${shortDate}</div>
        </div>`;
    }).join('');
  }

  function renderTimeSeriesHours(data) {
    const c = document.getElementById('ts24h');
    if (!data || data.length === 0) {
      c.innerHTML = `<div class="empty"><i class="fas fa-inbox"></i>暂无数据</div>`;
      document.getElementById('peak24h').textContent = '0';
      return;
    }
    const max = Math.max(1, ...data.map(x => x.pv || 0));
    const peakIdx = data.reduce((bi, x, i, a) => (x.pv > a[bi].pv ? i : bi), 0);
    const peak = data[peakIdx];
    document.getElementById('peak24h').textContent =
      `${String(peak.hour).padStart(2,'0')}:00 · ${fmtNum(peak.pv)} PV`;
    c.innerHTML = data.map(d => {
      const h = Math.max(2, Math.round((d.pv / max) * 100));
      return `
        <div class="ts-bar-wrap">
          <div class="ts-bar" style="height:${h}%" data-tip="${String(d.hour).padStart(2,'0')}:00 · ${fmtNum(d.pv)} PV"></div>
          ${d.hour % 3 === 0 ? `<div class="ts-bar-label">${String(d.hour).padStart(2,'0')}</div>` : `<div class="ts-bar-label">&nbsp;</div>`}
        </div>`;
    }).join('');
  }

  function renderLog(rows) {
    const tbody = document.querySelector('#logTable tbody');
    if (!rows || rows.length === 0) {
      tbody.innerHTML = `<tr><td colspan="9"><div class="empty"><i class="fas fa-inbox"></i>暂无访问记录</div></td></tr>`;
      displayedLogIds.clear();
      return;
    }
    displayedLogIds.clear();
    rows.forEach(r => { if (r.id != null) displayedLogIds.add(r.id); });
    tbody.innerHTML = rows.map(r => renderLogRow(r)).join('');
  }

  function renderLogRow(r) {
    const geoText = r.geo_text || (r.geo ? (r.geo.country + ' ' + r.geo.city) : '') || '-';
    const isStranger = r.is_first_seen === true;
    const geoHtml = geoText && geoText !== '-'
      ? `<span class="geo ${isStranger ? 'stranger' : ''}" title="${escapeHtml(geoText)}"><i class="fas fa-location-dot"></i>${truncate(geoText, 22)}</span>`
      : `<span style="color:var(--text-dim)">-</span>`;
    return `
      <tr>
        <td>${fmtTime(r.ts)}</td>
        <td><span class="${methodClass(r.method)}">${(r.method || '?').toUpperCase()}</span></td>
        <td><span class="${statusClass(r.status)}">${r.status || '-'}</span></td>
        <td class="path"><a href="${r.path.startsWith('http') ? r.path : r.path}" target="_blank" rel="noreferrer">${truncate(r.path, 50)}</a></td>
        <td><span class="ip">${r.ip || '-'}</span></td>
        <td>${geoHtml}</td>
        <td class="lat">${r.latency_ms ?? '-'} ms</td>
        <td>${r.uid ? `<span class="uid-badge">#${r.uid}</span>` : `<span style="color:var(--text-dim)">匿名</span>`}</td>
        <td class="ua" title="${escapeHtml(r.ua || '')}">${truncate(r.ua, 28) || '-'}</td>
      </tr>`;
  }

  function prependLogRow(r) {
    const tbody = document.querySelector('#logTable tbody');
    if (r.id != null && displayedLogIds.has(r.id)) return;  // dedupe
    if (r.id != null) displayedLogIds.add(r.id);
    // Remove "empty" placeholder if present
    const emptyRow = tbody.querySelector('tr .empty');
    if (emptyRow) emptyRow.closest('tr').remove();
    const tr = document.createElement('tr');
    tr.innerHTML = renderLogRow(r);
    tr.style.animation = 'flash 1.2s ease';
    tbody.insertBefore(tr, tbody.firstChild);
    // Cap at 100 rows
    while (tbody.children.length > 100) {
      tbody.removeChild(tbody.lastChild);
    }
  }

  function renderTopIPs(items) {
    const c = document.getElementById('topIPs');
    if (!items || items.length === 0) {
      c.innerHTML = `<div class="empty"><i class="fas fa-inbox"></i>暂无数据</div>`;
      return;
    }
    const max = Math.max(1, ...items.map(x => x.pv || 0));
    c.innerHTML = items.map(it => {
      const w = Math.max(2, Math.round((it.pv / max) * 100));
      const geoText = it.geo_text || '-';
      return `
        <div class="bar-row">
          <div class="bar-label geo-label" title="${escapeHtml(it.ip + ' · ' + geoText)}">
            <span class="ip-line">${escapeHtml(it.ip || '-')}</span>
            <span class="geo-line">${escapeHtml(truncate(geoText, 24))}</span>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${w}%"></div></div>
          <div class="bar-count">${fmtNum(it.pv)}</div>
        </div>`;
    }).join('');
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, c => ({
      '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
    }[c]));
  }

  // ============================================================
  // Data loaders
  // ============================================================
  async function loadAll(showSuccessToast = false) {
    setRefreshing(true);
    try {
      const [summary, topPages, topIPs, recent] = await Promise.all([
        apiRequest(API_ANALYTICS.SUMMARY),
        apiRequest(API_ANALYTICS.TOP_PAGES + '?limit=10'),
        apiRequest(API_ANALYTICS.TOP_IPS + '?limit=10'),
        apiRequest(API_ANALYTICS.RECENT + '?limit=100'),
      ]);
      renderKPIs(summary);
      renderBars('topPages', topPages, 'path', 'pv');
      renderTopIPs(topIPs);
      renderTimeSeriesDays(summary.pv_last_7d || []);
      renderTimeSeriesHours(summary.pv_today_24h || []);
      renderLog(recent);
      lastRefreshAt = Date.now();
      if (showSuccessToast) showToast('数据已更新', 'success');
    } catch (e) {
      if (e.message !== '未登录' && e.message !== '权限不足') {
        console.error(e);
        showToast('加载失败: ' + (e.message || '未知错误'), 'error');
      }
    } finally {
      setRefreshing(false);
    }
  }

  // ============================================================
  // WebSocket real-time push
  // ============================================================
  function setWsStatus(state, text) {
    const pill = document.getElementById('wsStatusPill');
    const liveText = document.getElementById('liveText');
    pill.classList.remove('ws-connected', 'ws-reconnecting', 'ws-disconnected');
    if (state) pill.classList.add('ws-' + state);
    if (text) liveText.textContent = text;
  }

  function buildWsUrl() {
    const auth = getAuth();
    if (!auth) return null;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${proto}//${location.host}${API_ANALYTICS.WS}?token=${encodeURIComponent(auth.token)}`;
  }

  function initWebSocket() {
    const url = buildWsUrl();
    if (!url) {
      setWsStatus('disconnected', '未登录');
      return;
    }
    try {
      if (ws) { try { ws.close(); } catch (_) {} }
      ws = new WebSocket(url);
    } catch (e) {
      setWsStatus('disconnected', 'WS 创建失败');
      scheduleReconnect();
      return;
    }

    ws.onopen = () => {
      wsReconnectAttempts = 0;
      setWsStatus('connected', '实时监听中');
      const tag = document.getElementById('realtimeTag');
      if (tag) tag.textContent = 'WebSocket 实时';
    };

    ws.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      handleWsMessage(msg);
    };

    ws.onerror = () => {
      setWsStatus('reconnecting', '连接异常');
    };

    ws.onclose = (ev) => {
      ws = null;
      if (ev.code === 4401) {
        // Unauthorized — token invalid/expired
        setWsStatus('disconnected', '鉴权失败');
        showToast('登录已失效，请重新登录', 'error');
        localStorage.removeItem(AUTH_KEY);
        localStorage.removeItem(REFRESH_KEY);
        localStorage.removeItem(USER_KEY);
        setTimeout(() => { location.href = 'login.html?redirect=' + encodeURIComponent(location.pathname); }, 1000);
        return;
      }
      setWsStatus('reconnecting', '断线重连中…');
      scheduleReconnect();
    };
  }

  function scheduleReconnect() {
    if (wsReconnectTimer) return;
    wsReconnectAttempts++;
    // Exponential backoff capped at 30s
    const delay = Math.min(30000, 1000 * Math.pow(1.6, wsReconnectAttempts));
    const tag = document.getElementById('realtimeTag');
    if (tag) tag.textContent = `重连中 ${Math.round(delay / 1000)}s`;
    wsReconnectTimer = setTimeout(() => {
      wsReconnectTimer = null;
      initWebSocket();
    }, delay);
  }

  function stopRealtime() {
    if (wsReconnectTimer) { clearTimeout(wsReconnectTimer); wsReconnectTimer = null; }
    if (ws) { try { ws.close(); } catch (_) {} ws = null; }
    setWsStatus('disconnected', '已停止');
    const tag = document.getElementById('realtimeTag');
    if (tag) tag.textContent = '已停止';
  }

  function handleWsMessage(msg) {
    if (!msg || !msg.type) return;
    if (msg.type === 'hello') {
      // Connection acknowledged by server
      setWsStatus('connected', '实时监听中');
      return;
    }
    if (msg.type === 'new_access') {
      const ev = msg.data;
      if (!ev) return;
      // 1. Prepend to log table
      prependLogRow(ev);
      // 2. Bump KPI counters (optimistic)
      bumpKPI(ev);
      // 3. Show bottom-right alert
      showVisitorAlert(ev);
      // 4. Refresh "updated_at"
      document.getElementById('kpiUpdated').textContent = fmtTime(ev.ts);
    }
  }

  function bumpKPI(ev) {
    // total_pv +1; today_pv +1; online_now optimistically +0 (server recalcs on next manual refresh)
    const totalEl = document.getElementById('kpiTotalPV');
    const todayEl = document.getElementById('kpiTodayPV');
    if (totalEl) {
      const cur = parseInt(String(totalEl.textContent).replace(/[^\d]/g, ''), 10) || 0;
      totalEl.textContent = fmtNum(cur + 1);
    }
    if (todayEl) {
      const cur = parseInt(String(todayEl.textContent).replace(/[^\d]/g, ''), 10) || 0;
      todayEl.textContent = fmtNum(cur + 1);
    }
  }

  // ============================================================
  // Visitor alert (bottom-right toast stack)
  // ============================================================
  const MAX_ALERTS = 4;
  let alertCount = 0;

  function showVisitorAlert(ev) {
    const container = document.getElementById('visitorAlerts');
    if (!container) return;
    const isStranger = ev.is_first_seen === true;
    const geoText = ev.geo_text || '未知';
    const ip = ev.ip || 'unknown';
    const path = ev.path || '/';
    const method = (ev.method || 'GET').toUpperCase();
    const ts = ev.ts || new Date().toISOString();

    const alert = document.createElement('div');
    alert.className = 'visitor-alert' + (isStranger ? ' stranger' : '');
    alert.innerHTML = `
      <div class="va-header">
        <i class="fas fa-${isStranger ? 'user-shield' : 'bell'}"></i>
        <span>${isStranger ? '陌生访客首次访问' : '新访问'}</span>
        <span class="va-close" title="关闭"><i class="fas fa-xmark"></i></span>
      </div>
      <div class="va-body">
        <div><span class="va-ip">${escapeHtml(ip)}</span> · ${method}</div>
        <div class="va-geo"><i class="fas fa-location-dot"></i> ${escapeHtml(geoText)}</div>
        <div class="va-path" title="${escapeHtml(path)}">${escapeHtml(truncate(path, 40))}</div>
        <div class="va-time">${fmtTime(ts)}</div>
      </div>`;

    const closeBtn = alert.querySelector('.va-close');
    const removeAlert = () => {
      alert.classList.add('removing');
      setTimeout(() => alert.remove(), 300);
    };
    closeBtn.addEventListener('click', removeAlert);

    container.appendChild(alert);
    alertCount++;

    // Auto-dismiss after 6s (strangers after 10s)
    setTimeout(removeAlert, isStranger ? 10000 : 6000);

    // Cap stacked alerts
    while (container.children.length > MAX_ALERTS) {
      const oldest = container.firstChild;
      if (oldest) {
        oldest.classList.add('removing');
        setTimeout(() => oldest.remove(), 300);
      }
      break;
    }

    // Browser notification (optional, if permission granted)
    if (isStranger && 'Notification' in window && Notification.permission === 'granted') {
      try {
        new Notification('🚨 陌生访客告警', {
          body: `${ip} · ${geoText}\n${method} ${path}`,
          icon: '/favicon.ico',
        });
      } catch (_) {}
    }
  }

  // ============================================================
  // Refresh + boot
  // ============================================================
  function setRefreshing(on) {
    const btn = document.getElementById('refreshBtn');
    const icon = document.getElementById('refreshIcon');
    btn.disabled = !!on;
    icon.classList.toggle('fa-spin', !!on);
  }

  async function boot() {
    document.getElementById('refreshBtn').addEventListener('click', () => loadAll(true));

    // Ask for desktop notification permission (best-effort, non-blocking)
    if ('Notification' in window && Notification.permission === 'default') {
      try { Notification.requestPermission(); } catch (_) {}
    }

    // Auth check: we need an admin user with a token.
    const auth = getAuth();
    if (!auth) {
      showToast('请先登录管理员账号再查看访问统计', 'error');
      setTimeout(() => { location.href = 'login.html?redirect=' + encodeURIComponent(location.pathname); }, 800);
      return;
    }
    // Soft verify via /me
    try {
      currentUser = await apiRequest(API_ANALYTICS.ME);
      if (!currentUser || currentUser.role !== 1) {
        showToast('该页面仅允许管理员查看', 'error');
        const tbody = document.querySelector('#logTable tbody');
        tbody.innerHTML = `<tr><td colspan="9"><div class="empty"><i class="fas fa-lock"></i>您的账号角色不是管理员，无法查看访问日志。请使用管理员账号登录。</div></td></tr>`;
        document.querySelectorAll('.kpi-value, #ts7d, #ts24h, #topPages, #topIPs').forEach(el => {
          el.innerHTML = `<div class="empty"><i class="fas fa-lock"></i>无权限</div>`;
        });
        stopRealtime();
        return;
      }
    } catch (e) {
      // Errors are already handled
      return;
    }

    // Load everything + start WebSocket real-time push.
    await loadAll();
    initWebSocket();
  }

  boot().catch(err => {
    console.error(err);
    showToast('初始化失败: ' + (err.message || '未知错误'), 'error');
  });
})();
