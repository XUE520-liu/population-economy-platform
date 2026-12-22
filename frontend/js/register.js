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
  // Modal
  // ============================================================
  function showModal({ icon = 'success', title = '提示', message = '', actions = [] }) {
    const modal = document.getElementById('modal');
    const modalIcon = document.getElementById('modalIcon');
    const modalTitle = document.getElementById('modalTitle');
    const modalMessage = document.getElementById('modalMessage');
    const modalActions = document.getElementById('modalActions');

    modalIcon.className = `modal-icon ${icon}`;
    const iconMap = { success: 'fa-check', warning: 'fa-triangle-exclamation', error: 'fa-xmark' };
    modalIcon.innerHTML = `<i class="fas ${iconMap[icon] || 'fa-check'}"></i>`;
    modalTitle.textContent = title;
    modalMessage.textContent = message;

    modalActions.innerHTML = '';
    actions.forEach(a => {
      const btn = document.createElement('button');
      btn.className = `modal-btn ${a.style || 'primary'}`;
      btn.textContent = a.label;
      btn.addEventListener('click', () => {
        modal.classList.remove('show');
        if (a.onClick) a.onClick();
      });
      modalActions.appendChild(btn);
    });

    modal.classList.add('show');
  }

  // ============================================================
  // Validation helpers
  // ============================================================
  function setError(fieldId, message) {
    let errId;
    if (fieldId === 'agreeTerms') {
      errId = 'errAgreement';
    } else if (fieldId.startsWith('reg')) {
      errId = 'err' + fieldId.slice(3);
    } else {
      errId = 'err' + fieldId.charAt(0).toUpperCase() + fieldId.slice(1);
    }
    const errEl = document.getElementById(errId);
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
    ['regEmail', 'regCaptcha', 'regNickname', 'regPassword', 'regConfirmPassword'].forEach(id => setError(id, ''));
    setError('agreeTerms', '');
  }

  function validateEmail(email) {
    if (!email) return '请输入邮箱地址';
    if (!EMAIL_REGEX.test(email)) return '邮箱格式不正确';
    return '';
  }

  function validateNickname(nickname) {
    if (!nickname) return '请输入昵称';
    if (nickname.length < 2) return '昵称至少 2 个字符';
    if (nickname.length > 16) return '昵称最多 16 个字符';
    if (!/^[\u4e00-\u9fa5a-zA-Z0-9_-]+$/.test(nickname)) return '昵称仅允许中英文、数字、下划线和横杠';
    return '';
  }

  function validatePassword(password) {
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

  function getPasswordStrength(password) {
    if (!password) return { level: 0, label: '密码强度' };
    let score = 0;
    if (password.length >= 8) score++;
    if (/[A-Z]/.test(password)) score++;
    if (/[0-9]/.test(password)) score++;
    if (/[^A-Za-z0-9]/.test(password)) score++;

    if (score <= 1) return { level: 1, label: '弱' };
    if (score <= 2) return { level: 2, label: '中等' };
    return { level: 3, label: '强' };
  }

  function updatePasswordStrength(password) {
    const strength = getPasswordStrength(password);
    const container = document.getElementById('pwdStrength');
    const fill = document.getElementById('strengthFill');
    const label = document.getElementById('strengthLabel');

    if (!password) {
      container.classList.remove('show');
      return;
    }
    container.classList.add('show');
    fill.className = 'strength-bar-fill ' + (['', 'weak', 'medium', 'strong'][strength.level] || 'weak');
    label.textContent = '密码强度: ' + strength.label;
  }

  // ============================================================
  // Password visibility toggle
  // ============================================================
  document.getElementById('togglePassword').addEventListener('click', function() {
    const pwd = document.getElementById('regPassword');
    const icon = this.querySelector('i');
    if (pwd.type === 'password') {
      pwd.type = 'text';
      icon.className = 'fas fa-eye-slash';
    } else {
      pwd.type = 'password';
      icon.className = 'fas fa-eye';
    }
  });

  document.getElementById('toggleConfirmPassword').addEventListener('click', function() {
    const pwd = document.getElementById('regConfirmPassword');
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
  // Real-time validation on blur
  // ============================================================
  document.getElementById('regEmail').addEventListener('blur', function() {
    setError('regEmail', validateEmail(this.value.trim()));
  });

  document.getElementById('regNickname').addEventListener('blur', function() {
    setError('regNickname', validateNickname(this.value.trim()));
  });
  document.getElementById('regNickname').addEventListener('input', function() {
    this.value = this.value.trim();
    const err = validateNickname(this.value);
    if (err) setError('regNickname', err);
    else setError('regNickname', '');
  });

  document.getElementById('regPassword').addEventListener('blur', function() {
    setError('regPassword', validatePassword(this.value));
    // Also re-validate confirm password if it has value
    const confirm = document.getElementById('regConfirmPassword').value;
    if (confirm) {
      if (confirm !== this.value) {
        setError('regConfirmPassword', '两次输入的密码不一致');
      } else {
        setError('regConfirmPassword', '');
      }
    }
  });

  document.getElementById('regPassword').addEventListener('input', function() {
    updatePasswordStrength(this.value);
  });

  document.getElementById('regConfirmPassword').addEventListener('blur', function() {
    const pwd = document.getElementById('regPassword').value;
    if (!this.value) {
      setError('regConfirmPassword', '请再次输入密码');
    } else if (pwd && this.value !== pwd) {
      setError('regConfirmPassword', '两次输入的密码不一致');
    } else {
      setError('regConfirmPassword', '');
    }
  });

  // ============================================================
  // Send captcha
  // ============================================================
  const sendCaptchaBtn = document.getElementById('sendCaptchaBtn');
  let captchaCountdown = 0;

  sendCaptchaBtn.addEventListener('click', async function() {
    const email = document.getElementById('regEmail').value.trim();
    const errMsg = validateEmail(email);
    if (errMsg) {
      setError('regEmail', errMsg);
      showToast(errMsg, 'error');
      return;
    }
    if (captchaCountdown > 0) return;

    sendCaptchaBtn.disabled = true;
    sendCaptchaBtn.innerHTML = '<span class="spinner"></span> 发送中...';

    try {
      await apiRequest(API.AUTH.CAPTCHA_REGISTER, {
        method: 'POST', auth: false, body: { email }
      });
      showToast('验证码已发送，请查收邮件', 'success');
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
      if (err.code === 400 && err.message.includes('已注册')) {
        showModal({
          icon: 'warning',
          title: '邮箱已注册',
          message: '该邮箱已注册，请直接登录',
          actions: [
            { label: '前往登录', primary: true, onClick: () => {
              window.location.href = 'login.html?email=' + encodeURIComponent(email);
            }},
            { label: '取消', style: 'secondary' }
          ]
        });
      } else {
        showToast(err.message, 'error');
      }
      sendCaptchaBtn.disabled = false;
      sendCaptchaBtn.innerHTML = '<i class="fas fa-paper-plane"></i> 获取验证码';
    }
  });

  // ============================================================
  // Form submission
  // ============================================================
  document.getElementById('registerForm').addEventListener('submit', async function(e) {
    e.preventDefault();
    clearAllErrors();

    const email = document.getElementById('regEmail').value.trim();
    const captcha_code = document.getElementById('regCaptcha').value.trim();
    const username = document.getElementById('regNickname').value.trim();
    const password = document.getElementById('regPassword').value;
    const confirm_password = document.getElementById('regConfirmPassword').value;
    const agreed = document.getElementById('agreeTerms').checked;

    let hasError = false;

    // Validate all fields
    const emailErr = validateEmail(email);
    if (emailErr) { setError('regEmail', emailErr); hasError = true; }

    if (!captcha_code) { setError('regCaptcha', '请输入验证码'); hasError = true; }
    else if (captcha_code.length !== 6) { setError('regCaptcha', '验证码为 6 位数字'); hasError = true; }

    const nicknameErr = validateNickname(username);
    if (nicknameErr) { setError('regNickname', nicknameErr); hasError = true; }

    const pwdErr = validatePassword(password);
    if (pwdErr) { setError('regPassword', pwdErr); hasError = true; }

    if (!confirm_password) { setError('regConfirmPassword', '请再次输入密码'); hasError = true; }
    else if (password && confirm_password !== password) {
      setError('regConfirmPassword', '两次输入的密码不一致');
      setError('regPassword', '两次输入的密码不一致');
      hasError = true;
    }

    if (!agreed) { setError('agreeTerms', '请先阅读并同意用户协议'); hasError = true; }

    if (hasError) {
      showToast('请检查并修正表单中的错误', 'error');
      return;
    }

    // Submit
    const btn = document.getElementById('submitBtn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> 注册中...';

    try {
      await apiRequest(API.AUTH.REGISTER, {
        method: 'POST',
        auth: false,
        body: {
          email,
          username,
          password,
          captcha: captcha_code
        }
      });

      // Show success modal
      showModal({
        icon: 'success',
        title: '注册成功！',
        message: '您的账号已创建成功，即将跳转至登录页面',
        actions: [
          { label: '前往登录', primary: true, onClick: () => {
            window.location.href = 'login.html?email=' + encodeURIComponent(email);
          }}
        ]
      });
    } catch (err) {
      showToast(err.message, 'error');
      btn.disabled = false;
      btn.innerHTML = '<i class="fas fa-user-plus"></i> 创建账号';
    }
  });

})();
