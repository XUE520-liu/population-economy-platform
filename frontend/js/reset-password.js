(function() {
  'use strict';

  const EMAIL_REGEX = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;

  let captchaCountdown = 0;
  let verifiedEmail = '';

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
  // Modals
  // ============================================================
  function showErrorModal(title, message) {
    document.getElementById('errorTitle').textContent = title || '验证失败';
    document.getElementById('errorMessage').textContent = message || '请稍后重试';
    document.getElementById('errorModal').classList.add('show');
  }

  function showWarningModal(title, message, onOk) {
    document.getElementById('warningTitle').textContent = title || '提示';
    document.getElementById('warningMessage').textContent = message || '';
    const okBtn = document.getElementById('warningOkBtn');
    const newBtn = okBtn.cloneNode(true);
    okBtn.parentNode.replaceChild(newBtn, okBtn);
    newBtn.addEventListener('click', function() {
      document.getElementById('warningModal').classList.remove('show');
      if (onOk) onOk();
    });
    document.getElementById('warningModal').classList.add('show');
  }

  document.getElementById('errorOkBtn').addEventListener('click', function() {
    document.getElementById('errorModal').classList.remove('show');
  });

  document.getElementById('warningCancelBtn').addEventListener('click', function() {
    document.getElementById('warningModal').classList.remove('show');
  });

  // ============================================================
  // Prefill email from URL (?email=xxx)
  // ============================================================
  (function() {
    const params = new URLSearchParams(window.location.search);
    const email = params.get('email');
    if (email && EMAIL_REGEX.test(email)) {
      document.getElementById('resetEmail').value = email;
    }
  })();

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

  function clearAllErrors() {
    ['resetEmail', 'resetCaptcha'].forEach(id => setError(id, ''));
  }

  function validateEmail(email) {
    if (!email) return '请输入邮箱地址';
    if (!EMAIL_REGEX.test(email)) return '邮箱格式不正确';
    return '';
  }

  // ============================================================
  // Send captcha
  // ============================================================
  const sendCaptchaBtn = document.getElementById('sendCaptchaBtn');

  sendCaptchaBtn.addEventListener('click', async function() {
    const email = document.getElementById('resetEmail').value.trim();
    const errMsg = validateEmail(email);
    if (errMsg) {
      setError('resetEmail', errMsg);
      showToast(errMsg, 'error');
      return;
    }
    if (captchaCountdown > 0) return;

    sendCaptchaBtn.disabled = true;
    sendCaptchaBtn.innerHTML = '<span class="spinner"></span> 发送中...';

    try {
      await apiRequest(API.AUTH.RESET_PASSWORD_CAPTCHA, {
        method: 'POST', auth: false, body: { email }
      });
      showToast('重置密码验证码已发送，请查收邮件', 'success');
      captchaCountdown = 60;
      const timer = setInterval(() => {
        captchaCountdown--;
        if (captchaCountdown <= 0) {
          clearInterval(timer);
          sendCaptchaBtn.disabled = false;
          sendCaptchaBtn.innerHTML = '<i class="fas fa-paper-plane"></i> 获取验证码';
        } else {
          sendCaptchaBtn.innerHTML = `${captchaCountdown}s 后重试`;
        }
      }, 1000);
    } catch (err) {
      if (err.code === 404) {
        showWarningModal('邮箱未注册', '该邮箱尚未注册账号，请确认后重试，或前往注册新账号');
      } else if (err.code === 429) {
        showErrorModal('发送过于频繁', err.message || '请稍后再试');
      } else {
        showErrorModal('发送失败', err.message || '验证码发送失败，请稍后重试');
      }
      sendCaptchaBtn.disabled = false;
      sendCaptchaBtn.innerHTML = '<i class="fas fa-paper-plane"></i> 获取验证码';
    }
  });

  // ============================================================
  // Form submission: verify captcha -> get temp password
  // ============================================================
  document.getElementById('resetForm').addEventListener('submit', async function(e) {
    e.preventDefault();
    clearAllErrors();

    const email = document.getElementById('resetEmail').value.trim();
    const captcha_code = document.getElementById('resetCaptcha').value.trim();

    let hasError = false;

    const emailErr = validateEmail(email);
    if (emailErr) { setError('resetEmail', emailErr); hasError = true; }

    if (!captcha_code) { setError('resetCaptcha', '请输入验证码'); hasError = true; }
    else if (captcha_code.length !== 6) { setError('resetCaptcha', '验证码为 6 位数字'); hasError = true; }

    if (hasError) {
      showToast('请检查并修正表单中的错误', 'error');
      return;
    }

    const btn = document.getElementById('submitBtn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 验证中...';

    try {
      const data = await apiRequest(API.AUTH.RESET_PASSWORD, {
        method: 'POST',
        auth: false,
        body: {
          email,
          captcha: captcha_code
        }
      });

      verifiedEmail = email;

      // Lock inputs after success
      document.getElementById('resetEmail').disabled = true;
      document.getElementById('resetCaptcha').disabled = true;
      sendCaptchaBtn.disabled = true;

      // Show email in success modal
      document.getElementById('modalEmail').textContent = email;
      document.getElementById('successModal').classList.add('show');

      // Store auto-login tokens for the "change password" option
      if (data && data.token && data.user) {
        window._resetAuthData = data;
      }
    } catch (err) {
      showErrorModal('验证失败', err.message || '验证码错误或已过期，请重新获取');
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-unlock"></i> 验证并获取临时密码';
    }
  });

  // ============================================================
  // Success modal actions
  // ============================================================
  // Option 1: Go to login page (email prefilled)
  document.getElementById('btnGoLogin').addEventListener('click', function() {
    window.location.href = 'login.html?email=' + encodeURIComponent(verifiedEmail);
  });

  // Option 2: Change password — auto-login then jump to user center
  document.getElementById('btnChangePwd').addEventListener('click', function() {
    const data = window._resetAuthData;
    if (!data || !data.token) {
      showToast('登录状态获取失败，请使用「去登录」选项', 'error');
      return;
    }

    // Store tokens & user info just like the login page does
    const user = data.user;
    const expiresIn = data.token.expires_in || 7200;
    const userPayload = {
      uid: user.uid,
      email: user.email,
      username: user.username,
      role: user.role,
      expires_at: Date.now() + expiresIn * 1000,
    };

    localStorage.setItem(AUTH_KEY, data.token.access_token);
    localStorage.setItem(REFRESH_KEY, data.token.refresh_token);
    localStorage.setItem(USER_KEY, JSON.stringify(userPayload));

    // Redirect to profile page (user center) where the change-password
    // section lives. The user uses the temp password (from email) as the
    // "old password" to set a new one.
    window.location.href = 'profile.html';
  });

})();
