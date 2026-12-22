/* community.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
(function() {
  var state = {
    page: 1,
    pageSize: 10,
    orderBy: 'latest',
    keyword: '',
    total: 0,
    posts: []
  };

  function updateAuthUI() {
    var auth = getAuth();
    var authArea = document.getElementById('authArea');
    var btnCreate = document.getElementById('btnCreate');

    if (auth) {
      var displayName = auth.user.username || auth.user.email || '用户';
      var initial = displayName.charAt(0).toUpperCase();
      var role = auth.user.role || 0;
      var roleBadge = '';
      var applyBtn = '';

      if (role >= 3) {
        roleBadge = '<span class="role-badge admin">管理员</span>';
      } else if (role >= 2) {
        roleBadge = '<span class="role-badge jury">评审员</span>';
      } else {
        applyBtn = '<button class="btn-jury-apply" id="btnJuryApply">' +
          '<i class="fas fa-gavel"></i> 申请评审员' +
        '</button>';
      }

      authArea.innerHTML =
        '<div class="user-chip">' +
          '<div class="avatar">' + initial + '</div>' +
          '<span class="uname">' + displayName + '</span>' +
          roleBadge +
        '</div>' +
        applyBtn +
        '<button class="btn-logout" id="btnLogout">退出</button>';
      btnCreate.style.pointerEvents = 'auto';

      document.getElementById('btnLogout').addEventListener('click', function() {
        logout(auth.token);
      });

      if (applyBtn) {
        document.getElementById('btnJuryApply').addEventListener('click', function() {
          openJuryApplyModal();
        });
      }
    } else {
      authArea.innerHTML =
        '<a href="login.html" class="btn-login" id="btnLogin">' +
          '<i class="fas fa-right-to-bracket"></i> 登录' +
        '</a>';
      btnCreate.style.pointerEvents = 'auto';
    }
  }

  function logout(token) {
    if (token) {
      fetch(API.AUTH.LOGOUT, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer ' + token
        }
      }).catch(function() {});
    }
    localStorage.removeItem(AUTH_KEY);
    localStorage.removeItem('auth_refresh_token');
    localStorage.removeItem(USER_KEY);
    updateAuthUI();
    showToast('已退出登录', 'success');
    loadPosts();
  }

  function showToast(msg, type) {
    var toast = document.getElementById('toast');
    toast.className = 'toast' + (type ? ' ' + type : '');
    var icon = type === 'error' ? 'fa-circle-xmark' : type === 'success' ? 'fa-circle-check' : 'fa-info-circle';
    toast.innerHTML = '<i class="fas ' + icon + '"></i>' + msg;
    toast.classList.add('show');
    setTimeout(function() { toast.classList.remove('show'); }, 2800);
  }

  function showLoginModal() {
    document.getElementById('loginModal').classList.add('show');
  }

  function hideLoginModal() {
    document.getElementById('loginModal').classList.remove('show');
  }

  function escapeHtml(str) {
    if (!str) return '';
    var div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  function formatTime(dt) {
    if (!dt) return '';
    if (typeof dt === 'string' && !/[Z+\-]\d{2}:?\d{2}$/.test(dt)) {
      dt = dt + 'Z';
    }
    var d = new Date(dt);
    if (isNaN(d.getTime())) return '';
    var now = new Date();
    var diff = now - d;
    var mins = Math.floor(diff / 60000);
    if (mins < 1) return '刚刚';
    if (mins < 60) return mins + ' 分钟前';
    var hrs = Math.floor(mins / 60);
    if (hrs < 24) return hrs + ' 小时前';
    var days = Math.floor(hrs / 24);
    if (days < 7) return days + ' 天前';
    return (d.getMonth() + 1) + '/' + d.getDate() + ' ' +
      String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }

  function truncate(text, len) {
    if (!text) return '';
    if (text.length <= len) return text;
    return text.substring(0, len) + '...';
  }

  function renderPosts() {
    var list = document.getElementById('postList');
    var posts = state.posts;

    if (!posts || posts.length === 0) {
      list.innerHTML =
        '<div class="empty-state">' +
          '<i class="fas fa-inbox"></i>' +
          '<p>暂无帖子</p>' +
          '<p>登录后点击"发帖"按钮创建第一篇帖子吧</p>' +
        '</div>';
      return;
    }

    var html = '';
    for (var i = 0; i < posts.length; i++) {
      var p = posts[i];
      var contentPreview = escapeHtml(truncate(p.content || '', 140));
      var authorName = escapeHtml(p.author_name || '匿名');
      var initial = authorName.charAt(0).toUpperCase();
      var title = escapeHtml(p.title || '无标题');
      var timeStr = formatTime(p.created_at);

      html +=
        '<a href="community_post.html?id=' + p.id + '" class="post-card">' +
          '<div class="post-header">' +
            '<div class="post-author">' +
              '<div class="post-avatar">' + initial + '</div>' +
              '<div class="post-meta">' +
                '<span class="post-author-name">' + authorName + '</span>' +
                '<span class="post-time">' + timeStr + '</span>' +
              '</div>' +
            '</div>' +
            '<div class="post-badges">';

      if (p.is_mine) {
        html += '<span class="badge badge-mine"><i class="fas fa-user-check"></i> 我的</span>';
      }

      html +=
            '</div>' +
          '</div>' +
          '<div class="post-title">' + title + '</div>' +
          '<div class="post-content">' + contentPreview + '</div>' +
          '<div class="post-footer">' +
            '<span class="stat-item likes"><i class="fas fa-heart"></i> ' + (p.like_count || 0) + '</span>' +
            '<span class="stat-item comments"><i class="fas fa-comment"></i> ' + (p.comment_count || 0) + '</span>' +
            '<span class="stat-item views"><i class="fas fa-eye"></i> ' + (p.view_count || 0) + '</span>' +
          '</div>' +
        '</a>';
    }

    list.innerHTML = html;
  }

  function renderPagination() {
    var pg = document.getElementById('pagination');
    var totalPages = Math.max(1, Math.ceil(state.total / state.pageSize));
    if (state.page > totalPages) state.page = totalPages;

    if (state.total === 0) {
      pg.innerHTML = '';
      return;
    }

    var html = '';
    html += '<button class="page-btn" id="pgPrev" ' + (state.page <= 1 ? 'disabled' : '') + '>';
    html += '<i class="fas fa-chevron-left"></i> 上一页</button>';

    var startPage = Math.max(1, state.page - 2);
    var endPage = Math.min(totalPages, startPage + 4);
    startPage = Math.max(1, endPage - 4);

    for (var i = startPage; i <= endPage; i++) {
      html += '<button class="page-btn' + (i === state.page ? ' active' : '') + '" data-page="' + i + '">' + i + '</button>';
    }

    html += '<button class="page-btn" id="pgNext" ' + (state.page >= totalPages ? 'disabled' : '') + '>';
    html += '下一页 <i class="fas fa-chevron-right"></i></button>';

    pg.innerHTML = html;

    document.getElementById('pgPrev').addEventListener('click', function() {
      if (state.page > 1) { state.page--; loadPosts(); }
    });
    document.getElementById('pgNext').addEventListener('click', function() {
      if (state.page < totalPages) { state.page++; loadPosts(); }
    });
    var pageBtns = pg.querySelectorAll('.page-btn[data-page]');
    for (var j = 0; j < pageBtns.length; j++) {
      pageBtns[j].addEventListener('click', function() {
        state.page = parseInt(this.getAttribute('data-page'), 10);
        loadPosts();
      });
    }
  }

  function loadPosts() {
    var list = document.getElementById('postList');
    list.innerHTML =
      '<div class="loading">' +
        '<i class="fas fa-spinner"></i>' +
        '<div>加载帖子中...</div>' +
      '</div>';

    var params = {
      page: state.page,
      page_size: state.pageSize,
      order_by: state.orderBy
    };
    if (state.keyword) {
      params.keyword = state.keyword;
    }

    var qs = [];
    for (var k in params) {
      if (params[k] !== undefined && params[k] !== null && params[k] !== '') {
        qs.push(encodeURIComponent(k) + '=' + encodeURIComponent(params[k]));
      }
    }

    var url = API.COMMUNITY.POSTS + '?' + qs.join('&');
    var auth = getAuth();

    var headers = { 'Content-Type': 'application/json' };
    if (auth && auth.token) {
      headers['Authorization'] = 'Bearer ' + auth.token;
    }

    fetch(url, { headers: headers })
      .then(function(res) { return res.json(); })
      .then(function(data) {
        if (data.code !== 0 && data.code !== 200) {
          throw new Error(data.msg || '加载失败');
        }
        var d = data.data || {};
        state.total = d.total || 0;
        state.posts = d.posts || [];
        document.getElementById('totalCount').textContent = state.total;
        renderPosts();
        renderPagination();
      })
      .catch(function(err) {
        console.error('Load posts error:', err);
        document.getElementById('postList').innerHTML =
          '<div class="empty-state">' +
            '<i class="fas fa-triangle-exclamation"></i>' +
            '<p>加载失败: ' + escapeHtml(err.message || '未知错误') + '</p>' +
            '<p>请刷新页面重试</p>' +
          '</div>';
        showToast('加载失败: ' + (err.message || '未知错误'), 'error');
      });
  }

  function handleCreatePost() {
    var auth = getAuth();
    if (!auth) {
      showLoginModal();
      return;
    }
    window.location.href = 'community_editor.html';
  }

  function initSort() {
    var btns = document.querySelectorAll('.sort-btn');
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener('click', function() {
        for (var j = 0; j < btns.length; j++) {
          btns[j].classList.remove('active');
        }
        this.classList.add('active');
        state.orderBy = this.getAttribute('data-order');
        state.page = 1;
        loadPosts();
      });
    }
  }

  function initSearch() {
    var input = document.getElementById('keywordInput');
    var btn = document.getElementById('searchBtn');

    function doSearch() {
      state.keyword = input.value.trim();
      state.page = 1;
      loadPosts();
    }

    btn.addEventListener('click', doSearch);
    input.addEventListener('keydown', function(e) {
      if (e.key === 'Enter') doSearch();
    });
  }

  function openJuryApplyModal() {
    var auth = getAuth();
    if (!auth) { showLoginModal(); return; }

    var reasonInput = document.getElementById('juryApplyReason');
    var qualInput = document.getElementById('juryApplyQualification');
    var counter = document.getElementById('juryReasonCount');

    reasonInput.value = '';
    qualInput.value = '';
    counter.textContent = '0 / 500';

    reasonInput.addEventListener('input', function() {
      counter.textContent = this.value.length + ' / 500';
    });

    document.getElementById('juryApplyModal').classList.add('show');

    document.getElementById('juryApplyCancelBtn').onclick = function() {
      document.getElementById('juryApplyModal').classList.remove('show');
    };
    document.getElementById('juryApplyModal').onclick = function(e) {
      if (e.target === this) this.classList.remove('show');
    };
    document.getElementById('juryApplySubmitBtn').onclick = submitJuryApplication;

    checkMyJuryStatus();
  }

  function checkMyJuryStatus() {
    var auth = getAuth();
    if (!auth) return;

    fetch(API.COMMUNITY.JURY_MY_APPLICATION, {
      headers: { 'Authorization': 'Bearer ' + auth.token }
    })
    .then(function(res) { return res.json(); })
    .then(function(data) {
      if (data.code === 200 && data.data && data.data.application) {
        var app = data.data.application;
        var statusText = { 0: '待审核', 1: '已通过', 2: '已驳回', 3: '已撤回' };
        var msg = '您的申请状态: ' + (statusText[app.status] || '未知');
        if (app.review_note) msg += '，管理员备注: ' + app.review_note;
        if (app.status === 2) {
          showToast(msg, 'error');
        } else {
          showToast(msg, 'success');
        }
        var reasonEl = document.getElementById('juryApplyReason');
        var qualEl = document.getElementById('juryApplyQualification');
        if (reasonEl) reasonEl.value = app.reason || '';
        if (qualEl) qualEl.value = app.qualification || '';
      }
    })
    .catch(function() {});
  }

  function submitJuryApplication() {
    var auth = getAuth();
    if (!auth) { showLoginModal(); return; }

    var reason = document.getElementById('juryApplyReason').value.trim();
    var qualification = document.getElementById('juryApplyQualification').value.trim();

    if (!reason || reason.length < 10) {
      showToast('申请理由至少需要 10 个字', 'error');
      return;
    }

    var btn = document.getElementById('juryApplySubmitBtn');
    btn.disabled = true;
    btn.textContent = '提交中...';

    fetch(API.COMMUNITY.JURY_APPLY, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + auth.token
      },
      body: JSON.stringify({ reason: reason, qualification: qualification })
    })
    .then(function(res) { return res.json(); })
    .then(function(data) {
      if (data.code === 200) {
        showToast('申请已提交，等待管理员审核', 'success');
        document.getElementById('juryApplyModal').classList.remove('show');
      } else {
        showToast(data.msg || '提交失败', 'error');
      }
    })
    .catch(function(err) {
      showToast('提交失败: ' + (err.message || '未知错误'), 'error');
    })
    .finally(function() {
      btn.disabled = false;
      btn.textContent = '提交申请';
    });
  }

  function init() {
    updateAuthUI();
    loadPosts();
    initSort();
    initSearch();

    document.getElementById('btnCreate').addEventListener('click', function(e) {
      e.preventDefault();
      handleCreatePost();
    });

    document.getElementById('modalCloseBtn').addEventListener('click', hideLoginModal);
    document.getElementById('loginModal').addEventListener('click', function(e) {
      if (e.target === this) hideLoginModal();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
