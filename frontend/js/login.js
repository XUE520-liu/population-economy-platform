(function() {
  'use strict';

  const EMAIL_REGEX = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;

  // ============================================================
  // Toast
  // ============================================================
  let toastTimer;
  function showToast(message, type = 'info') {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.className = `toast ${type} show`;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove('show'), 4000);
  }

  // ============================================================
  // URL email auto-fill and cleanup
  // ============================================================
  function handleEmailFromURL() {
    const params = new URLSearchParams(window.location.search);
    const email = params.get('email');

    if (email) {
      const emailInput = document.getElementById('loginEmail');
      if (EMAIL_REGEX.test(email)) {
        emailInput.value = email;
        const notice = document.getElementById('emailNotice');
        document.getElementById('prefilledEmail').textContent = email;
        notice.classList.add('show');
        showToast('邮箱已自动填充，请输入密码登录', 'info');
      }

      // Clean URL after processing
      const cleanUrl = window.location.pathname + window.location.hash;
      window.history.replaceState({}, document.title, cleanUrl);
    }
  }

  document.getElementById('clearEmail').addEventListener('click', function() {
    document.getElementById('loginEmail').value = '';
    document.getElementById('emailNotice').classList.remove('show');
    document.getElementById('loginEmail').focus();
  });

  // ============================================================
  // Password visibility toggle
  // ============================================================
  document.getElementById('togglePassword').addEventListener('click', function() {
    const pwd = document.getElementById('loginPassword');
    const icon = this.querySelector('i');
    if (pwd.type === 'password') {
      pwd.type = 'text';
      icon.className = 'fas fa-eye-slash';
    } else {
      pwd.type = 'password';
      icon.className = 'fas fa-eye';
    }
  });

  // ============================================================
  // Forgot password — go to reset page (carry over typed email)
  // ============================================================
  document.getElementById('forgotLink').addEventListener('click', function(e) {
    e.preventDefault();
    const email = document.getElementById('loginEmail').value.trim();
    const url = EMAIL_REGEX.test(email)
      ? 'reset-password.html?email=' + encodeURIComponent(email)
      : 'reset-password.html';
    window.location.href = url;
  });

  // ============================================================
  // Validation helpers
  // ============================================================
  function setError(fieldId, message) {
    const errEl = document.getElementById('err' + fieldId.charAt(0).toUpperCase() + fieldId.slice(1));
    const input = document.getElementById(fieldId);
    if (errEl) {
      if (message) {
        errEl.textContent = message;
        errEl.classList.add('show');
      } else {
        errEl.classList.remove('show');
      }
    }
    if (input) {
      if (message) input.classList.add('error');
      else input.classList.remove('error');
    }
  }

  // Real-time validation on blur
  document.getElementById('loginEmail').addEventListener('blur', function() {
    if (!this.value.trim()) {
      setError('loginEmail', '请输入邮箱地址');
    } else if (!EMAIL_REGEX.test(this.value.trim())) {
      setError('loginEmail', '邮箱格式不正确');
    } else {
      setError('loginEmail', '');
    }
  });

  document.getElementById('loginPassword').addEventListener('blur', function() {
    if (!this.value) {
      setError('loginPassword', '请输入密码');
    } else {
      setError('loginPassword', '');
    }
  });

  // ============================================================
  // Login form submission
  // ============================================================
  document.getElementById('loginForm').addEventListener('submit', async function(e) {
    e.preventDefault();

    const email = document.getElementById('loginEmail').value.trim();
    const password = document.getElementById('loginPassword').value;

    let hasError = false;

    if (!email) { setError('loginEmail', '请输入邮箱地址'); hasError = true; }
    else if (!EMAIL_REGEX.test(email)) { setError('loginEmail', '邮箱格式不正确'); hasError = true; }

    if (!password) { setError('loginPassword', '请输入密码'); hasError = true; }

    if (hasError) {
      showToast('请检查并修正表单中的错误', 'error');
      return;
    }

    const btn = document.getElementById('loginBtn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 登录中...';

    try {
      const data = await apiRequest(API.AUTH.LOGIN, {
        method: 'POST',
        auth: false,
        body: { email, password }
      });

      // Store auth data（access / refresh token 一起写入，供统一请求层续期）
      setAuth(data.token, data.user);

      showToast(`欢迎回来，${data.user.username}！`, 'success');

      // Redirect after short delay
      setTimeout(() => {
        window.location.href = '/';
      }, 1200);
    } catch (err) {
      showToast(err.message, 'error');
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-right-to-bracket"></i> 登 录';
    }
  });

  // ============================================================
  // Init
  // ============================================================
  handleEmailFromURL();

})();
