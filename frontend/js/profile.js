/* profile.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
(function() {
  'use strict';

  let currentUser = null;
  let adminPage = 1;
  let adminTotalPages = 1;
  let adminKeyword = '';

  // ============================================================
  // Auth helpers (apiRequest / AUTH_KEY 等见 js/utils.js)
  // ============================================================

  // ============================================================
  // Toast & Modal
  // ============================================================
  let toastTimer;
  function showToast(msg, type = 'info') {
    const toast = document.getElementById('toast');
    toast.textContent = msg;
    toast.className = `toast ${type} show`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('show'), 4000);
  }

  function showModal({ icon = 'success', title = '提示', message = '', actions = [] }) {
    const modal = document.getElementById('modal');
    document.getElementById('modalIcon').className = `modal-icon ${icon}`;
    document.getElementById('modalIcon').innerHTML = `<i class="fas fa-${icon === 'success' ? 'check-circle' : icon === 'warning' ? 'exclamation-triangle' : 'info-circle'}"></i>`;
    document.getElementById('modalTitle').textContent = title;
    document.getElementById('modalMessage').textContent = message;
    const actionsEl = document.getElementById('modalActions');
    actionsEl.innerHTML = '';
    if (actions.length === 0) {
      actions.push({ label: '确定', primary: true });
    }
    actions.forEach(act => {
      const btn = document.createElement('button');
      btn.className = 'btn ' + (act.style === 'secondary' ? '' : 'btn-primary');
      btn.textContent = act.label;
      btn.onclick = () => {
        modal.classList.remove('show');
        if (act.onClick) act.onClick();
      };
      actionsEl.appendChild(btn);
    });
    modal.classList.add('show');
  }

  // ============================================================
  // Helpers
  // ============================================================
  function creditLabel(level) {
    return ['未分类', '高诚信', '低诚信'][level] || '未分类';
  }
  function creditBadgeClass(level) {
    return ['badge-credit-none', 'badge-credit-high', 'badge-credit-low'][level] || 'badge-credit-none';
  }
  function roleLabel(role) {
    return role === 1 ? '管理员' : '普通用户';
  }
  function statusLabel(status) {
    return status === 1 ? '正常' : '封禁';
  }
  function formatDate(dateStr) {
    if (!dateStr) return '-';
    try {
      const d = new Date(dateStr);
      return d.toLocaleString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
    } catch { return dateStr; }
  }

  // ============================================================
  // Load user info from API
  // ============================================================
  async function loadUserInfo() {
    const auth = getAuth();
    if (!auth) {
      window.location.href = 'login.html';
      return;
    }

    try {
      const data = await apiRequest(API.AUTH.ME);
      currentUser = data;
      renderProfile(data);
      loadFavorites();
      loadFeedback();
    } catch (err) {
      if (err.code === 401) {
        localStorage.removeItem(AUTH_KEY);
        localStorage.removeItem(REFRESH_KEY);
        localStorage.removeItem(USER_KEY);
        showToast('登录已过期，请重新登录', 'error');
        setTimeout(() => window.location.href = 'login.html', 1500);
      } else {
        showToast(err.message, 'error');
      }
    }
  }

  function renderProfile(user) {
    // Profile header
    const header = document.getElementById('profileHeader');
    const roleBadge = user.role === 1
      ? `<span class="badge badge-role-admin"><i class="fas fa-crown"></i> 管理员</span>`
      : `<span class="badge badge-role-user"><i class="fas fa-user"></i> 普通用户</span>`;
    const creditBadge = `<span class="badge ${creditBadgeClass(user.credit_level)}"><i class="fas fa-star"></i> ${creditLabel(user.credit_level)}</span>`;
    const statusBadge = user.status === 1
      ? `<span class="badge badge-credit-high"><i class="fas fa-check-circle"></i> 正常</span>`
      : `<span class="badge badge-credit-low"><i class="fas fa-ban"></i> 封禁</span>`;

    header.innerHTML = `
      <div class="avatar"><i class="fas fa-user-astronaut"></i></div>
      <div class="profile-info">
        <h1>${escapeHtml(user.username)}#${user.uid} ${roleBadge}</h1>
        <div class="email"><i class="fas fa-envelope"></i> ${escapeHtml(user.email)}</div>
        <div class="badges">${creditBadge} ${statusBadge}</div>
      </div>
    `;

    // Info grid
    document.getElementById('infoGrid').innerHTML = `
      <div class="info-item"><div class="label">UID</div><div class="value">${escapeHtml(user.uid)}</div></div>
      <div class="info-item"><div class="label">邮箱</div><div class="value">${escapeHtml(user.email)}</div></div>
      <div class="info-item"><div class="label">昵称</div><div class="value">${escapeHtml(user.username)}#${user.uid}</div></div>
      <div class="info-item"><div class="label">角色</div><div class="value">${roleLabel(user.role)}</div></div>
      <div class="info-item"><div class="label">诚信等级</div><div class="value">${creditLabel(user.credit_level)}</div></div>
      <div class="info-item"><div class="label">注册时间</div><div class="value">${formatDate(user.created_at)}</div></div>
    `;

    // Pre-fill nickname input with current username
    document.getElementById('nicknameInput').value = user.username;
    document.getElementById('errNickname').style.display = 'none';

    // Password-change hint: show next-allowed date if changed within 30 days
    const pwdHint = document.getElementById('pwdChangeHint');
    if (user.last_password_change_at) {
      const last = new Date(user.last_password_change_at);
      const next = new Date(last.getTime() + 30 * 24 * 60 * 60 * 1000);
      const now = new Date();
      if (next > now) {
        pwdHint.textContent = '密码每 30 天仅可修改一次，您已于 ' + formatDate(user.last_password_change_at) +
          ' 修改过密码，' + next.toLocaleDateString('zh-CN') + ' 后可再次修改。';
      } else {
        pwdHint.textContent = '密码每 30 天仅可修改一次；修改成功后所有登录状态失效，需用新密码重新登录。';
      }
    } else {
      pwdHint.textContent = '密码每 30 天仅可修改一次；修改成功后所有登录状态失效，需用新密码重新登录。';
    }

    // Show/hide sections
    if (user.role === 1) {
      document.getElementById('upgradeSection').classList.add('hidden');
      document.getElementById('adminPanel').classList.remove('hidden');
      loadUserList();
    } else {
      document.getElementById('upgradeSection').classList.remove('hidden');
      document.getElementById('adminPanel').classList.add('hidden');
    }
  }

  // ============================================================
  // Nickname validation & update
  // ============================================================
  function validateNicknameLocal(nickname) {
    if (!nickname) return '请输入昵称';
    if (nickname.length < 2) return '昵称至少2个字符';
    if (nickname.length > 16) return '昵称最多16个字符';
    if (!/^[\u4e00-\u9fa5a-zA-Z0-9_-]+$/.test(nickname)) return '昵称仅允许中英文、数字、下划线和横杠';
    return '';
  }

  function showNicknameError(msg) {
    const errEl = document.getElementById('errNickname');
    if (msg) { errEl.textContent = msg; errEl.style.display = 'block'; }
    else { errEl.style.display = 'none'; }
  }

  document.getElementById('nicknameInput').addEventListener('input', function() {
    this.value = this.value.trim();
    const err = validateNicknameLocal(this.value);
    showNicknameError(err);
  });

  document.getElementById('nicknameInput').addEventListener('blur', function() {
    this.value = this.value.trim();
    showNicknameError(validateNicknameLocal(this.value));
  });

  document.getElementById('saveNicknameBtn').addEventListener('click', async function() {
    const newNickname = document.getElementById('nicknameInput').value.trim();
    const err = validateNicknameLocal(newNickname);
    if (err) { showNicknameError(err); return; }

    if (newNickname === currentUser.username) {
      showNicknameError('新昵称与当前昵称相同');
      return;
    }

    const btn = this;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 保存中...';

    try {
      const data = await apiRequest(API.AUTH.UPDATE_USERNAME, {
        method: 'PUT', body: { username: newNickname }
      });
      showToast('昵称修改成功', 'success');
      showNicknameError('');
      // Update local state + localStorage
      currentUser.username = data.username;
      const stored = JSON.parse(localStorage.getItem(USER_KEY) || '{}');
      stored.username = data.username;
      localStorage.setItem(USER_KEY, JSON.stringify(stored));
      // Re-render profile
      renderProfile(currentUser);
    } catch (err) {
      showNicknameError(err.message);
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-floppy-disk"></i> 保存';
    }
  });

  // ============================================================
  // Change password (requires current password; once per 30 days)
  // ============================================================
  function validatePasswordLocal(password) {
    if (!password) return '请输入密码';
    if (password.length < 8) return '密码至少 8 个字符';
    if (password.length > 128) return '密码最多 128 个字符';
    let types = 0;
    if (/[A-Za-z]/.test(password)) types++;
    if (/[0-9]/.test(password)) types++;
    if (/[^A-Za-z0-9]/.test(password)) types++;
    if (types < 2) return '密码需包含字母、数字、特殊字符中的至少两类';
    return '';
  }

  function showPwdChangeError(msg) {
    const errEl = document.getElementById('errPasswordChange');
    if (msg) { errEl.textContent = msg; errEl.style.display = 'block'; }
    else { errEl.style.display = 'none'; }
  }

  document.getElementById('changePasswordBtn').addEventListener('click', async function() {
    const oldPwd = document.getElementById('oldPasswordInput').value;
    const newPwd = document.getElementById('newPasswordInput').value;
    const confirmPwd = document.getElementById('confirmPasswordInput').value;

    showPwdChangeError('');

    if (!oldPwd) { showPwdChangeError('请输入原密码'); return; }
    const pwdErr = validatePasswordLocal(newPwd);
    if (pwdErr) { showPwdChangeError(pwdErr); return; }
    if (!confirmPwd) { showPwdChangeError('请再次输入新密码'); return; }
    if (newPwd !== confirmPwd) { showPwdChangeError('两次输入的新密码不一致'); return; }
    if (oldPwd === newPwd) { showPwdChangeError('新密码不能与原密码相同'); return; }

    const btn = this;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 修改中...';

    try {
      await apiRequest(API.AUTH.CHANGE_PASSWORD, {
        method: 'PUT',
        body: { old_password: oldPwd, new_password: newPwd }
      });

      showModal({
        icon: 'success',
        title: '密码修改成功',
        message: '所有登录状态已失效，请使用新密码重新登录',
        actions: [{
          label: '重新登录',
          onClick: () => {
            localStorage.removeItem(AUTH_KEY);
            localStorage.removeItem(REFRESH_KEY);
            localStorage.removeItem(USER_KEY);
            window.location.href = 'login.html';
          }
        }]
      });
    } catch (err) {
      showPwdChangeError(err.message);
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-key"></i> 确认修改';
    }
  });

  // ============================================================
  // Admin upgrade
  // ============================================================
  document.getElementById('upgradeBtn').addEventListener('click', async function() {
    const secretKey = document.getElementById('secretKeyInput').value.trim();
    if (!secretKey) {
      showToast('请输入管理员密钥', 'error');
      return;
    }

    const btn = this;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 升级中...';

    try {
      await apiRequest(API.AUTH.UPGRADE_ADMIN, { method: 'POST', body: { secret_key: secretKey } });
      showModal({
        icon: 'success',
        title: '升级成功！',
        message: '您已成功升级为管理员，请重新登录以刷新权限',
        actions: [{
          label: '重新登录',
          primary: true,
          onClick: () => {
            localStorage.removeItem(AUTH_KEY);
            localStorage.removeItem(REFRESH_KEY);
            localStorage.removeItem(USER_KEY);
            window.location.href = 'login.html?email=' + encodeURIComponent(currentUser.email);
          }
        }]
      });
    } catch (err) {
      showToast(err.message, 'error');
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-arrow-up"></i> 升级';
    }
  });

  // ============================================================
  // Admin: user list
  // ============================================================
  async function loadUserList() {
    const tbody = document.getElementById('userTableBody');
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:30px;"><span class="spinner"></span> 加载中...</td></tr>`;

    try {
      const params = new URLSearchParams({ page: adminPage, page_size: 15 });
      if (adminKeyword) params.set('keyword', adminKeyword);

      const data = await apiRequest(API.ADMIN.USER_LIST + '?' + params.toString());
      adminTotalPages = Math.max(1, Math.ceil(data.total / data.page_size));

      if (data.users.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:30px;color:var(--text-dim);">暂无用户数据</td></tr>`;
      } else {
        tbody.innerHTML = data.users.map(u => `
          <tr>
            <td>${u.uid}</td>
            <td>${escapeHtml(u.email)}</td>
            <td>${escapeHtml(u.username)}#${u.uid}</td>
            <td><span class="table-badge ${u.role === 1 ? 'badge-role-admin' : 'badge-role-user'}">${roleLabel(u.role)}</span></td>
            <td>
              <select class="action-select" onchange="updateCredit(${u.uid}, this.value)">
                <option value="0" ${u.credit_level === 0 ? 'selected' : ''}>未分类</option>
                <option value="1" ${u.credit_level === 1 ? 'selected' : ''}>高诚信</option>
                <option value="2" ${u.credit_level === 2 ? 'selected' : ''}>低诚信</option>
              </select>
            </td>
            <td><span class="table-badge ${u.status === 1 ? 'badge-credit-high' : 'badge-credit-low'}">${statusLabel(u.status)}</span></td>
            <td>
              ${u.role === 1 ? '<span style="color:var(--text-dim);font-size:0.78rem;">管理员</span>' :
                u.status === 1 ?
                `<button class="btn btn-danger btn-sm" onclick="toggleBan(${u.uid}, 0)">封禁</button>` :
                `<button class="btn btn-primary btn-sm" onclick="toggleBan(${u.uid}, 1)">解封</button>`
              }
            </td>
          </tr>
        `).join('');
      }

      // Update pagination
      document.getElementById('pageInfo').textContent = `${adminPage} / ${adminTotalPages}`;
      document.getElementById('prevPageBtn').disabled = adminPage <= 1;
      document.getElementById('nextPageBtn').disabled = adminPage >= adminTotalPages;
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:30px;color:var(--red);">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  // Expose for inline onclick handlers
  window.updateCredit = async function(uid, creditLevel) {
    try {
      await apiRequest(API.ADMIN.USER_CREDIT, { method: 'PUT', body: { target_uid: uid, credit_level: parseInt(creditLevel) } });
      showToast('诚信等级已更新', 'success');
    } catch (err) {
      showToast(err.message, 'error');
      loadUserList();
    }
  };

  window.toggleBan = async function(uid, status) {
    const action = status === 0 ? '封禁' : '解封';
    showModal({
      icon: 'warning',
      title: `确认${action}`,
      message: `确定要${action}该用户吗？${status === 0 ? '封禁后该用户将无法登录。' : ''}`,
      actions: [
        { label: `确认${action}`, primary: true, onClick: async () => {
          try {
            await apiRequest(API.ADMIN.USER_STATUS, { method: 'PUT', body: { target_uid: uid, status } });
            showToast(`用户已${action}`, 'success');
            loadUserList();
          } catch (err) {
            showToast(err.message, 'error');
          }
        }},
        { label: '取消', style: 'secondary' }
      ]
    });
  };

  // Pagination
  document.getElementById('prevPageBtn').addEventListener('click', () => {
    if (adminPage > 1) { adminPage--; loadUserList(); }
  });
  document.getElementById('nextPageBtn').addEventListener('click', () => {
    if (adminPage < adminTotalPages) { adminPage++; loadUserList(); }
  });

  // Search
  document.getElementById('searchBtn').addEventListener('click', () => {
    adminKeyword = document.getElementById('searchInput').value.trim();
    adminPage = 1;
    loadUserList();
  });
  document.getElementById('searchInput').addEventListener('keypress', (e) => {
    if (e.key === 'Enter') document.getElementById('searchBtn').click();
  });
  document.getElementById('refreshBtn').addEventListener('click', () => {
    document.getElementById('searchInput').value = '';
    adminKeyword = '';
    adminPage = 1;
    loadUserList();
  });

  // ============================================================
  // Logout
  // ============================================================
  document.getElementById('logoutBtn').addEventListener('click', async function() {
    try {
      await apiRequest(API.AUTH.LOGOUT, { method: 'POST' });
    } catch (e) {}
    localStorage.removeItem(AUTH_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
    showToast('已退出登录', 'info');
    setTimeout(() => window.location.href = '/', 1000);
  });

  // ============================================================
  // 我的收藏（与小程序共用账号级收藏数据）
  // ============================================================
  async function loadFavorites() {
    const box = document.getElementById('favoritesList');
    try {
      const data = await apiRequest(API.USER_CONTENT.FAVORITES + '?item_type=news');
      const items = (data && data.items) || [];
      if (!items.length) {
        box.innerHTML = '<div class="empty-tip">暂无收藏，可在总控中心「数据资讯」卡片上点击收藏。</div>';
        return;
      }
      box.innerHTML = '<div class="fav-list">' + items.map(function (item) {
        const meta = NEWS_FAVORITE_ITEMS[item.item_id] || { title: item.item_id, href: '' };
        const tagName = meta.href ? 'a' : 'div';
        const hrefAttr = meta.href ? ' href="' + escapeHtml(meta.href) + '"' : '';
        return '<' + tagName + ' class="fav-item"' + hrefAttr + '>' +
          '<i class="fas fa-bookmark"></i>' +
          '<span class="fav-title">' + escapeHtml(meta.title) + '</span>' +
          '<span class="fav-time">' + escapeHtml(formatDate(item.created_at)) + '</span>' +
          '</' + tagName + '>';
      }).join('') + '</div>';
    } catch (err) {
      box.innerHTML = '<div class="empty-tip">收藏加载失败：' + escapeHtml(err.message) + '</div>';
    }
  }

  // ============================================================
  // 意见反馈
  // ============================================================
  const FEEDBACK_STATUS = {
    0: { text: '待处理', cls: 'pending' },
    1: { text: '已处理', cls: 'done' },
    2: { text: '已忽略', cls: 'ignored' }
  };

  async function loadFeedback() {
    const box = document.getElementById('feedbackList');
    try {
      const data = await apiRequest(API.USER_CONTENT.MY_FEEDBACK);
      const items = (data && data.items) || [];
      if (!items.length) { box.innerHTML = ''; return; }
      box.innerHTML = items.map(function (item) {
        const st = FEEDBACK_STATUS[item.status] || FEEDBACK_STATUS[0];
        return '<div class="feedback-item">' +
          '<div class="feedback-meta">' +
            '<span class="status-pill ' + st.cls + '">' + st.text + '</span>' +
            '<span>' + escapeHtml(formatDate(item.created_at)) + '</span>' +
          '</div>' +
          '<div class="feedback-content">' + escapeHtml(item.content) + '</div>' +
          '</div>';
      }).join('');
    } catch (err) {
      box.innerHTML = '<div class="empty-tip">反馈记录加载失败：' + escapeHtml(err.message) + '</div>';
    }
  }

  document.getElementById('submitFeedbackBtn').addEventListener('click', async function() {
    const input = document.getElementById('feedbackInput');
    const content = input.value.trim();
    if (content.length < 5) {
      showToast('反馈内容至少 5 个字', 'error');
      input.focus();
      return;
    }

    const btn = this;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 提交中...';
    try {
      await apiRequest(API.USER_CONTENT.FEEDBACK, { method: 'POST', body: { content } });
      input.value = '';
      showToast('反馈已提交，感谢你的建议', 'success');
      loadFeedback();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-paper-plane"></i> 提交反馈';
    }
  });

  // ============================================================
  // Init
  // ============================================================
  loadUserInfo();

})();
