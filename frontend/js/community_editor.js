/* community_editor.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
(function() {
  var state = {
    postId: null,
    isEditMode: false,
    post: null,
    uploadedImages: [],
    submitting: false
  };

  var BANNED_WORDS = [
    '法轮功', '法轮大法', '真善忍',
    '自杀', '轻生', '自残',
    '毒品交易', '贩毒',
    '色情网站', 'pornhub',
    '枪支买卖'
  ];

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
    checkAuthAndRender();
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

  function checkSensitiveWords(text) {
    if (!text) return [];
    var found = [];
    var lower = text.toLowerCase();
    for (var i = 0; i < BANNED_WORDS.length; i++) {
      var w = BANNED_WORDS[i];
      if (lower.indexOf(w.toLowerCase()) !== -1) {
        found.push(w);
      }
    }
    return found;
  }

  function checkAuthAndRender() {
    var auth = getAuth();
    if (!auth) {
      renderLoginRequired();
    } else {
      renderEditor();
    }
  }

  function renderLoginRequired() {
    var container = document.getElementById('mainContainer');
    container.innerHTML =
      '<div class="login-required">' +
        '<i class="fas fa-lock"></i>' +
        '<h3>需要登录</h3>' +
        '<p>您需要登录后才能发帖。登录后即可参与社区互动，<br>分享您的数据洞察与分析见解。</p>' +
        '<a href="login.html" class="btn-login">' +
          '<i class="fas fa-right-to-bracket"></i> 立即登录' +
        '</a>' +
      '</div>';
  }

  function renderEditor() {
    var container = document.getElementById('mainContainer');
    var isEdit = state.isEditMode;
    var title = isEdit ? '编辑帖子' : '创建新帖';
    document.getElementById('pageTitle').textContent = isEdit ? '编辑帖子' : '发帖';

    container.innerHTML =
      '<div class="editor-card">' +
        '<div class="editor-header">' +
          '<div class="editor-mode ' + (isEdit ? 'edit-mode' : '') + '">' +
            '<i class="fas ' + (isEdit ? 'fa-pen-to-square' : 'fa-plus') + '"></i>' +
            '<span>' + title + '</span>' +
          '</div>' +
        '</div>' +

        '<div class="form-group">' +
          '<label class="form-label">标题<span class="required">*</span></label>' +
          '<input type="text" class="form-input char-limit" id="postTitle" maxlength="200" placeholder="请输入帖子标题 (最多 200 字)">' +
          '<div class="char-counter"><span class="count" id="titleCount">0 / 200</span></div>' +
        '</div>' +

        '<div class="form-group">' +
          '<label class="form-label">内容<span class="required">*</span></label>' +
          '<textarea class="form-textarea char-limit" id="postContent" maxlength="5000" placeholder="分享你的数据洞察、分析见解或问题... (最多 5000 字)"></textarea>' +
          '<div class="char-counter"><span class="count" id="contentCount">0 / 5000</span></div>' +
        '</div>' +

        '<div class="form-group">' +
          '<label class="form-label">可见性</label>' +
          '<div class="visibility-group">' +
            '<div class="visibility-option active" data-value="1" id="optPublic">' +
              '<i class="fas fa-globe"></i>' +
              '<div><div>公开</div><div class="opt-desc">所有人可见</div></div>' +
            '</div>' +
            '<div class="visibility-option" data-value="0" id="optPrivate">' +
              '<i class="fas fa-lock"></i>' +
              '<div><div>私人</div><div class="opt-desc">仅自己可见</div></div>' +
            '</div>' +
          '</div>' +
        '</div>' +

        (!isEdit ?
        '<div class="form-group">' +
          '<label class="form-label">图片</label>' +
          '<div class="image-upload-area" id="uploadArea">' +
            '<i class="fas fa-cloud-upload-alt upload-icon"></i>' +
            '<div class="upload-text">点击或拖拽图片到此处上传</div>' +
            '<div class="upload-hint">支持 JPG / PNG 格式，单张不超过 5MB</div>' +
          '</div>' +
          '<div class="image-list" id="imageList"></div>' +
          '<input type="file" id="fileInput" accept="image/*" style="position:absolute;left:-9999px;opacity:0;width:1px;height:1px;">' +
        '</div>' : '') +

        '<div class="sensitive-warning" id="sensitiveWarning">' +
          '<i class="fas fa-triangle-exclamation"></i>' +
          '<span>检测到敏感词，请修改后再提交：</span>' +
          '<div class="matched-words" id="matchedWords"></div>' +
        '</div>' +

        '<div class="editor-actions">' +
          '<button type="button" class="btn-cancel" id="btnCancel">' +
            '<i class="fas fa-xmark"></i> 取消' +
          '</button>' +
          '<button type="button" class="btn-submit" id="btnSubmit">' +
            '<i class="fas fa-paper-plane"></i> ' + (isEdit ? '保存修改' : '发布帖子') +
          '</button>' +
        '</div>' +
      '</div>';

    initEditor();
  }

  function initEditor() {
    var titleInput = document.getElementById('postTitle');
    var contentInput = document.getElementById('postContent');
    var titleCount = document.getElementById('titleCount');
    var contentCount = document.getElementById('contentCount');
    var sensitiveWarning = document.getElementById('sensitiveWarning');

    titleInput.addEventListener('input', function() {
      var len = titleInput.value.length;
      titleCount.textContent = len + ' / 200';
      if (len >= 200) titleCount.classList.add('over');
      else titleCount.classList.remove('over');
      checkSensitiveLive();
    });

    contentInput.addEventListener('input', function() {
      var len = contentInput.value.length;
      contentCount.textContent = len + ' / 5000';
      if (len >= 5000) contentCount.classList.add('over');
      else contentCount.classList.remove('over');
      checkSensitiveLive();
    });

    function checkSensitiveLive() {
      var text = titleInput.value + ' ' + contentInput.value;
      var found = checkSensitiveWords(text);
      if (found.length > 0) {
        var wordsHtml = '';
        for (var i = 0; i < found.length; i++) {
          wordsHtml += '<span>' + escapeHtml(found[i]) + '</span>';
        }
        document.getElementById('matchedWords').innerHTML = wordsHtml;
        sensitiveWarning.classList.add('show');
      } else {
        sensitiveWarning.classList.remove('show');
      }
    }

    var visibilityOptions = document.querySelectorAll('.visibility-option');
    for (var i = 0; i < visibilityOptions.length; i++) {
      visibilityOptions[i].addEventListener('click', function() {
        for (var j = 0; j < visibilityOptions.length; j++) {
          visibilityOptions[j].classList.remove('active');
        }
        this.classList.add('active');
      });
    }

    document.getElementById('btnCancel').addEventListener('click', function() {
      if (confirm('确定要取消吗？已填写的内容将会丢失。')) {
        window.location.href = 'community.html';
      }
    });

    document.getElementById('btnSubmit').addEventListener('click', function() {
      submitPost();
    });

    if (!state.isEditMode) {
      initImageUpload();
    }

    if (state.isEditMode && state.post) {
      loadPostForEdit();
    }
  }

  function loadPostForEdit() {
    var titleInput = document.getElementById('postTitle');
    var contentInput = document.getElementById('postContent');
    var post = state.post;

    if (post) {
      titleInput.value = post.title || '';
      contentInput.value = post.content || '';
      document.getElementById('titleCount').textContent = (post.title || '').length + ' / 200';
      document.getElementById('contentCount').textContent = (post.content || '').length + ' / 5000';

      var visibilityOpt = document.querySelector('.visibility-option[data-value="' + (post.visibility || 1) + '"]');
      if (visibilityOpt) {
        var opts = document.querySelectorAll('.visibility-option');
        for (var i = 0; i < opts.length; i++) {
          opts[i].classList.remove('active');
        }
        visibilityOpt.classList.add('active');
      }
    }
  }

  function initImageUpload() {
    var uploadArea = document.getElementById('uploadArea');
    var fileInput = document.getElementById('fileInput');
    var imageList = document.getElementById('imageList');

    uploadArea.addEventListener('click', function() {
      fileInput.click();
    });

    uploadArea.addEventListener('dragover', function(e) {
      e.preventDefault();
      uploadArea.style.borderColor = 'var(--cyan)';
      uploadArea.style.background = 'rgba(5, 213, 255, 0.05)';
    });

    uploadArea.addEventListener('dragleave', function() {
      uploadArea.style.borderColor = '';
      uploadArea.style.background = '';
    });

    uploadArea.addEventListener('drop', function(e) {
      e.preventDefault();
      uploadArea.style.borderColor = '';
      uploadArea.style.background = '';
      if (e.dataTransfer.files.length > 0) {
        handleFiles(e.dataTransfer.files);
      }
    });

    fileInput.addEventListener('change', function(e) {
      if (e.target.files.length > 0) {
        handleFiles(e.target.files);
      }
      fileInput.value = '';
    });
  }

  function handleFiles(files) {
    var auth = getAuth();
    if (!auth) {
      showToast('请先登录', 'error');
      return;
    }

    for (var i = 0; i < files.length; i++) {
      (function(file) {
        var reader = new FileReader();
        reader.onload = function(e) {
          var placeholder = {
            url: e.target.result,
            uploading: true,
            file: file
          };
          state.uploadedImages.push(placeholder);
          renderImageList();
          uploadImage(file, placeholder);
        };
        reader.readAsDataURL(file);
      })(files[i]);
    }
  }

  function uploadImage(file, placeholder) {
    var auth = getAuth();
    var formData = new FormData();
    formData.append('file', file);

    fetch(API.COMMUNITY.UPLOAD_IMAGE, {
      method: 'POST',
      headers: {
        'Authorization': 'Bearer ' + (auth ? auth.token : '')
      },
      body: formData
    })
    .then(function(res) { return res.json(); })
    .then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '上传失败');
      }
      placeholder.url = data.data && data.data.url ? data.data.url : placeholder.url;
      placeholder.uploading = false;
      state.uploadedImages = state.uploadedImages.slice();
      renderImageList();
    })
    .catch(function(err) {
      placeholder.uploading = false;
      placeholder.failed = true;
      renderImageList();
      showToast('图片上传失败: ' + (err.message || '未知错误'), 'error');
    });
  }

  function removeImage(index) {
    state.uploadedImages.splice(index, 1);
    renderImageList();
  }

  function renderImageList() {
    var imageList = document.getElementById('imageList');
    var uploadArea = document.getElementById('uploadArea');
    if (!imageList) return;

    if (state.uploadedImages.length > 0) {
      uploadArea.classList.add('has-images');
    } else {
      uploadArea.classList.remove('has-images');
    }

    var html = '';
    for (var i = 0; i < state.uploadedImages.length; i++) {
      var img = state.uploadedImages[i];
      html +=
        '<div class="image-item">' +
          '<img src="' + escapeHtml(img.url) + '" alt="图片' + (i + 1) + '">' +
          (img.uploading ?
            '<div class="loading-overlay"><i class="fas fa-spinner"></i></div>' :
            '<button class="remove-btn" data-index="' + i + '" title="删除">' +
              '<i class="fas fa-xmark"></i>' +
            '</button>') +
        '</div>';
    }
    imageList.innerHTML = html;

    var removeBtns = imageList.querySelectorAll('.remove-btn');
    for (var j = 0; j < removeBtns.length; j++) {
      removeBtns[j].addEventListener('click', function() {
        var idx = parseInt(this.getAttribute('data-index'), 10);
        removeImage(idx);
      });
    }
  }

  function submitPost() {
    if (state.submitting) return;

    var auth = getAuth();
    if (!auth) {
      showLoginModal();
      return;
    }

    var titleInput = document.getElementById('postTitle');
    var contentInput = document.getElementById('postContent');
    var title = titleInput.value.trim();
    var content = contentInput.value.trim();
    var visibility = document.querySelector('.visibility-option.active');
    var visibilityVal = visibility ? parseInt(visibility.getAttribute('data-value'), 10) : 1;

    if (!title) {
      showToast('请输入标题', 'error');
      titleInput.focus();
      return;
    }
    if (!content) {
      showToast('请输入内容', 'error');
      contentInput.focus();
      return;
    }
    if (title.length > 200) {
      showToast('标题超过 200 字限制', 'error');
      return;
    }
    if (content.length > 5000) {
      showToast('内容超过 5000 字限制', 'error');
      return;
    }

    var sensitiveFound = checkSensitiveWords(title + ' ' + content);
    if (sensitiveFound.length > 0) {
      var warningHtml = '检测到敏感词：' + sensitiveFound.join('、') + '，请修改后再提交';
      showToast(warningHtml, 'error');
      var warningEl = document.getElementById('sensitiveWarning');
      var wordsHtml = '';
      for (var w = 0; w < sensitiveFound.length; w++) {
        wordsHtml += '<span>' + escapeHtml(sensitiveFound[w]) + '</span>';
      }
      document.getElementById('matchedWords').innerHTML = wordsHtml;
      warningEl.classList.add('show');
      return;
    }

    var btnSubmit = document.getElementById('btnSubmit');
    state.submitting = true;
    btnSubmit.disabled = true;
    btnSubmit.innerHTML = '<i class="fas fa-spinner"></i> ' + (state.isEditMode ? '保存中...' : '发布中...');

    var body = {
      title: title,
      content: content,
      visibility: visibilityVal
    };

    if (!state.isEditMode) {
      var imageUrls = [];
      for (var i = 0; i < state.uploadedImages.length; i++) {
        if (!state.uploadedImages[i].uploading && !state.uploadedImages[i].failed) {
          imageUrls.push(state.uploadedImages[i].url);
        }
      }
      body.image_urls = imageUrls;
    }

    var url, method;
    if (state.isEditMode) {
      url = API.COMMUNITY.POST(state.postId);
      method = 'PUT';
    } else {
      url = API.COMMUNITY.POSTS;
      method = 'POST';
    }

    var headers = {
      'Content-Type': 'application/json',
      'Authorization': 'Bearer ' + auth.token
    };

    fetch(url, {
      method: method,
      headers: headers,
      body: JSON.stringify(body)
    })
    .then(function(res) { return res.json(); })
    .then(function(data) {
      if (data.code !== 0 && data.code !== 200) {
        throw new Error(data.msg || '操作失败');
      }

      if (state.isEditMode) {
        showToast('帖子已更新', 'success');
        setTimeout(function() {
          window.location.href = 'community_post.html?id=' + state.postId;
        }, 800);
      } else {
        var newId = data.data && data.data.id ? data.data.id : null;
        if (newId) {
          showToast('帖子发布成功！', 'success');
          setTimeout(function() {
            window.location.href = 'community_post.html?id=' + newId;
          }, 800);
        } else {
          showToast('帖子发布成功！', 'success');
          setTimeout(function() {
            window.location.href = 'community.html';
          }, 800);
        }
      }
    })
    .catch(function(err) {
      showToast('操作失败: ' + (err.message || '未知错误'), 'error');
      state.submitting = false;
      btnSubmit.disabled = false;
      btnSubmit.innerHTML = '<i class="fas fa-paper-plane"></i> ' + (state.isEditMode ? '保存修改' : '发布帖子');
    });
  }

  function init() {
    var params = new URLSearchParams(window.location.search);
    var idStr = params.get('id');
    if (idStr) {
      var id = parseInt(idStr, 10);
      if (!isNaN(id)) {
        state.isEditMode = true;
        state.postId = id;
      }
    }

    updateAuthUI();

    if (state.isEditMode && state.postId) {
      var auth = getAuth();
      if (!auth) {
        showLoginModal();
        return;
      }
      fetch(API.COMMUNITY.POST(state.postId), {
        headers: { 'Authorization': 'Bearer ' + auth.token }
      })
      .then(function(res) { return res.json(); })
      .then(function(data) {
        if (data.code !== 0 && data.code !== 200) {
          throw new Error(data.msg || '加载帖子失败');
        }
        state.post = data.data;
        checkAuthAndRender();
      })
      .catch(function(err) {
        showToast('加载帖子失败: ' + (err.message || '未知错误'), 'error');
        setTimeout(function() {
          window.location.href = 'community.html';
        }, 1500);
      });
    } else {
      checkAuthAndRender();
    }

    document.getElementById('loginModalCloseBtn').addEventListener('click', hideLoginModal);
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
