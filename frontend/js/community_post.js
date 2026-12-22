/* community_post.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
(function() {
  var state = {
    postId: null,
    post: null,
    comments: [],
    totalComments: 0,
    liked: false,
    bookmarked: false,
    deleting: null,
    reporting: null,
  };

  function updateAuthUI() {
    var auth = getAuth();
    var authArea = document.getElementById('authArea');
    if (auth) {
      var displayName = auth.user.username || auth.user.email || '用户';
      var initial = displayName.charAt(0).toUpperCase();
      authArea.innerHTML =
        '<div class="user-chip">' +
          '<div class="avatar">' + initial + '</div>' +
          '<span class="uname">' + displayName + '</span>' +
        '</div>' +
        '<button class="btn-logout" id="btnLogout">退出</button>';
      document.getElementById('btnLogout').addEventListener('click', function() {
        logout(auth.token);
      });
    } else {
      authArea.innerHTML =
        '<a href="login.html" class="btn-login" id="btnLogin">' +
          '<i class="fas fa-right-to-bracket"></i> 登录' +
        '</a>';
    }
  }

  function logout(token) {
    if (token) {
      fetch(API.AUTH.LOGOUT, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token }
      }).catch(function() {});
    }
    localStorage.removeItem(AUTH_KEY);
    localStorage.removeItem('auth_refresh_token');
    localStorage.removeItem(USER_KEY);
    updateAuthUI();
    showToast('已退出登录', 'success');
    loadPostDetail();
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

  function showDeleteModal(title, msg, onConfirm) {
    document.getElementById('deleteModalTitle').textContent = title || '确认删除';
    document.getElementById('deleteModalMsg').textContent = msg || '此操作不可撤销。';
    document.getElementById('deleteModal').classList.add('show');
    var confirmBtn = document.getElementById('deleteModalConfirmBtn');
    var newBtn = confirmBtn.cloneNode(true);
    confirmBtn.parentNode.replaceChild(newBtn, confirmBtn);
    newBtn.addEventListener('click', function() {
      hideDeleteModal();
      if (onConfirm) onConfirm();
    });
  }
  function hideDeleteModal() {
    document.getElementById('deleteModal').classList.remove('show');
  }

  function showReportModal(targetType, targetId) {
    state.reporting = { type: targetType, id: targetId };
    document.getElementById('reportReason').value = '';
    document.getElementById('reportCharHint').textContent = '0 / 500';
    document.getElementById('reportModal').classList.add('show');
  }
  function hideReportModal() {
    state.reporting = null;
    document.getElementById('reportModal').classList.remove('show');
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

  function getRoleBadge(role) {
    if (role === 1) return '<span class="author-role-badge role-admin"><i class="fas fa-shield-halved"></i> 管理员</span>';
    if (role === 2) return '<span class="author-role-badge role-jury"><i class="fas fa-gavel"></i> 评审员</span>';
    return '<span class="author-role-badge role-user"><i class="fas fa-user"></i> 用户</span>';
  }

  function getVisibilityBadge(v) {
    if (v === 1) return '<span class="badge badge-visibility"><i class="fas fa-globe"></i> 公开</span>';
    return '<span class="badge badge-private"><i class="fas fa-lock"></i> 私人</span>';
  }

  function getStatusBadge(s) {
    if (s === 2) return '<span class="badge badge-status"><i class="fas fa-hourglass-half"></i> 审核中</span>';
    if (s === 3) return '<span class="badge badge-status"><i class="fas fa-eye-slash"></i> 已折叠</span>';
    return '';
  }

  function getAuthHeaders() {
    var auth = getAuth();
    var headers = { 'Content-Type': 'application/json' };
    if (auth && auth.token) {
      headers['Authorization'] = 'Bearer ' + auth.token;
    }
    return headers;
  }

  function apiCall(url, options) {
    options = options || {};
    var headers = getAuthHeaders();
    if (options.headers) {
      for (var k in options.headers) headers[k] = options.headers[k];
    }
    options.headers = headers;
    return fetch(url, options).then(function(res) { return res.json(); });
  }

  function loadPostDetail() {
    var container = document.getElementById('mainContainer');
    container.innerHTML =
      '<div class="loading">' +
        '<i class="fas fa-spinner"></i>' +
        '<div>加载帖子中...</div>' +
      '</div>';

    var url = API.COMMUNITY.POST(state.postId);
    apiCall(url, { method: 'GET' })
      .then(function(data) {
        if (data.code !== 0 && data.code !== 200) {
          throw new Error(data.msg || '加载失败');
        }
        state.post = data.data;
        renderPost();
        loadComments();
      })
      .catch(function(err) {
        console.error('Load post error:', err);
        container.innerHTML =
          '<div class="empty-state">' +
            '<i class="fas fa-triangle-exclamation"></i>' +
            '<p>加载失败: ' + escapeHtml(err.message || '未知错误') + '</p>' +
            '<p><a href="community.html" style="color:var(--cyan);">返回社区</a></p>' +
          '</div>';
        showToast('加载失败: ' + (err.message || '未知错误'), 'error');
      });
  }

  function renderPost() {
    var container = document.getElementById('mainContainer');
    var post = state.post;
    if (!post) return;

    var auth = getAuth();
    var isAuthor = post.is_author;
    var canEdit = post.can_edit;
    var canDelete = post.can_edit;

    var title = escapeHtml(post.title || '无标题');
    var content = sanitizeHtml(post.content || '');
    var authorName = escapeHtml(post.author_name || ('用户#' + post.author_uid));
    var authorInitial = authorName.charAt(0).toUpperCase();
    var timeStr = formatTime(post.created_at);
    var imagesHtml = '';

    if (post.images && post.images.length > 0) {
      imagesHtml = '<div class="post-images">';
      for (var i = 0; i < post.images.length; i++) {
        var img = post.images[i];
        imagesHtml += '<img src="' + escapeHtml(img.url) + '" alt="图片' + (i + 1) + '" loading="lazy" decoding="async" onerror="this.style.display=\'none\'">';
      }
      imagesHtml += '</div>';
    }

    var actionsTopHtml = '';
    if (canEdit && isAuthor) {
      actionsTopHtml =
        '<div class="post-actions-top">' +
          '<button class="action-btn magenta" id="btnEditPost">' +
            '<i class="fas fa-pen"></i> 编辑' +
          '</button>' +
          '<button class="action-btn danger" id="btnDeletePost">' +
            '<i class="fas fa-trash-can"></i> 删除' +
          '</button>' +
        '</div>';
    } else if (canDelete) {
      actionsTopHtml =
        '<div class="post-actions-top">' +
          '<button class="action-btn danger" id="btnDeletePost">' +
            '<i class="fas fa-trash-can"></i> 删除' +
          '</button>' +
        '</div>';
    }

    var postHtml =
      '<div class="post-card">' +
        '<div class="post-header">' +
          '<div class="post-author">' +
            '<div class="post-avatar">' + authorInitial + '</div>' +
            '<div class="post-meta">' +
              '<span class="post-author-name">' +
                authorName +
                getRoleBadge(post.author_role) +
              '</span>' +
              '<span class="post-time"><i class="fas fa-clock"></i> ' + timeStr + '</span>' +
            '</div>' +
          '</div>' +
          '<div class="post-badges">' +
            getVisibilityBadge(post.visibility) +
            getStatusBadge(post.status) +
          '</div>' +
          actionsTopHtml +
        '</div>' +
        '<div class="post-title">' + title + '</div>' +
        imagesHtml +
        '<div class="post-content" id="postContent">' + content + '</div>' +
        '<div class="post-footer">' +
          '<button class="action-btn" id="btnLikePost">' +
            '<i class="fas fa-heart"></i>' +
            '<span>点赞</span>' +
            '<span class="btn-count" id="likeCount">' + (post.like_count || 0) + '</span>' +
          '</button>' +
          '<button class="action-btn" id="btnBookmarkPost">' +
            '<i class="fas fa-bookmark"></i>' +
            '<span>收藏</span>' +
            '<span class="btn-count" id="bookmarkCount">' + (post.bookmark_count || 0) + '</span>' +
          '</button>' +
          '<button class="action-btn" id="btnCommentCount">' +
            '<i class="fas fa-comment"></i>' +
            '<span>评论</span>' +
            '<span class="btn-count" id="commentCount">' + (post.comment_count || 0) + '</span>' +
          '</button>' +
          '<button class="action-btn" disabled>' +
            '<i class="fas fa-eye"></i>' +
            '<span>浏览</span>' +
            '<span class="btn-count">' + (post.view_count || 0) + '</span>' +
          '</button>' +
          '<button class="action-btn magenta" id="btnReportPost">' +
            '<i class="fas fa-flag"></i> 举报' +
          '</button>' +
        '</div>' +
      '</div>';

    var commentsSectionHtml =
      '<div class="section-title">' +
        '<i class="fas fa-comments"></i>' +
        '<h2>评论</h2>' +
        '<span class="count" id="commentsCount">加载中...</span>' +
      '</div>' +
      '<div id="commentFormContainer"></div>' +
      '<div class="comment-tree" id="commentTree">' +
        '<div class="loading"><i class="fas fa-spinner"></i><div>加载评论中...</div></div>' +
      '</div>';

    container.innerHTML = postHtml + commentsSectionHtml;

    var formContainer = document.getElementById('commentFormContainer');
    if (auth) {
      formContainer.innerHTML =
        '<div class="comment-form-card">' +
          '<textarea id="commentInput" placeholder="写下你的评论... (支持 Markdown 和 HTML)" maxlength="1000"></textarea>' +
          '<div class="comment-form-actions">' +
            '<span class="char-count" id="commentCharCount">0 / 1000</span>' +
            '<button class="btn-submit" id="btnSubmitComment">' +
              '<i class="fas fa-paper-plane"></i> 发表评论' +
            '</button>' +
          '</div>' +
        '</div>';

      var commentInput = document.getElementById('commentInput');
      var charCount = document.getElementById('commentCharCount');
      commentInput.addEventListener('input', function() {
        var len = commentInput.value.length;
        charCount.textContent = len + ' / 1000';
        if (len > 1000) charCount.classList.add('over');
        else charCount.classList.remove('over');
      });

      document.getElementById('btnSubmitComment').addEventListener('click', function() { submitComment(); });
    } else {
      formContainer.innerHTML =
        '<div class="login-hint">' +
          '<i class="fas fa-lock"></i>' +
          '请 <a href="login.html">登录</a> 后发表评论' +
        '</div>';
    }

    document.getElementById('btnLikePost').addEventListener('click', function() {
      toggleLike('post', state.postId, this);
    });
    document.getElementById('btnBookmarkPost').addEventListener('click', function() {
      toggleBookmark();
    });
    document.getElementById('btnReportPost').addEventListener('click', function() {
      if (!auth) { showLoginModal(); return; }
      showReportModal('post', state.postId);
    });
    document.getElementById('btnCommentCount').addEventListener('click', function() {
      var input = document.getElementById('commentInput');
      if (input) {
        input.scrollIntoView({ behavior: 'smooth', block: 'center' });
        input.focus();
      }
    });

    if (document.getElementById('btnEditPost')) {
      document.getElementById('btnEditPost').addEventListener('click', function() {
        window.location.href = 'community_editor.html?id=' + state.postId;
      });
    }
    if (document.getElementById('btnDeletePost')) {
      document.getElementById('btnDeletePost').addEventListener('click', function() {
        showDeleteModal('确认删除帖子', '此操作不可撤销，帖子的所有评论也会被一并删除。确定要删除吗？', function() {
          deletePost();
        });
      });
    }
  }

  function toggleLike(targetType, targetId, btnEl) {
    var auth = getAuth();
    if (!auth) { showLoginModal(); return; }

    apiCall(API.COMMUNITY.LIKE, {
      method: 'POST',
      body: JSON.stringify({ target_type: targetType, target_id: targetId })
    }).then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '操作失败');
      }
      var liked = data.data && data.data.liked;
      if (targetType === 'post' && btnEl) {
        var countEl = document.getElementById('likeCount');
        var curr = parseInt(countEl.textContent, 10) || 0;
        countEl.textContent = liked ? (curr + 1) : Math.max(0, curr - 1);
        btnEl.classList.toggle('liked', liked);
        btnEl.querySelector('i').className = liked ? 'fas fa-heart' : 'far fa-heart';
      } else if (targetType === 'comment' && btnEl) {
        var countSpan = btnEl.querySelector('.btn-count');
        var c = parseInt(countSpan.textContent, 10) || 0;
        countSpan.textContent = liked ? (c + 1) : Math.max(0, c - 1);
        btnEl.classList.toggle('liked', liked);
        btnEl.querySelector('i').className = liked ? 'fas fa-heart' : 'far fa-heart';
      }
      showToast(liked ? '已点赞' : '已取消点赞', 'success');
    }).catch(function(err) {
      showToast(err.message || '操作失败', 'error');
    });
  }

  function toggleBookmark() {
    var auth = getAuth();
    if (!auth) { showLoginModal(); return; }

    apiCall(API.COMMUNITY.BOOKMARK, {
      method: 'POST',
      body: JSON.stringify({ post_id: state.postId })
    }).then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '操作失败');
      }
      var bookmarked = data.data && data.data.bookmarked;
      var btn = document.getElementById('btnBookmarkPost');
      var countEl = document.getElementById('bookmarkCount');
      var curr = parseInt(countEl.textContent, 10) || 0;
      countEl.textContent = bookmarked ? (curr + 1) : Math.max(0, curr - 1);
      btn.classList.toggle('bookmarked', bookmarked);
      btn.querySelector('i').className = bookmarked ? 'fas fa-bookmark' : 'far fa-bookmark';
      showToast(bookmarked ? '已收藏' : '已取消收藏', 'success');
    }).catch(function(err) {
      showToast(err.message || '操作失败', 'error');
    });
  }

  function deletePost() {
    apiCall(API.COMMUNITY.POST(state.postId), {
      method: 'DELETE'
    }).then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '删除失败');
      }
      showToast('帖子已删除', 'success');
      setTimeout(function() {
        window.location.href = 'community.html';
      }, 1000);
    }).catch(function(err) {
      showToast(err.message || '删除失败', 'error');
    });
  }

  function deleteComment(commentId) {
    showDeleteModal('确认删除评论', '此操作不可撤销。确定要删除该评论吗？', function() {
      var auth = getAuth();
      if (!auth) { showLoginModal(); return; }
      apiCall(API.COMMUNITY.POST_COMMENTS(commentId), {
        method: 'DELETE'
      }).then(function(data) {
        if (data.code !== 0 && data.code !== 200) {
          throw new Error(data.msg || '删除失败');
        }
        showToast('评论已删除', 'success');
        loadComments();
      }).catch(function(err) {
        showToast(err.message || '删除失败', 'error');
      });
    });
  }

  function submitComment(parentId) {
    var auth = getAuth();
    if (!auth) { showLoginModal(); return; }

    var isReply = typeof parentId === 'number' && parentId > 0;
    var input = isReply ? document.getElementById('replyInput_' + parentId) : document.getElementById('commentInput');
    if (!input) return;

    var content = input.value.trim();
    if (!content) { showToast('评论内容不能为空', 'error'); return; }
    if (content.length > 1000) { showToast('评论内容超过1000字', 'error'); return; }

    var body = { content: content };
    if (isReply) body.parent_id = parentId;

    var url = API.COMMUNITY.CREATE_COMMENT + '?post_id=' + state.postId;
    apiCall(url, {
      method: 'POST',
      body: JSON.stringify(body)
    }).then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '评论失败');
      }
      showToast(isReply ? '回复成功' : '评论成功', 'success');
      if (isReply) {
        hideReplyForm(parentId);
      } else {
        input.value = '';
        document.getElementById('commentCharCount').textContent = '0 / 1000';
      }
      loadComments();
      if (state.post) {
        state.post.comment_count = (state.post.comment_count || 0) + 1;
        var cc = document.getElementById('commentCount');
        if (cc) cc.textContent = state.post.comment_count;
      }
    }).catch(function(err) {
      showToast(err.message || '评论失败', 'error');
    });
  }

  function loadComments() {
    var tree = document.getElementById('commentTree');
    if (!tree) return;
    tree.innerHTML =
      '<div class="loading"><i class="fas fa-spinner"></i><div>加载评论中...</div></div>';

    var url = API.COMMUNITY.POST_COMMENTS(state.postId);
    apiCall(url, { method: 'GET' })
      .then(function(data) {
        if (data.code !== 0 && data.code !== 200) {
          throw new Error(data.msg || '加载评论失败');
        }
        state.totalComments = (data.data && data.data.total) || 0;
        state.comments = (data.data && data.data.comments) || [];
        var countEl = document.getElementById('commentsCount');
        if (countEl) countEl.textContent = '共 ' + state.totalComments + ' 条';
        renderComments();
      })
      .catch(function(err) {
        console.error('Load comments error:', err);
        tree.innerHTML =
          '<div class="empty-state">' +
            '<i class="fas fa-triangle-exclamation"></i>' +
            '<p>加载评论失败: ' + escapeHtml(err.message || '未知错误') + '</p>' +
          '</div>';
      });
  }

  function renderComments() {
    var tree = document.getElementById('commentTree');
    if (!tree) return;
    var comments = state.comments;

    if (!comments || comments.length === 0) {
      tree.innerHTML =
        '<div class="empty-state">' +
          '<i class="fas fa-comments"></i>' +
          '<p>暂无评论</p>' +
          '<p>来发表第一条评论吧</p>' +
        '</div>';
      return;
    }

    var html = '';
    for (var i = 0; i < comments.length; i++) {
      html += renderCommentItem(comments[i], 0);
    }
    tree.innerHTML = html;
  }

  function renderCommentItem(c, depth) {
    if (!c) return '';
    var auth = getAuth();
    var isAuthor = c.is_author || (auth && auth.user && auth.user.uid === c.author_uid);
    var canDelete = isAuthor || (auth && auth.user && auth.user.role === 1);
    var canReply = depth < 2;

    var authorName = escapeHtml(c.author_name || '未知用户');
    var initial = authorName.charAt(0).toUpperCase();
    var timeStr = formatTime(c.created_at);
    var content = sanitizeHtml(c.content || '');
    var contentHtml = '';

    if (c.is_collapsed) {
      if (c.can_expand) {
        contentHtml =
          '<div class="collapsed-content">' +
            '<i class="fas fa-eye-slash"></i> 该评论已折叠（点击展开查看）' +
          '</div>' +
          '<button class="expand-btn" data-expand="' + c.id + '">' +
            '<i class="fas fa-chevron-down"></i> 展开评论' +
          '</button>' +
          '<div class="collapsible-content" id="collapsible_' + c.id + '" style="display:none; margin-top:12px;">' +
            '<div class="comment-content">' + content + '</div>' +
          '</div>';
      } else {
        contentHtml =
          '<div class="collapsed-content">' +
            '<i class="fas fa-eye-slash"></i> 该评论已折叠' +
          '</div>';
      }
    } else {
      contentHtml = '<div class="comment-content">' + content + '</div>';
    }

    var actionsHtml = '<div class="comment-actions">';
    actionsHtml +=
      '<button class="action-btn like-btn" data-like="' + c.id + '">' +
        '<i class="far fa-heart"></i>' +
        '<span class="btn-count">' + (c.like_count || 0) + '</span>' +
      '</button>';

    if (canReply && !c.is_collapsed) {
      actionsHtml +=
        '<button class="action-btn reply-btn" data-reply="' + c.id + '">' +
          '<i class="fas fa-reply"></i> 回复' +
        '</button>';
    }

    actionsHtml +=
      '<button class="action-btn" data-report-comment="' + c.id + '">' +
        '<i class="fas fa-flag"></i> 举报' +
      '</button>';

    if (canDelete) {
      actionsHtml +=
        '<button class="action-btn danger" data-delete-comment="' + c.id + '">' +
          '<i class="fas fa-trash-can"></i> 删除' +
        '</button>';
    }

    actionsHtml += '</div>';

    var replyFormHtml = '';
    if (canReply && !c.is_collapsed) {
      replyFormHtml =
        '<div class="reply-form" id="replyForm_' + c.id + '" style="display:none;">' +
          '<textarea id="replyInput_' + c.id + '" placeholder="写下你的回复..." maxlength="1000"></textarea>' +
          '<div class="reply-form-actions">' +
            '<button class="btn-send" data-send-reply="' + c.id + '">' +
              '<i class="fas fa-paper-plane"></i> 发送' +
            '</button>' +
            '<button class="btn-cancel" data-cancel-reply="' + c.id + '">取消</button>' +
          '</div>' +
        '</div>';
    }

    var repliesHtml = '';
    if (c.replies && c.replies.length > 0 && depth < 2) {
      repliesHtml = '<div class="replies-container">';
      for (var i = 0; i < c.replies.length; i++) {
        repliesHtml += renderCommentItem(c.replies[i], depth + 1);
      }
      repliesHtml += '</div>';
    }

    var depthClass = depth === 0 ? '' : (depth === 1 ? 'reply' : 'deep-reply');
    var visibleClass = (c.is_collapsed && !c.can_expand) ? ' style="display:none;"' : '';

    return '<div class="comment-item ' + depthClass + '"' + visibleClass + ' data-id="' + c.id + '">' +
        '<div class="comment-header">' +
          '<div class="comment-avatar">' + initial + '</div>' +
          '<span class="comment-author">' + authorName + '</span>' +
          getRoleBadge(c.author_role) +
          '<span class="comment-time"><i class="fas fa-clock"></i> ' + timeStr + '</span>' +
        '</div>' +
        contentHtml +
        actionsHtml +
        replyFormHtml +
        repliesHtml +
      '</div>';
  }

  function showReplyForm(commentId) {
    var form = document.getElementById('replyForm_' + commentId);
    if (form) {
      form.style.display = 'block';
      var input = document.getElementById('replyInput_' + commentId);
      if (input) input.focus();
    }
  }

  function hideReplyForm(commentId) {
    var form = document.getElementById('replyForm_' + commentId);
    if (form) {
      form.style.display = 'none';
      var input = document.getElementById('replyInput_' + commentId);
      if (input) input.value = '';
    }
  }

  function expandComment(commentId) {
    var collapsible = document.getElementById('collapsible_' + commentId);
    var btn = document.querySelector('[data-expand="' + commentId + '"]');
    if (collapsible && btn) {
      if (collapsible.style.display === 'none') {
        collapsible.style.display = 'block';
        btn.innerHTML = '<i class="fas fa-chevron-up"></i> 收起评论';
      } else {
        collapsible.style.display = 'none';
        btn.innerHTML = '<i class="fas fa-chevron-down"></i> 展开评论';
      }
    }
  }

  function submitReport() {
    if (!state.reporting) return;
    var auth = getAuth();
    if (!auth) { hideReportModal(); showLoginModal(); return; }

    var reasonType = document.getElementById('reportReasonType').value;
    var reason = document.getElementById('reportReason').value.trim();

    if (!reason) { showToast('请填写举报说明', 'error'); return; }

    apiCall(API.COMMUNITY.REPORT, {
      method: 'POST',
      body: JSON.stringify({
        target_type: state.reporting.type,
        target_id: state.reporting.id,
        reason: reason,
        reason_type: reasonType
      })
    }).then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '举报失败');
      }
      hideReportModal();
      showToast('举报已提交，感谢反馈', 'success');
    }).catch(function(err) {
      showToast(err.message || '举报失败', 'error');
    });
  }

  var _commentEventsBoundTree = null;

  function initCommentEvents() {
    var tree = document.getElementById('commentTree');
    if (!tree) return;
    // MutationObserver 在评论渲染时会反复触发；同一容器只绑定一次，避免监听器叠加导致重复请求
    if (tree === _commentEventsBoundTree) return;
    _commentEventsBoundTree = tree;

    tree.addEventListener('click', function(e) {
      var target = e.target.closest('[data-like]');
      if (target) {
        e.preventDefault();
        var cid = parseInt(target.getAttribute('data-like'), 10);
        toggleLike('comment', cid, target);
        return;
      }

      target = e.target.closest('[data-reply]');
      if (target) {
        e.preventDefault();
        var rid = parseInt(target.getAttribute('data-reply'), 10);
        showReplyForm(rid);
        return;
      }

      target = e.target.closest('[data-cancel-reply]');
      if (target) {
        e.preventDefault();
        var cid2 = parseInt(target.getAttribute('data-cancel-reply'), 10);
        hideReplyForm(cid2);
        return;
      }

      target = e.target.closest('[data-send-reply]');
      if (target) {
        e.preventDefault();
        var sid = parseInt(target.getAttribute('data-send-reply'), 10);
        submitComment(sid);
        return;
      }

      target = e.target.closest('[data-delete-comment]');
      if (target) {
        e.preventDefault();
        var did = parseInt(target.getAttribute('data-delete-comment'), 10);
        deleteComment(did);
        return;
      }

      target = e.target.closest('[data-report-comment]');
      if (target) {
        e.preventDefault();
        var rid2 = parseInt(target.getAttribute('data-report-comment'), 10);
        var auth = getAuth();
        if (!auth) { showLoginModal(); return; }
        showReportModal('comment', rid2);
        return;
      }

      target = e.target.closest('[data-expand]');
      if (target) {
        e.preventDefault();
        var eid = parseInt(target.getAttribute('data-expand'), 10);
        expandComment(eid);
        return;
      }
    });
  }

  function init() {
    var params = new URLSearchParams(window.location.search);
    var idStr = params.get('id');
    if (!idStr) {
      document.getElementById('mainContainer').innerHTML =
        '<div class="empty-state">' +
          '<i class="fas fa-exclamation-circle"></i>' +
          '<p>缺少帖子 ID</p>' +
          '<p><a href="community.html" style="color:var(--cyan);">返回社区</a></p>' +
        '</div>';
      return;
    }
    state.postId = parseInt(idStr, 10);
    if (!state.postId) {
      document.getElementById('mainContainer').innerHTML =
        '<div class="empty-state">' +
          '<i class="fas fa-exclamation-circle"></i>' +
          '<p>无效的帖子 ID</p>' +
          '<p><a href="community.html" style="color:var(--cyan);">返回社区</a></p>' +
        '</div>';
      return;
    }

    updateAuthUI();

    document.getElementById('loginModalCloseBtn').addEventListener('click', hideLoginModal);
    document.getElementById('loginModal').addEventListener('click', function(e) {
      if (e.target === this) hideLoginModal();
    });

    document.getElementById('deleteModalCancelBtn').addEventListener('click', hideDeleteModal);
    document.getElementById('deleteModal').addEventListener('click', function(e) {
      if (e.target === this) hideDeleteModal();
    });

    document.getElementById('reportModalCancelBtn').addEventListener('click', hideReportModal);
    document.getElementById('reportModalSubmitBtn').addEventListener('click', submitReport);
    document.getElementById('reportReason').addEventListener('input', function() {
      var len = this.value.length;
      document.getElementById('reportCharHint').textContent = len + ' / 500';
    });
    document.getElementById('reportModal').addEventListener('click', function(e) {
      if (e.target === this) hideReportModal();
    });

    loadPostDetail();

    var observer = new MutationObserver(function() {
      initCommentEvents();
    });
    observer.observe(document.getElementById('mainContainer'), { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
