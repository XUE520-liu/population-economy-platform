/* admin_moderation.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
(function() {
  let authUser = null;
  let authToken = null;

  function showToast(msg, type) {
    const toast = document.getElementById('toast');
    toast.innerHTML = '';
    const icon = document.createElement('i');
    icon.className = type === 'success' ? 'fas fa-check-circle' : type === 'error' ? 'fas fa-exclamation-circle' : 'fas fa-info-circle';
    toast.appendChild(icon);
    const span = document.createElement('span');
    span.textContent = msg;
    toast.appendChild(span);
    toast.className = 'toast ' + (type || 'info');
    requestAnimationFrame(() => toast.classList.add('show'));
    setTimeout(() => toast.classList.remove('show'), 3000);
  }

  async function apiCall(url, options) {
    const headers = { 'Content-Type': 'application/json' };
    if (authToken) headers['Authorization'] = 'Bearer ' + authToken;
    const res = await fetch(url, { ...options, headers });
    const text = await res.text();
    let data;
    try { data = JSON.parse(text); } catch { data = { code: res.ok ? 0 : -1, msg: text }; }
    if (data.code !== 0 && data.code !== 200 && data.code !== undefined) {
      throw new Error(data.msg || '请求失败');
    }
    return data;
  }

  function escapeHtml(str) {
    if (str == null) return '';
    const div = document.createElement('div');
    div.textContent = String(str);
    return div.innerHTML;
  }

  function formatTime(ts) {
    if (!ts) return '-';
    if (typeof ts === 'string' && !/[Z+\-]\d{2}:?\d{2}$/.test(ts)) {
      ts = ts + 'Z';
    }
    const d = new Date(ts);
    if (isNaN(d.getTime())) return ts;
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function initAuth() {
    const auth = getAuth();
    if (!auth || auth.user.role !== 1) {
      document.getElementById('lockedState').style.display = '';
      document.getElementById('adminContent').style.display = 'none';
      document.getElementById('heroStats').style.display = 'none';
      return false;
    }
    authUser = auth.user;
    authToken = auth.token;
    document.getElementById('lockedState').style.display = 'none';
    document.getElementById('adminContent').style.display = '';
    loadHeroStats();
    initTabs();
    loadReports();
    return true;
  }

  async function loadHeroStats() {
    try {
      const data = await apiCall(API.ADMIN_COMMUNITY.REPORTS + '?page=1&page_size=100');
      if (data.data && Array.isArray(data.data.reports)) {
        const reports = data.data.reports;
        let pending = 0, resolved = 0, today = 0;
        const todayStr = new Date().toISOString().split('T')[0];
        for (const r of reports) {
          if (r.status <= 2) pending++;
          else resolved++;
          if (r.created_at && r.created_at.startsWith(todayStr)) today++;
        }
        document.getElementById('pendingCount').textContent = pending;
        document.getElementById('resolvedCount').textContent = resolved;
        document.getElementById('todayCount').textContent = today;
      } else {
        document.getElementById('pendingCount').textContent = data.data && data.data.total ? data.data.total : '-';
        document.getElementById('resolvedCount').textContent = '-';
        document.getElementById('todayCount').textContent = '-';
      }
    } catch(e) {
      document.getElementById('pendingCount').textContent = '-';
      document.getElementById('resolvedCount').textContent = '-';
      document.getElementById('todayCount').textContent = '-';
    }
  }

  function initTabs() {
    const buttons = document.querySelectorAll('.tab-btn');
    buttons.forEach(btn => {
      btn.addEventListener('click', () => {
        const tab = btn.dataset.tab;
        buttons.forEach(b => b.classList.toggle('active', b === btn));
        document.querySelectorAll('.tab-content').forEach(c => {
          c.classList.toggle('active', c.id === 'tab-' + tab);
        });
        if (tab === 'users') loadUsers();
        if (tab === 'configs') loadConfigs();
        if (tab === 'logs') { logsPage = 1; loadLogs(); }
        if (tab === 'jury') { juryPage = 1; loadJuryApplications(); }
      });
    });
  }

  // ===== Jury Applications =====
  let juryPage = 1;
  const JURY_PAGE_SIZE = 10;

  async function loadJuryApplications() {
    const listEl = document.getElementById('juryAppList');
    const statusFilter = document.getElementById('juryStatusFilter');
    const status = statusFilter ? statusFilter.value : '';

    let url = API.ADMIN_COMMUNITY.JURY_APPLICATIONS + '?page=' + juryPage + '&page_size=' + JURY_PAGE_SIZE;
    if (status !== '') url += '&status=' + status;

    try {
      const data = await apiCall(url);
      if (data.code !== 200) throw new Error(data.msg || '加载失败');

      const apps = (data.data && data.data.applications) || [];
      const total = (data.data && data.data.total) || 0;

      if (apps.length === 0) {
        listEl.innerHTML = '<div class="empty-state" style="text-align:center;padding:40px;color:var(--text-dim);"><i class="fas fa-gavel" style="font-size:2rem;margin-bottom:10px;display:block;"></i>暂无评审员申请</div>';
        renderPagination('juryPagination', total, juryPage, JURY_PAGE_SIZE, loadJuryApplications);
        return;
      }

      const statusBadge = {
        0: '<span class="badge badge-pending">待审核</span>',
        1: '<span class="badge badge-resolved">已通过</span>',
        2: '<span class="badge badge-rejected">已驳回</span>',
      };

      let html = '';
      apps.forEach(app => {
        html +=
          '<div class="report-item" style="padding:16px;border-radius:12px;border:1px solid var(--border-cyan);background:rgba(10,18,30,0.5);margin-bottom:12px;">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">' +
              '<div style="display:flex;align-items:center;gap:10px;">' +
                '<i class="fas fa-user-graduate" style="color:var(--cyan);"></i>' +
                '<span style="font-weight:600;color:#fff;font-size:0.95rem;">' + escapeHtml(app.applicant_name) + '</span>' +
                '<span style="color:var(--text-dim);font-size:0.8rem;">UID: ' + app.applicant_uid + '</span>' +
                '<span style="color:var(--gold);font-size:0.8rem;">信誉分: ' + app.applicant_reputation + '</span>' +
                statusBadge[app.status] || '<span class="badge">' + app.status_text + '</span>' +
              '</div>' +
              '<span style="color:var(--text-dim);font-size:0.78rem;">' + formatTime(app.created_at) + '</span>' +
            '</div>' +
            '<div style="color:var(--text-dim);font-size:0.85rem;margin-bottom:6px;">' +
              '<strong style="color:var(--text-main);">申请理由:</strong> ' + escapeHtml(app.reason) +
            '</div>' +
            (app.qualification ? '<div style="color:var(--text-dim);font-size:0.85rem;margin-bottom:6px;"><strong style="color:var(--text-main);">资历/经验:</strong> ' + escapeHtml(app.qualification) + '</div>' : '') +
            (app.review_note ? '<div style="color:var(--magenta);font-size:0.82rem;margin-bottom:6px;"><strong>管理员备注:</strong> ' + escapeHtml(app.review_note) + '</div>' : '') +
            (app.status === 0 ?
              '<div style="display:flex;gap:10px;margin-top:10px;">' +
                '<button class="btn" onclick="reviewJuryApplication(' + app.id + ', 1)" style="background:linear-gradient(135deg,rgba(34,197,94,0.3),rgba(16,185,129,0.3));border-color:rgba(34,197,94,0.5);color:#22c55e;"><i class="fas fa-check"></i> 批准</button>' +
                '<button class="btn" onclick="reviewJuryApplication(' + app.id + ', 2)" style="background:linear-gradient(135deg,rgba(239,68,68,0.3),rgba(220,38,38,0.3));border-color:rgba(239,68,68,0.5);color:#ef4444;"><i class="fas fa-xmark"></i> 驳回</button>' +
              '</div>' : '') +
          '</div>';
      });

      listEl.innerHTML = html;
      renderPagination('juryPagination', total, juryPage, JURY_PAGE_SIZE, loadJuryApplications);
    } catch (e) {
      listEl.innerHTML = '<div class="empty-state" style="text-align:center;padding:40px;color:#ef4444;">加载失败: ' + escapeHtml(e.message) + '</div>';
    }
  }

  async function reviewJuryApplication(appId, action) {
    const note = prompt(action === 1 ? '批准备注（可选）:' : '驳回原因:');
    if (note === null) return;

    try {
      const data = await apiCall(API.ADMIN_COMMUNITY.JURY_APPLICATION_REVIEW(appId), {
        method: 'POST',
        body: JSON.stringify({ action: action, note: note || '' })
      });
      if (data.code === 200) {
        alert(action === 1 ? '已批准，用户已获得评审员资格' : '已驳回');
        loadJuryApplications();
      } else {
        alert(data.msg || '操作失败');
      }
    } catch (e) {
      alert('操作失败: ' + e.message);
    }
  }

  // ===== Pagination =====
  function renderPagination(containerId, total, currentPage, pageSize, callback) {
    const el = document.getElementById(containerId);
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    if (totalPages <= 1) {
      el.innerHTML = '<span class="page-info">共 ' + total + ' 条</span>';
      return;
    }
    let html = '';
    html += '<button ' + (currentPage <= 1 ? 'disabled' : '') + ' data-page="' + (currentPage - 1) + '"><i class="fas fa-chevron-left"></i></button>';
    const start = Math.max(1, currentPage - 2);
    const end = Math.min(totalPages, start + 4);
    for (let i = start; i <= end; i++) {
      html += '<button class="' + (i === currentPage ? 'active' : '') + '" data-page="' + i + '">' + i + '</button>';
    }
    html += '<button ' + (currentPage >= totalPages ? 'disabled' : '') + ' data-page="' + (currentPage + 1) + '"><i class="fas fa-chevron-right"></i></button>';
    html += '<span class="page-info">共 ' + total + ' 条 / 第 ' + currentPage + '/' + totalPages + ' 页</span>';
    el.innerHTML = html;
    el.querySelectorAll('button[data-page]').forEach(b => {
      b.addEventListener('click', () => callback(parseInt(b.dataset.page)));
    });
  }

  // ===== TAB 1: Reports =====
  let reportsPage = 1;
  const REPORTS_PAGE_SIZE = 10;

  async function loadReports(page) {
    if (page) reportsPage = page;
    const statusVal = document.getElementById('filterStatus').value;
    const severityVal = document.getElementById('filterSeverity').value;
    const keyword = (document.getElementById('filterKeyword').value || '').toLowerCase();

    const url = new URL(API.ADMIN_COMMUNITY.REPORTS, window.location.origin);
    url.searchParams.set('page', reportsPage);
    url.searchParams.set('page_size', REPORTS_PAGE_SIZE);
    if (statusVal !== '') url.searchParams.set('status', statusVal);
    if (severityVal !== '') url.searchParams.set('severity', severityVal);

    const listEl = document.getElementById('reportList');
    listEl.innerHTML = '<div class="loading"><i class="fas fa-spinner"></i> 加载举报列表...</div>';

    try {
      const data = await apiCall(url.toString());
      const reports = (data.data && data.data.reports) || [];
      const total = (data.data && data.data.total) || 0;

      let filtered = reports;
      if (keyword) {
        filtered = reports.filter(r => {
          return (r.reason && r.reason.toLowerCase().includes(keyword)) ||
                 (r.target_type && r.target_type.toLowerCase().includes(keyword)) ||
                 String(r.id).includes(keyword);
        });
      }

      if (filtered.length === 0) {
        listEl.innerHTML = '<div class="empty-state"><i class="fas fa-flag"></i><p>暂无举报记录</p></div>';
      } else {
        listEl.innerHTML = filtered.map(renderReportItem).join('');
        listEl.querySelectorAll('.report-item').forEach(el => {
          el.addEventListener('click', (e) => {
            if (e.target.closest('.resolve-submit') || e.target.closest('.decision-option') || e.target.closest('.penalty-option') || e.target.closest('textarea') || e.target.closest('#penaltyGroup-' + el.dataset.id) && e.target.tagName === 'TEXTAREA') return;
            toggleReportDetail(el.dataset.id, el);
          });
        });
        bindReportActions();
      }

      renderPagination('reportsPagination', total, reportsPage, REPORTS_PAGE_SIZE, loadReports);
    } catch(e) {
      listEl.innerHTML = '<div class="empty-state"><i class="fas fa-exclamation-triangle"></i><p>加载失败: ' + escapeHtml(e.message) + '</p></div>';
    }
  }

  function penaltyLabel(p) {
    const map = {
      'delete_content': '删除内容',
      'collapse_content': '折叠内容',
      'deduct_points': '扣除信誉',
      'ban_user': '封禁用户',
    };
    return map[p] || (p || '-');
  }

  function renderReportItem(r) {
    const statusMap = {
      0: { cls: 'badge-pending', text: '待处理' },
      1: { cls: 'badge-pending', text: '陪审中' },
      2: { cls: 'badge-medium', text: '待裁决' },
      3: { cls: 'badge-resolved', text: '已处理' },
      4: { cls: 'badge-rejected', text: '已驳回' },
    };
    const sevMap = {
      0: { cls: 'badge-low', text: '一般' },
      1: { cls: 'badge-critical', text: '严重' },
    };
    const sInfo = statusMap[r.status] || { cls: 'badge-pending', text: r.status != null ? r.status : '未知' };
    const sevInfo = sevMap[r.severity] || { cls: 'badge-medium', text: r.severity != null ? r.severity : '未知' };
    const isPending = r.status === 0 || r.status === 1 || r.status === 2;

    return `
      <div class="report-item" data-id="${r.id}">
        <div class="report-header">
          <div class="report-id"><i class="fas fa-flag"></i> #${r.id} <span style="font-size:0.8rem;color:var(--text-dim);font-weight:400;">举报人: UID ${r.reporter_uid}</span></div>
          <div style="display:flex;gap:6px;">
            <span class="badge ${sevInfo.cls}">${sevInfo.text}</span>
            <span class="badge ${sInfo.cls}">${sInfo.text}</span>
          </div>
        </div>
        <div class="report-body">
          <div style="margin-bottom:6px;"><strong>原因:</strong> ${escapeHtml(r.reason || '无')}</div>
          <div class="meta-row">
            <span class="meta-item"><i class="fas fa-tag"></i> 类型: ${escapeHtml(r.target_type || '-')}</span>
            <span class="meta-item"><i class="fas fa-hashtag"></i> 目标: ${r.target_id || '-'}</span>
            <span class="meta-item"><i class="fas fa-check-circle"></i> 赞成: ${r.jury_yes || 0}</span>
            <span class="meta-item"><i class="fas fa-times-circle"></i> 反对: ${r.jury_no || 0}</span>
            <span class="meta-item"><i class="fas fa-clock"></i> ${formatTime(r.created_at)}</span>
          </div>
        </div>
        <div class="report-detail" id="report-detail-${r.id}">
          <div class="resolve-form">
            <div class="detail-section">
              <h4><i class="fas fa-info-circle"></i> 详细信息</h4>
              <div class="detail-grid" id="report-detail-info-${r.id}">
                <div class="loading"><i class="fas fa-spinner"></i> 加载详情...</div>
              </div>
            </div>
            <div class="detail-section">
              <h4><i class="fas fa-user-check"></i> 陪审团投票</h4>
              <div class="jury-votes">
                <div class="jury-bar jury-yes"><div class="count">${r.jury_yes || 0}</div><div class="label">赞成票</div></div>
                <div class="jury-bar jury-no"><div class="count">${r.jury_no || 0}</div><div class="label">反对票</div></div>
                <div class="jury-bar jury-pending"><div class="count">${Math.max(0, (r.jury_total || 0) - (r.jury_yes || 0) - (r.jury_no || 0))}</div><div class="label">未投票</div></div>
              </div>
            </div>
            ${isPending ? `
            <div class="detail-section">
              <h4><i class="fas fa-gavel"></i> 处理决定</h4>
              <div class="form-group">
                <label>管理员裁决 <span class="required">*</span></label>
                <div class="decision-row">
                  <div class="decision-option not-violation" data-decision="0">
                    <div class="label">非违规</div><div class="desc">举报不成立</div>
                  </div>
                  <div class="decision-option violation" data-decision="1">
                    <div class="label">违规</div><div class="desc">举报成立，将执行处罚</div>
                  </div>
                </div>
              </div>
              <div class="form-group" id="penaltyGroup-${r.id}" style="display:none;">
                <label>处罚方式 <span class="required">*</span></label>
                <div class="penalty-options">
                  <div class="penalty-option" data-penalty="delete_content"><div class="p-icon"><i class="fas fa-trash"></i></div><div class="p-label">删除内容</div></div>
                  <div class="penalty-option" data-penalty="collapse_content"><div class="p-icon"><i class="fas fa-eye-slash"></i></div><div class="p-label">折叠内容</div></div>
                  <div class="penalty-option" data-penalty="deduct_points"><div class="p-icon"><i class="fas fa-minus-circle"></i></div><div class="p-label">扣除信誉</div></div>
                  <div class="penalty-option" data-penalty="ban_user"><div class="p-icon"><i class="fas fa-user-lock"></i></div><div class="p-label">封禁用户</div></div>
                </div>
              </div>
              <div class="form-group">
                <label>处理备注</label>
                <textarea id="report-note-${r.id}" placeholder="可选，记录处理原因..."></textarea>
              </div>
              <div class="action-row">
                <button class="btn btn-danger resolve-submit" data-id="${r.id}"><i class="fas fa-check"></i> 提交处理</button>
              </div>
            </div>` : `
            <div class="detail-section">
              <h4><i class="fas fa-info"></i> 工单已处理</h4>
              <div class="detail-grid">
                <div class="detail-field"><div class="label">处理结果</div><div class="value">${r.admin_decision === 0 ? '非违规' : (r.admin_decision === 1 ? '违规' : '-')}</div></div>
                <div class="detail-field"><div class="label">处罚方式</div><div class="value">${escapeHtml(penaltyLabel(r.admin_penalty))}</div></div>
                <div class="detail-field"><div class="label">处理备注</div><div class="value">${escapeHtml(r.admin_note || '-')}</div></div>
                <div class="detail-field"><div class="label">处理时间</div><div class="value">${formatTime(r.resolved_at)}</div></div>
              </div>
            </div>`}
          </div>
        </div>
      </div>
    `;
  }

  let currentDecision = {};
  let currentPenalty = {};

  async function toggleReportDetail(id, el) {
    const detail = document.getElementById('report-detail-' + id);
    const infoEl = document.getElementById('report-detail-info-' + id);
    const isOpen = detail.classList.contains('open');

    if (!isOpen) {
      if (infoEl && infoEl.innerHTML.includes('loading')) {
        try {
          const data = await apiCall(API.ADMIN_COMMUNITY.REPORT(id));
          const d = data.data || data;
          const statusTextMap = {0: '待处理', 1: '陪审中', 2: '待裁决', 3: '已处理', 4: '已驳回'};
          const sevTextMap = {0: '一般', 1: '严重'};
          let html = `
            <div class="detail-field"><div class="label">举报人</div><div class="value">${escapeHtml(d.reporter_name || 'UID ' + d.reporter_uid)}</div></div>
            <div class="detail-field"><div class="label">目标类型</div><div class="value">${escapeHtml(d.target_type === 'post' ? '帖子' : (d.target_type === 'comment' ? '评论' : d.target_type || '-'))}</div></div>
            <div class="detail-field"><div class="label">目标 ID</div><div class="value">${d.target_id || '-'}</div></div>
            <div class="detail-field"><div class="label">严重程度</div><div class="value">${escapeHtml(sevTextMap[d.severity] != null ? sevTextMap[d.severity] : d.severity)}</div></div>
            <div class="detail-field"><div class="label">举报原因</div><div class="value">${escapeHtml(d.reason || '-')}</div></div>
            <div class="detail-field"><div class="label">状态</div><div class="value">${escapeHtml(statusTextMap[d.status] != null ? statusTextMap[d.status] : d.status)}</div></div>
            <div class="detail-field"><div class="label">创建时间</div><div class="value">${formatTime(d.created_at)}</div></div>
            <div class="detail-field"><div class="label">处理时间</div><div class="value">${formatTime(d.resolved_at)}</div></div>
          `;
          if (d.jury_votes) {
            html += `<div class="detail-field" style="grid-column:1/-1;"><div class="label">陪审团详情</div><div class="value">${escapeHtml(JSON.stringify(d.jury_votes))}</div></div>`;
          }
          if (d.target_info) {
            html += `<div class="detail-field" style="grid-column:1/-1;"><div class="label">目标信息</div><div class="value">${escapeHtml(JSON.stringify(d.target_info, null, 2))}</div></div>`;
          }
          infoEl.innerHTML = html;
        } catch(e) {
          infoEl.innerHTML = '<div class="detail-field"><div class="label" style="color:var(--red);">加载失败: ' + escapeHtml(e.message) + '</div></div>';
        }
      }
    }
    detail.classList.toggle('open');
  }

  function bindReportActions() {
    document.querySelectorAll('.report-item').forEach(el => {
      const id = el.dataset.id;
      el.querySelectorAll('.decision-option').forEach(opt => {
        opt.addEventListener('click', (e) => {
          e.stopPropagation();
          const decision = opt.dataset.decision;
          currentDecision[id] = decision;
          el.querySelectorAll('.decision-option').forEach(o => o.classList.toggle('selected', o === opt));
          const penaltyGroup = document.getElementById('penaltyGroup-' + id);
          if (penaltyGroup) {
            penaltyGroup.style.display = decision === '1' ? '' : 'none';
          }
        });
      });
      el.querySelectorAll('.penalty-option').forEach(opt => {
        opt.addEventListener('click', (e) => {
          e.stopPropagation();
          currentPenalty[id] = opt.dataset.penalty;
          el.querySelectorAll('.penalty-option').forEach(o => o.classList.toggle('selected', o === opt));
        });
      });
      const submitBtn = el.querySelector('.resolve-submit');
      if (submitBtn) {
        submitBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const decision = currentDecision[id];
          if (decision === undefined) { showToast('请选择裁决结果', 'error'); return; }
          const penalty = currentPenalty[id];
          if (decision === '1' && !penalty) { showToast('请选择处罚方式', 'error'); return; }
          const note = document.getElementById('report-note-' + id).value;
          submitBtn.disabled = true;
          submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 处理中...';
          try {
            await apiCall(API.ADMIN_COMMUNITY.RESOLVE_REPORT(id), {
              method: 'POST',
              body: JSON.stringify({ decision: parseInt(decision), penalty: penalty || '', note: note })
            });
            showToast('工单处理成功', 'success');
            loadReports(reportsPage);
            loadHeroStats();
          } catch(e) {
            showToast('处理失败: ' + e.message, 'error');
          } finally {
            submitBtn.disabled = false;
            submitBtn.innerHTML = '<i class="fas fa-check"></i> 提交处理';
          }
        });
      }
    });
  }

  // ===== TAB 2: Users =====
  let usersPage = 1;
  const USERS_PAGE_SIZE = 10;
  let lastUsers = [];

  async function loadUsers(page) {
    if (page) usersPage = page;
    const keyword = (document.getElementById('userSearchInput').value || '').trim();
    const listEl = document.getElementById('userList');
    listEl.innerHTML = '<div class="loading"><i class="fas fa-spinner"></i> 加载用户列表...</div>';
    try {
      const url = new URL(API.ADMIN.USER_LIST, window.location.origin);
      url.searchParams.set('keyword', keyword);
      url.searchParams.set('page', usersPage);
      url.searchParams.set('page_size', USERS_PAGE_SIZE);
      const data = await apiCall(url.toString());
      const users = (data.data && data.data.users) || (Array.isArray(data.data) ? data.data : []);
      const total = (data.data && data.data.total) || users.length || 0;
      lastUsers = users;
      if (users.length === 0) {
        listEl.innerHTML = '<div class="empty-state"><i class="fas fa-users"></i><p>暂无用户' + (keyword ? '匹配"' + escapeHtml(keyword) + '"' : '') + '</p></div>';
      } else {
        listEl.innerHTML = users.map(renderUserItem).join('');
      }
      renderPagination('usersPagination', total, usersPage, USERS_PAGE_SIZE, loadUsers);
    } catch(e) {
      listEl.innerHTML = '<div class="empty-state"><i class="fas fa-exclamation-triangle"></i><p>加载失败: ' + escapeHtml(e.message) + '</p></div>';
    }
  }

  function renderUserItem(u) {
    const statusBadge = u.banned ? '<span class="badge badge-banned">已封禁</span>' :
      (u.is_jury ? '<span class="badge badge-jury">评审员</span>' : '<span class="badge badge-active">正常</span>');
    return `
      <div class="user-item" data-uid="${u.uid}">
        <div class="user-card">
          <div class="user-info">
            <div class="user-avatar"><i class="fas fa-user"></i></div>
            <div class="user-details">
              <div class="u-name">${escapeHtml(u.username || u.email || '用户')} #${u.uid} ${statusBadge}</div>
              <div class="u-meta">
                <span><i class="fas fa-envelope"></i> ${escapeHtml(u.email || '-')}</span>
                <span><i class="fas fa-star"></i> 信誉: ${u.reputation != null ? u.reputation : '-'}</span>
                <span><i class="fas fa-calendar"></i> ${formatTime(u.created_at)}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  let modalCallback = null;
  function openModal(title, bodyHtml, onConfirm) {
    document.getElementById('modalTitle').innerHTML = '<i class="fas fa-cog"></i> ' + title;
    document.getElementById('modalBody').innerHTML = bodyHtml;
    modalCallback = onConfirm;
    document.getElementById('actionModal').classList.add('open');
  }
  function closeModal() {
    document.getElementById('actionModal').classList.remove('open');
    modalCallback = null;
  }
  document.getElementById('modalCancel').addEventListener('click', closeModal);
  document.getElementById('modalConfirm').addEventListener('click', () => {
    if (modalCallback) modalCallback();
    closeModal();
  });

  function openUserActions(uid) {
    const user = lastUsers.find(u => String(u.uid) === String(uid));
    if (!user) return;
    openModal('用户操作: ' + (user.username || user.email), `
      <div class="form-group">
        <label>调整信誉值 (当前: ${user.reputation != null ? user.reputation : '-'})</label>
        <div style="display:flex;gap:8px;">
          <input type="number" id="reputationDelta" placeholder="输入调整值" style="flex:1;">
          <button class="btn" id="applyReputation"><i class="fas fa-check"></i> 应用</button>
        </div>
      </div>
      <div class="form-group">
        <label>评审员状态</label>
        <button class="btn btn-magenta" id="toggleJury" style="width:100%;">
          <i class="fas fa-user-check"></i> ${user.is_jury ? '取消评审员资格' : '设为评审员'}
        </button>
      </div>
      <div class="form-group">
        <label>${user.banned ? '解封用户' : '封禁用户'}</label>
        <button class="btn ${user.banned ? 'btn-secondary' : 'btn-danger'}" id="toggleBan" style="width:100%;">
          <i class="fas fa-${user.banned ? 'unlock' : 'ban'}"></i> ${user.banned ? '解封此用户' : '封禁此用户'}
        </button>
      </div>
    `, null);
    setTimeout(() => {
      const repBtn = document.getElementById('applyReputation');
      if (repBtn) repBtn.addEventListener('click', async () => {
        const delta = parseInt(document.getElementById('reputationDelta').value);
        if (isNaN(delta)) { showToast('请输入有效数值', 'error'); return; }
        try {
          await apiCall(API.ADMIN_COMMUNITY.ADJUST_REPUTATION(uid), {
            method: 'PUT', body: JSON.stringify({ delta: delta })
          });
          showToast('信誉调整成功', 'success');
          closeModal();
          loadUsers(usersPage);
        } catch(e) { showToast(e.message, 'error'); }
      });
      const juryBtn = document.getElementById('toggleJury');
      if (juryBtn) juryBtn.addEventListener('click', async () => {
        try {
          await apiCall(API.ADMIN_COMMUNITY.TOGGLE_JURY(uid), { method: 'PUT' });
          showToast('评审员状态已更新', 'success');
          closeModal();
          loadUsers(usersPage);
        } catch(e) { showToast(e.message, 'error'); }
      });
      const banBtn = document.getElementById('toggleBan');
      if (banBtn) banBtn.addEventListener('click', async () => {
        try {
          await apiCall(API.ADMIN_COMMUNITY.BAN_USER(uid), {
            method: 'POST', body: JSON.stringify({ action: user.banned ? 'unban' : 'ban' })
          });
          showToast(user.banned ? '用户已解封' : '用户已封禁', 'success');
          closeModal();
          loadUsers(usersPage);
        } catch(e) { showToast(e.message, 'error'); }
      });
    }, 50);
  }

  // ===== TAB 3: Configs =====
  async function loadConfigs() {
    const listEl = document.getElementById('configList');
    listEl.innerHTML = '<div class="loading"><i class="fas fa-spinner"></i> 加载配置...</div>';
    try {
      const data = await apiCall(API.ADMIN_COMMUNITY.CONFIGS);
      const configs = (data.data && data.data.configs) || (Array.isArray(data.data) ? data.data : []);
      if (configs.length === 0) {
        listEl.innerHTML = '<div class="empty-state"><i class="fas fa-cogs"></i><p>暂无配置项</p></div>';
      } else {
        listEl.innerHTML = configs.map(c => `
          <div class="config-item" data-key="${escapeHtml(c.key)}">
            <div class="config-key">${escapeHtml(c.key)}</div>
            <div class="config-desc">${escapeHtml(c.description || '')}</div>
            <div class="config-edit">
              <input type="text" class="config-value" value="${escapeHtml(c.value)}" data-key="${escapeHtml(c.key)}">
              <button class="btn btn-sm save-config" data-key="${escapeHtml(c.key)}"><i class="fas fa-save"></i> 保存</button>
            </div>
          </div>
        `).join('');
        listEl.querySelectorAll('.save-config').forEach(btn => {
          btn.addEventListener('click', async () => {
            const key = btn.dataset.key;
            const input = listEl.querySelector(`.config-value[data-key="${key}"]`);
            const newValue = input.value;
            btn.disabled = true;
            btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i>';
            try {
              await apiCall(API.ADMIN_COMMUNITY.CONFIG(key), {
                method: 'PUT',
                body: JSON.stringify({ value: newValue })
              });
              showToast('配置更新成功', 'success');
            } catch(e) {
              showToast('更新失败: ' + e.message, 'error');
            } finally {
              btn.disabled = false;
              btn.innerHTML = '<i class="fas fa-save"></i> 保存';
            }
          });
        });
      }
    } catch(e) {
      listEl.innerHTML = '<div class="empty-state"><i class="fas fa-exclamation-triangle"></i><p>加载失败: ' + escapeHtml(e.message) + '</p></div>';
    }
  }

  // ===== TAB 4: Audit Logs =====
  let logsPage = 1;
  const LOGS_PAGE_SIZE = 20;

  async function loadLogs(page) {
    if (page) logsPage = page;
    const operatorUid = (document.getElementById('logOperator').value || '').trim();
    const action = document.getElementById('logAction').value;
    const targetType = document.getElementById('logTargetType').value;
    const startDate = document.getElementById('logStartDate').value;
    const endDate = document.getElementById('logEndDate').value;

    const listEl = document.getElementById('logList');
    listEl.innerHTML = '<div class="loading"><i class="fas fa-spinner"></i> 加载审计日志...</div>';

    try {
      const url = new URL(API.ADMIN_COMMUNITY.AUDIT_LOGS, window.location.origin);
      url.searchParams.set('page', logsPage);
      url.searchParams.set('page_size', LOGS_PAGE_SIZE);
      if (operatorUid) url.searchParams.set('operator_uid', operatorUid);
      if (action) url.searchParams.set('action', action);
      if (targetType) url.searchParams.set('target_type', targetType);
      if (startDate) url.searchParams.set('start_date', startDate);
      if (endDate) url.searchParams.set('end_date', endDate);

      const data = await apiCall(url.toString());
      const logs = (data.data && data.data.logs) || (Array.isArray(data.data) ? data.data : []);
      const total = (data.data && data.data.total) || logs.length || 0;

      if (logs.length === 0) {
        listEl.innerHTML = '<div class="empty-state"><i class="fas fa-clipboard-list"></i><p>暂无审计日志</p></div>';
      } else {
        listEl.innerHTML = logs.map(renderLogItem).join('');
        listEl.querySelectorAll('.log-item').forEach(el => {
          el.addEventListener('click', () => {
            const detail = el.querySelector('.log-detail');
            if (detail) detail.classList.toggle('open');
          });
        });
      }
      renderPagination('logsPagination', total, logsPage, LOGS_PAGE_SIZE, loadLogs);
    } catch(e) {
      listEl.innerHTML = '<div class="empty-state"><i class="fas fa-exclamation-triangle"></i><p>加载失败: ' + escapeHtml(e.message) + '</p></div>';
    }
  }

  function renderLogItem(l) {
    const actionMap = {
      resolve_report: { cls: 'badge-resolved', text: '处理举报' },
      ban_user: { cls: 'badge-banned', text: '封禁用户' },
      unban_user: { cls: 'badge-active', text: '解封用户' },
      adjust_reputation: { cls: 'badge-jury', text: '调整信誉' },
      toggle_jury: { cls: 'badge-jury', text: '切换评审' },
      update_config: { cls: 'badge-pending', text: '更新配置' },
      delete_content: { cls: 'badge-rejected', text: '删除内容' }
    };
    const aInfo = actionMap[l.action] || { cls: 'badge-pending', text: l.action || '未知' };

    const details = JSON.stringify({
      operator_uid: l.operator_uid,
      target_type: l.target_type,
      target_id: l.target_id,
      old_value: l.old_value,
      new_value: l.new_value,
      note: l.note
    }, null, 2);

    return `
      <div class="log-item">
        <div class="log-header">
          <div class="log-id"><i class="fas fa-clipboard-list"></i> #${l.id || '-'} <span style="font-size:0.8rem;color:var(--text-dim);font-weight:400;">操作人: UID ${l.operator_uid || '-'}</span></div>
          <div style="display:flex;gap:6px;">
            <span class="badge ${aInfo.cls}">${aInfo.text}</span>
            <span style="font-size:0.75rem;color:var(--text-dim);">${formatTime(l.created_at)}</span>
          </div>
        </div>
        <div class="log-body">
          <div class="meta-row">
            <span class="meta-item"><i class="fas fa-tag"></i> 目标类型: ${escapeHtml(l.target_type || '-')}</span>
            <span class="meta-item"><i class="fas fa-hashtag"></i> 目标 ID: ${l.target_id || '-'}</span>
            <span class="meta-item"><i class="fas fa-align-left"></i> ${escapeHtml(l.note || l.reason || '')}</span>
          </div>
        </div>
        <div class="log-detail">
          <pre>${escapeHtml(details)}</pre>
        </div>
      </div>
    `;
  }

  // ===== Event bindings =====
  document.getElementById('refreshReports').addEventListener('click', () => loadReports(reportsPage));
  document.getElementById('filterStatus').addEventListener('change', () => loadReports(1));
  document.getElementById('filterSeverity').addEventListener('change', () => loadReports(1));
  document.getElementById('filterKeyword').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') loadReports(1);
  });

  document.getElementById('searchUsersBtn').addEventListener('click', () => loadUsers(1));
  document.getElementById('userSearchInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') loadUsers(1);
  });

  document.getElementById('refreshConfigs').addEventListener('click', loadConfigs);

  document.getElementById('refreshJuryApplications').addEventListener('click', () => { juryPage = 1; loadJuryApplications(); });
  document.getElementById('juryStatusFilter').addEventListener('change', () => { juryPage = 1; loadJuryApplications(); });

  document.getElementById('searchLogs').addEventListener('click', () => loadLogs(1));

  // ===== Init =====
  window.reviewJuryApplication = reviewJuryApplication;
  initAuth();
})();
