(function () {
  'use strict';

  const chatBody   = document.getElementById('chatBody');
  const chatInput  = document.getElementById('chatInput');
  const sendBtn    = document.getElementById('sendBtn');
  const clearBtn   = document.getElementById('clearBtn');
  const errBanner  = document.getElementById('errorBanner');
  const authGate   = document.getElementById('authGate');
  const chatMain   = document.getElementById('chatMain');
  const suggestions = document.getElementById('suggestions');

  let sending = false;

  const auth = getAuth();
  if (!auth) {
    authGate.style.display = '';
    chatMain.style.display = 'none';
    return;
  }
  authGate.style.display = 'none';
  chatMain.style.display = 'flex';

  // --- Helpers ---
  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // Minimal, safe markdown renderer: bold, italic, inline code, links, lists, paragraphs, line breaks.
  function renderMarkdown(text) {
    // Escape first to prevent XSS
    let t = escapeHtml(text);

    // Fenced code blocks ```...```
    t = t.replace(/```([\s\S]*?)```/g, (_, code) =>
      `<pre><code>${code.replace(/^\n/, '')}</code></pre>`);

    // Inline code `code`
    t = t.replace(/`([^`\n]+)`/g, '<code>$1</code>');

    // Bold **text** or __text__
    t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    t = t.replace(/__([^_]+)__/g, '<strong>$1</strong>');

    // Italic *text* or _text_ (avoid clashing with bold)
    t = t.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    t = t.replace(/(^|[^_])_([^_\n]+)_/g, '$1<em>$2</em>');

    // Links [text](url) — only allow http/https or relative paths
    t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]*)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>');

    // Convert lines into paragraphs / list items
    const lines = t.split(/\n/);
    const out = [];
    let listOpen = false;
    let paraBuf = [];

    function flushPara() {
      if (paraBuf.length) {
        out.push('<p>' + paraBuf.join('<br>') + '</p>');
        paraBuf = [];
      }
    }
    function closeList() {
      if (listOpen) { out.push(listOpen === 'ul' ? '</ul>' : '</ol>'); listOpen = false; }
    }

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) { flushPara(); closeList(); continue; }
      // Unordered list item: - text or * text
      const ul = line.match(/^[-*]\s+(.*)$/);
      // Ordered list item: 1. text
      const ol = line.match(/^\d+\.\s+(.*)$/);
      if (ul) {
        flushPara();
        if (listOpen !== 'ul') { closeList(); out.push('<ul>'); listOpen = 'ul'; }
        out.push('<li>' + ul[1] + '</li>');
      } else if (ol) {
        flushPara();
        if (listOpen !== 'ol') { closeList(); out.push('<ol>'); listOpen = 'ol'; }
        out.push('<li>' + ol[1] + '</li>');
      } else {
        closeList();
        paraBuf.push(line);
      }
    }
    flushPara();
    closeList();
    return out.join('');
  }

  function appendMessage(role, content, opts) {
    opts = opts || {};
    // Hide suggestions on first user/assistant message
    if (suggestions && suggestions.parentNode === chatBody) {
      suggestions.remove();
    }
    const div = document.createElement('div');
    div.className = 'msg ' + (role === 'user' ? 'user' : 'assistant');
    const roleLabel = role === 'user'
      ? (auth.user.username || auth.user.email || '你')
      : 'AI 助手';
    const bodyHtml = opts.raw ? content : renderMarkdown(content);
    const botAvatar = '<img src="img/ai-avatar.svg" style="width:100%;height:100%;object-fit:cover;border-radius:50%;" alt="AI">';
    div.innerHTML =
      '<div class="msg-avatar">' +
        (role === 'user' ? '<i class="fas fa-user"></i>' : botAvatar) +
      '</div>' +
      '<div class="msg-content">' +
        '<div class="msg-role">' + escapeHtml(roleLabel) + '</div>' +
        '<div class="msg-bubble">' + bodyHtml + '</div>' +
      '</div>';
    chatBody.appendChild(div);
    chatBody.scrollTop = chatBody.scrollHeight;
    return div;
  }

  function showError(msg) {
    errBanner.textContent = msg;
    errBanner.style.display = msg ? '' : 'none';
  }

  // --- Greeting ---
  fetch(API.AI.CONFIG, {
    headers: { 'Authorization': 'Bearer ' + auth.token }
  })
    .then(r => r.json())
    .then(res => {
      if (res && res.data && res.data.greeting) {
        appendMessage('assistant', res.data.greeting, { raw: false });
      }
    })
    .catch(() => { /* ignore greeting errors */ });

  // --- Input handling ---
  function autoGrow() {
    chatInput.style.height = 'auto';
    chatInput.style.height = Math.min(chatInput.scrollHeight, 140) + 'px';
    sendBtn.disabled = sending || !chatInput.value.trim();
  }
  chatInput.addEventListener('input', autoGrow);
  chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!sendBtn.disabled) sendMessage();
    }
  });

  // --- Send ---
  async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text || sending) return;
    sending = true;
    sendBtn.disabled = true;
    chatInput.value = '';
    autoGrow();
    showError('');

    appendMessage('user', text);

    // Typing indicator
    const typing = appendMessage('assistant', '<div class="typing"><span></span><span></span><span></span></div>', { raw: true });

    try {
      const resp = await fetch(API.AI.CHAT, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer ' + auth.token,
        },
        body: JSON.stringify({ message: text, reset: false }),
      });
      const data = await resp.json();
      // Remove typing indicator
      typing.remove();
      if (resp.ok && data.code === 200 && data.data && data.data.reply) {
        appendMessage('assistant', data.data.reply);
      } else {
        const msg = (data && data.msg) || ('请求失败（HTTP ' + resp.status + '）');
        appendMessage('assistant', '**[出错]** ' + msg);
        showError(msg);
      }
    } catch (e) {
      typing.remove();
      const msg = '网络错误，请稍后重试';
      appendMessage('assistant', '**[出错]** ' + msg);
      showError(msg);
    } finally {
      sending = false;
      autoGrow();
      chatInput.focus();
    }
  }

  sendBtn.addEventListener('click', sendMessage);

  // --- Suggestion chips ---
  if (suggestions) {
    suggestions.addEventListener('click', (e) => {
      const chip = e.target.closest('.chip');
      if (!chip) return;
      chatInput.value = chip.dataset.q || chip.textContent;
      autoGrow();
      sendMessage();
    });
  }

  // --- Clear ---
  clearBtn.addEventListener('click', async () => {
    if (!confirm('确定清空当前对话历史吗？')) return;
    try {
      await fetch(API.AI.CLEAR_HISTORY, {
        method: 'DELETE',
        headers: { 'Authorization': 'Bearer ' + auth.token },
      });
    } catch {}
    // Remove all messages except re-show greeting
    chatBody.innerHTML = '';
    // Re-fetch greeting
    try {
      const r = await fetch(API.AI.CONFIG, { headers: { 'Authorization': 'Bearer ' + auth.token } });
      const res = await r.json();
      if (res && res.data && res.data.greeting) {
        appendMessage('assistant', res.data.greeting);
      }
    } catch {}
    chatInput.focus();
  });

  autoGrow();
  chatInput.focus();
})();
