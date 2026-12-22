(function () {
  'use strict';

  var currentPage = 1;
  var pageSize = 20;

  function getToken() {
    return localStorage.getItem(AUTH_KEY);
  }

  function isAdmin() {
    try {
      var user = JSON.parse(localStorage.getItem('auth_user') || 'null');
      return user && user.role === 1;
    } catch (e) { return false; }
  }

  function formatSize(bytes) {
    if (!bytes) return '0 B';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  function formatTime(iso) {
    if (!iso) return '-';
    var d = new Date(iso + 'Z');
    return d.toLocaleString('zh-CN', { hour12: false });
  }

  function escapeHtml(s) {
    if (!s) return '';
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // 加载统计
  function loadStats() {
    fetch(API.BASE + API.DOWNLOAD.ADMIN_STATS, {
      headers: { 'Authorization': 'Bearer ' + getToken() }
    })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        if (res.code === 200 && res.data) {
          document.getElementById('statTotal').textContent = res.data.total_downloads || 0;
          document.getElementById('statImage').textContent = res.data.image_downloads || 0;
          document.getElementById('statPdf').textContent = res.data.pdf_downloads || 0;
          document.getElementById('statSize').textContent = formatSize(res.data.total_size_bytes || 0);
          document.getElementById('statUsers').textContent = res.data.unique_users || 0;
        }
      })
      .catch(function (e) { console.error('stats error:', e); });
  }

  // 加载日志列表
  function loadLogs() {
    var params = new URLSearchParams();
    params.set('page', currentPage);
    params.set('page_size', pageSize);

    var type = document.getElementById('filterType').value;
    var uid = document.getElementById('filterUid').value;
    var page = document.getElementById('filterPage').value;

    if (type) params.set('dl_type', type);
    if (uid) params.set('uid', uid);
    if (page) params.set('page_source', page);

    document.getElementById('logTableBody').innerHTML = '<tr class="empty-row"><td colspan="11">加载中...</td></tr>';

    fetch(API.BASE + API.DOWNLOAD.ADMIN_LOGS + '?' + params.toString(), {
      headers: { 'Authorization': 'Bearer ' + getToken() }
    })
      .then(function (r) { return r.json(); })
      .then(function (res) {
        if (res.code === 200 && res.data) {
          renderTable(res.data);
          renderPagination(res.data.total, res.data.page, res.data.page_size);
        } else {
          document.getElementById('logTableBody').innerHTML =
            '<tr class="empty-row"><td colspan="11">' + escapeHtml(res.msg || '加载失败') + '</td></tr>';
        }
      })
      .catch(function (e) {
        document.getElementById('logTableBody').innerHTML =
          '<tr class="empty-row"><td colspan="11">加载失败: ' + escapeHtml(e.message) + '</td></tr>';
      });
  }

  function renderTable(data) {
    var tbody = document.getElementById('logTableBody');
    if (!data.logs || !data.logs.length) {
      tbody.innerHTML = '<tr class="empty-row"><td colspan="11">暂无下载记录</td></tr>';
      return;
    }

    tbody.innerHTML = data.logs.map(function (log) {
      var typeBadge = log.dl_type === 'image'
        ? '<span class="badge badge-image">图片</span>'
        : '<span class="badge badge-pdf">PDF</span>';
      return '<tr>' +
        '<td>' + log.id + '</td>' +
        '<td>' + escapeHtml(log.username) + '</td>' +
        '<td><span class="uid-tag">' + log.uid + '</span></td>' +
        '<td style="font-size:0.78rem;color:var(--text-dim);">' + escapeHtml(log.email) + '</td>' +
        '<td>' + typeBadge + '</td>' +
        '<td>' + escapeHtml(log.filename) + '</td>' +
        '<td>' + escapeHtml(log.page_source) + '</td>' +
        '<td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="' + escapeHtml(log.description) + '">' + escapeHtml(log.description || '-') + '</td>' +
        '<td>' + formatSize(log.file_size) + '</td>' +
        '<td style="font-size:0.78rem;color:var(--text-dim);">' + escapeHtml(log.client_ip || '-') + '</td>' +
        '<td style="white-space:nowrap;font-size:0.78rem;">' + formatTime(log.created_at) + '</td>' +
        '</tr>';
    }).join('');
  }

  function renderPagination(total, page, psize) {
    var totalPages = Math.ceil(total / psize);
    var container = document.getElementById('pagination');
    if (totalPages <= 1) { container.innerHTML = '<span class="page-info">共 ' + total + ' 条</span>'; return; }

    var html = '';
    html += '<button class="page-btn" ' + (page <= 1 ? 'disabled' : '') + ' onclick="window.__dlPage(' + (page - 1) + ')">上一页</button>';

    var start = Math.max(1, page - 3);
    var end = Math.min(totalPages, page + 3);
    for (var i = start; i <= end; i++) {
      html += '<button class="page-btn ' + (i === page ? 'active' : '') + '" onclick="window.__dlPage(' + i + ')">' + i + '</button>';
    }

    html += '<button class="page-btn" ' + (page >= totalPages ? 'disabled' : '') + ' onclick="window.__dlPage(' + (page + 1) + ')">下一页</button>';
    html += '<span class="page-info">第 ' + page + ' / ' + totalPages + ' 页 · 共 ' + total + ' 条</span>';
    container.innerHTML = html;
  }

  window.__dlPage = function (p) {
    currentPage = p;
    loadLogs();
  };

  // 事件绑定
  document.getElementById('searchBtn').addEventListener('click', function () {
    currentPage = 1;
    loadLogs();
  });
  document.getElementById('resetBtn').addEventListener('click', function () {
    document.getElementById('filterType').value = '';
    document.getElementById('filterUid').value = '';
    document.getElementById('filterPage').value = '';
    currentPage = 1;
    loadLogs();
  });

  // 权限检查
  if (!getToken()) {
    alert('请先登录');
    window.location.href = 'login.html?redirect=/admin_downloads.html';
  } else if (!isAdmin()) {
    alert('仅管理员可访问此页面');
    window.location.href = 'hub.html';
  } else {
    loadStats();
    loadLogs();
  }
})();
