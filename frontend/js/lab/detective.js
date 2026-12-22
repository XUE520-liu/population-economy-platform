
'use strict';
const CATEGORY_LABELS = {
  level: '最新水平', age: '年龄结构', age_milestone: '老龄化里程碑',
  age_ranking: '省际对比', contraction: '人口收缩',
  contraction_overview: '收缩概览', national: '全国拐点',
  change: '长期变化', extreme: '省际极值'
};

let health = null;
let busy = false;

const chatLog = document.getElementById('chatLog');
const input = document.getElementById('question');
const sendBtn = document.getElementById('sendBtn');
const errBox = document.getElementById('errBox');

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function addMessage(role, text, facts) {
  const msg = el('div', 'msg ' + role);
  msg.appendChild(el('div', 'avatar', role === 'user' ? '🙋' : '🔍'));
  const body = el('div', 'bubble-wrap');
  body.appendChild(el('div', 'bubble', text));
  if (facts && facts.length) {
    const ev = el('div', 'evidence');
    ev.appendChild(el('div', 'evidence-title', '数据依据（来自实验室已核实数据）'));
    const chips = el('div', 'chips');
    facts.forEach(f => {
      const who = f.province_name || '全国';
      const cat = CATEGORY_LABELS[f.category] || '数据';
      chips.appendChild(el('span', 'fact-chip',
        `${who} · ${f.year || ''} · ${cat}`));
    });
    ev.appendChild(chips);
    body.appendChild(ev);
  }
  msg.appendChild(body);
  chatLog.appendChild(msg);
  chatLog.scrollTop = chatLog.scrollHeight;
  return msg;
}

function addSuggestions(list) {
  const msg = addMessage('detective',
    '你好，我是数据侦探。我只依据实验室数据库里 2000 年以来的省级人口与经济数据作答，' +
    '每条回答都会附上证据。可以这样问我：');
  const wrap = msg.querySelector('.bubble-wrap');
  const chips = el('div', 'chips');
  chips.style.marginTop = '0.55rem';
  list.forEach(q => {
    const c = el('span', 'chip', q);
    c.onclick = () => { input.value = q; ask(q); };
    chips.appendChild(c);
  });
  wrap.appendChild(chips);
}

function showTyping() {
  const msg = el('div', 'msg detective');
  msg.id = 'typingMsg';
  msg.appendChild(el('div', 'avatar', '🔍'));
  const t = el('div', 'typing');
  t.appendChild(el('span')); t.appendChild(el('span')); t.appendChild(el('span'));
  msg.appendChild(t);
  chatLog.appendChild(msg);
  chatLog.scrollTop = chatLog.scrollHeight;
}
function removeTyping() {
  const t = document.getElementById('typingMsg');
  if (t) t.remove();
}

async function ask(question) {
  question = (question || '').trim();
  if (!question || busy) return;
  if (!health || !health.ai_configured) {
    labShowError(errBox, new Error('侦探的 AI 能力未开启，暂时只能展示数据依据，无法生成回答'));
    return;
  }
  labClearError(errBox);
  addMessage('user', question);
  input.value = '';
  autoGrow();
  busy = true; sendBtn.disabled = true;
  showTyping();
  try {
    const data = await labPost(getUrl('LAB', 'DETECTIVE_ASK'), { question });
    removeTyping();
    addMessage('detective', data.answer, data.facts);
    if (data.mode === 'keyword') {
      labShowError(errBox, new Error(health.offline_note || ''));
    }
  } catch (err) {
    removeTyping();
    addMessage('error', '侦探这次没能完成调查：' + (err.message || '未知错误') +
      '，可以换个问法或稍后再试。');
  } finally {
    busy = false; sendBtn.disabled = false;
    input.focus();
  }
}

function autoGrow() {
  input.style.height = 'auto';
  input.style.height = Math.min(input.scrollHeight, 110) + 'px';
}

sendBtn.onclick = () => ask(input.value);
input.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    ask(input.value);
  }
});
input.addEventListener('input', autoGrow);

(async function init() {
  try {
    health = await labGet(getUrl('LAB', 'DETECTIVE_HEALTH'));
    document.getElementById('scopeNote').textContent = health.scope_note;
    document.getElementById('disclaimerNote').textContent = health.disclaimer;
    const badges = document.getElementById('modeBadges');
    badges.appendChild(el('span', 'badge ' +
      (health.mode === 'vector' ? 'badge-vector' : 'badge-keyword'),
      health.mode === 'vector' ? '🧠 语义检索' : '📇 本地检索'));
    badges.appendChild(el('span', 'badge badge-count',
      `${health.n_facts} 条已核实数据`));
    if (!health.ai_configured) {
      const off = document.getElementById('offlineNote');
      off.style.display = 'block';
      off.textContent = '侦探的 AI 问答能力当前未配置，提问入口暂时关闭；其他实验室页面不受影响。';
      input.disabled = true; sendBtn.disabled = true;
      addMessage('detective', '侦探当前处于离线状态，只能看档案、不能作答，等配置完成后再来找我吧。');
    } else {
      addSuggestions(health.suggestions || []);
      input.focus();
    }
  } catch (err) {
    labShowError(errBox, err);
    document.getElementById('scopeNote').textContent = '侦探档案加载失败，请刷新页面重试。';
  }
})();
