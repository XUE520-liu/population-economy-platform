function matchLocation(desiredName, locationsList) {
  if (!locationsList || !desiredName) return null;
  if (locationsList.includes(desiredName)) return desiredName;
  const aliasMap = {
    "United States": "United States of America",
    "USA": "United States of America",
    "Russia": "Russian Federation",
    "United Kingdom": "UK",
    "Democratic Republic of the Congo": "Congo, Dem. Rep."
  };
  if (aliasMap[desiredName] && locationsList.includes(aliasMap[desiredName])) {
    return aliasMap[desiredName];
  }
  const lowerDesired = desiredName.toLowerCase();
  return locationsList.find(loc =>
    loc.toLowerCase().includes(lowerDesired) || lowerDesired.includes(loc.toLowerCase())
  ) || null;
}

function formatNumber(num, decimals = 0) {
  if (num == null || !isFinite(num)) return '-';
  if (num >= 1e9) return (num / 1e9).toFixed(decimals) + 'B';
  if (num >= 1e6) return (num / 1e6).toFixed(decimals) + 'M';
  if (num >= 1e3) return (num / 1e3).toFixed(decimals) + 'K';
  return num.toFixed(decimals);
}

function formatLargeNumber(num) {
  if (num == null || !isFinite(num)) return '-';
  return num.toLocaleString();
}

function polyfit(x, y, degree = 2) {
  const n = x.length;
  if (n < degree + 1) return null;
  const A = [];
  for (let i = 0; i < n; i++) {
    const row = [];
    for (let d = 0; d <= degree; d++) row.push(Math.pow(x[i], d));
    A.push(row);
  }
  const AT = A[0].map((_, c) => A.map(row => row[c]));
  const ATA = Array(degree + 1).fill().map(() => Array(degree + 1).fill(0));
  const ATy = Array(degree + 1).fill(0);
  for (let i = 0; i <= degree; i++) {
    for (let k = 0; k < n; k++) {
      ATy[i] += AT[i][k] * y[k];
      for (let j = 0; j <= degree; j++) {
        ATA[i][j] += AT[i][k] * A[k][j];
      }
    }
  }
  const size = degree + 1;
  const aug = ATA.map((row, i) => [...row, ATy[i]]);
  for (let i = 0; i < size; i++) {
    let maxRow = i;
    for (let k = i + 1; k < size; k++) {
      if (Math.abs(aug[k][i]) > Math.abs(aug[maxRow][i])) maxRow = k;
    }
    [aug[i], aug[maxRow]] = [aug[maxRow], aug[i]];
    for (let k = i + 1; k < size; k++) {
      const factor = aug[k][i] / aug[i][i];
      for (let j = i; j <= size; j++) {
        aug[k][j] -= factor * aug[i][j];
      }
    }
  }
  const coeffs = Array(size).fill(0);
  for (let i = size - 1; i >= 0; i--) {
    let sum = aug[i][size];
    for (let j = i + 1; j < size; j++) sum -= aug[i][j] * coeffs[j];
    coeffs[i] = sum / aug[i][i];
  }
  if (coeffs.some(v => !isFinite(v) || Math.abs(v) > 1e12)) return null;
  return coeffs;
}

function expFit(x, y) {
  const n = x.length;
  if (n < 2) return null;
  let sumX = 0, sumY = 0, sumXY = 0, sumX2 = 0;
  for (let i = 0; i < n; i++) {
    if (y[i] <= 0) return null;
    const logY = Math.log(y[i]);
    sumX += x[i];
    sumY += logY;
    sumXY += x[i] * logY;
    sumX2 += x[i] * x[i];
  }
  const b = (n * sumXY - sumX * sumY) / (n * sumX2 - sumX * sumX);
  const a = Math.exp((sumY - b * sumX) / n);
  if (!isFinite(a) || !isFinite(b) || Math.abs(a) > 1e12 || Math.abs(b) > 10) return null;
  return { a, b };
}

function evaluateModel(predFunc, validX, validY) {
  const predY = validX.map(x => predFunc(x));
  const n = validX.length;
  if (n === 0) return null;
  let sumErr = 0, sumSqErr = 0, sumReal = 0, sumRealSq = 0;
  for (let i = 0; i < n; i++) {
    const real = validY[i], pred = predY[i];
    const err = real - pred;
    sumErr += Math.abs(err);
    sumSqErr += err * err;
    sumReal += real;
    sumRealSq += real * real;
  }
  const mae = sumErr / n;
  const mse = sumSqErr / n;
  const rmse = Math.sqrt(mse);
  const avgReal = sumReal / n;
  const ssTot = sumRealSq - n * avgReal * avgReal;
  const r2 = ssTot > 0 ? 1 - sumSqErr / ssTot : null;
  return { mae, rmse, r2, predY };
}

function findIntersection(x1, y1, x2, y2) {
  const intersections = [];
  for (let i = 0; i < x1.length - 1; i++) {
    const y1a = y1[i], y1b = y1[i + 1];
    const y2a = y2[i], y2b = y2[i + 1];
    if ((y1a - y2a) * (y1b - y2b) <= 0) {
      const t = (y2a - y1a) / ((y1b - y1a) - (y2b - y2a)) || 0;
      const x = x1[i] + t * (x1[i + 1] - x1[i]);
      const y = y1a + t * (y1b - y1a);
      intersections.push({ x: Math.round(x), y: Math.round(y) });
    }
  }
  return intersections;
}

function getColorForValue(value, min, max, colors) {
  if (value == null || !isFinite(value)) return colors[0];
  const ratio = Math.max(0, Math.min(1, (value - min) / (max - min || 1)));
  const idx = Math.floor(ratio * (colors.length - 1));
  return colors[idx];
}

const COLUMN_LABEL_MAP = {
  'Time': '年份',
  'TPopulation1July': '总人口',
  'TPopulationMale1July': '男性人口',
  'TPopulationFemale1July': '女性人口',
  'PopDensity': '人口密度',
  'PopSexRatio': '性别比',
  'MedianAgePop': '年龄中位数',
  'Births': '出生数',
  'Deaths': '死亡数',
  'CBR': '粗出生率‰',
  'CDR': '粗死亡率‰',
  'TFR': '总和生育率',
  'LEx': '预期寿命(总)',
  'LExMale': '男性预期寿命',
  'LExFemale': '女性预期寿命',
  'IMR': '婴儿死亡率',
  'Q5': '5岁以下死亡率',
  'NetMigrations': '净迁移人数'
};

function getColumnLabel(colName) {
  return COLUMN_LABEL_MAP[colName] || colName;
}

// --------------------------------------------------------------------------- //
// Shared auth state (single source of truth; pages must not redefine these)
// --------------------------------------------------------------------------- //
const AUTH_KEY = 'auth_token';
const USER_KEY = 'auth_user';
const REFRESH_KEY = 'auth_refresh_token';

function getAuth() {
  try {
    const token = localStorage.getItem(AUTH_KEY);
    const user = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
    if (!token || !user) return null;
    // access token 过期不视为未登录：统一请求层会用 refresh token 自动续期
    return { token, user };
  } catch { return null; }
}

function setAuth(tokenData, userData) {
  localStorage.setItem(AUTH_KEY, tokenData.access_token);
  if (tokenData.refresh_token) {
    localStorage.setItem(REFRESH_KEY, tokenData.refresh_token);
  }
  localStorage.setItem(USER_KEY, JSON.stringify({
    ...userData,
    expires_at: Date.now() + ((tokenData.expires_in || 0) * 1000)
  }));
  if (typeof updateAuthUI === 'function') updateAuthUI();
}

function logoutLocal() {
  localStorage.removeItem(AUTH_KEY);
  localStorage.removeItem(REFRESH_KEY);
  localStorage.removeItem(USER_KEY);
  if (typeof updateAuthUI === 'function') updateAuthUI();
}

// --------------------------------------------------------------------------- //
// 会话级缓存：多个页面共用的静态列表（如 /api/locations）避免重复请求
// --------------------------------------------------------------------------- //
const SESSION_CACHE_PREFIX = 'cache:';

function cacheGet(key) {
  try {
    const raw = sessionStorage.getItem(SESSION_CACHE_PREFIX + key);
    if (!raw) return null;
    const entry = JSON.parse(raw);
    if (!entry || !entry.exp || Date.now() > entry.exp) {
      sessionStorage.removeItem(SESSION_CACHE_PREFIX + key);
      return null;
    }
    return entry.value;
  } catch {
    return null;
  }
}

function cacheSet(key, value, ttlMs) {
  try {
    sessionStorage.setItem(SESSION_CACHE_PREFIX + key, JSON.stringify({
      exp: Date.now() + ttlMs,
      value
    }));
  } catch {
    // 隐私模式 / 存储已满：静默降级为不缓存
  }
}

const LOCATIONS_CACHE_KEY = 'locations';
const LOCATIONS_CACHE_TTL = 30 * 60 * 1000;

function getCachedLocations() {
  const list = cacheGet(LOCATIONS_CACHE_KEY);
  return Array.isArray(list) && list.length ? list : null;
}

function setCachedLocations(list) {
  if (Array.isArray(list) && list.length) {
    cacheSet(LOCATIONS_CACHE_KEY, list, LOCATIONS_CACHE_TTL);
  }
}

// --------------------------------------------------------------------------- //
// 按需加载大体积图表库（plotly ≈ 11MB 源文件）：首次调用注入脚本，后续复用同一 Promise
let _plotlyLoading = null;

function loadPlotly() {
  if (window.Plotly) return Promise.resolve(window.Plotly);
  if (_plotlyLoading) return _plotlyLoading;
  _plotlyLoading = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'js/lib/plotly.js';
    script.async = true;
    script.onload = () => resolve(window.Plotly);
    script.onerror = () => {
      _plotlyLoading = null;
      reject(new Error('图表库加载失败'));
    };
    document.head.appendChild(script);
  });
  return _plotlyLoading;
}

// --------------------------------------------------------------------------- //
// HTML 转义 / 白名单净化
// --------------------------------------------------------------------------- //
function escapeHtml(value) {
  if (value == null) return '';
  return String(value).replace(/[&<>"']/g, function (c) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
  });
}

const SANITIZE_ALLOWED_TAGS = new Set([
  'A', 'P', 'BR', 'STRONG', 'B', 'EM', 'I', 'U', 'S', 'DEL', 'CODE', 'PRE',
  'BLOCKQUOTE', 'UL', 'OL', 'LI', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6',
  'HR', 'IMG', 'SPAN', 'DIV', 'SUB', 'SUP'
]);
const SANITIZE_DROP_TAGS = new Set(['SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'FORM', 'INPUT', 'TEXTAREA', 'BUTTON', 'LINK', 'META', 'BASE']);
const SANITIZE_ALLOWED_ATTRS = { A: ['href', 'title'], IMG: ['src', 'alt', 'title'] };
const SAFE_HREF = /^(https?:\/\/|\/|#|mailto:)/i;
const SAFE_SRC = /^(https?:\/\/|\/|data:image\/)/i;

/**
 * 白名单式 HTML 净化：用于社区帖子 / 评论正文（允许简单排版，禁止脚本与事件属性）。
 */
function sanitizeHtml(html) {
  if (html == null) return '';
  const template = document.createElement('template');
  template.innerHTML = String(html);

  const walk = (parent) => {
    Array.prototype.slice.call(parent.childNodes).forEach(function (node) {
      if (node.nodeType === Node.COMMENT_NODE) {
        node.remove();
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE) return;

      walk(node);

      const tag = node.tagName;
      if (SANITIZE_DROP_TAGS.has(tag)) {
        node.remove();
        return;
      }
      if (!SANITIZE_ALLOWED_TAGS.has(tag)) {
        // 未在白名单内的标签：保留文字、丢弃标签
        const text = document.createTextNode(node.textContent || '');
        node.replaceWith(text);
        return;
      }

      const allowedAttrs = SANITIZE_ALLOWED_ATTRS[tag] || [];
      Array.prototype.slice.call(node.attributes).forEach(function (attr) {
        if (allowedAttrs.indexOf(attr.name.toLowerCase()) === -1) {
          node.removeAttribute(attr.name);
        }
      });
      if (tag === 'A') {
        const href = node.getAttribute('href') || '';
        if (!SAFE_HREF.test(href)) node.removeAttribute('href');
        node.setAttribute('rel', 'noopener noreferrer');
      }
      if (tag === 'IMG') {
        const src = node.getAttribute('src') || '';
        if (!SAFE_SRC.test(src)) node.removeAttribute('src');
      }
    });
  };

  walk(template.content);
  return template.innerHTML;
}

// --------------------------------------------------------------------------- //
// 统一请求层：JSON 编解码 + 超时 + 401 单飞续期后重试一次
// --------------------------------------------------------------------------- //
let apiRefreshPromise = null;

function apiUrl(path) {
  if (/^https?:\/\//i.test(path)) return path;
  const base = (typeof API !== 'undefined' && API.BASE) ? API.BASE : '';
  return base + path;
}

function buildApiError(result, status) {
  let msg = result.msg || `请求失败 (${status})`;
  if (status === 422 && result.detail) {
    const detail = Array.isArray(result.detail) ? result.detail : [result.detail];
    msg = detail
      .map(d => (d && d.msg) ? d.msg.replace(/^Value error,\s*/, '') : JSON.stringify(d))
      .join('; ');
  }
  const error = new Error(msg);
  error.code = result.code || status;
  error.status = status;
  error.data = result.data;
  return error;
}

/**
 * 用 refresh token 换新的 access token；并发调用只会发起一次请求。
 */
function refreshAccessToken() {
  if (apiRefreshPromise) return apiRefreshPromise;
  const refreshToken = localStorage.getItem(REFRESH_KEY);
  if (!refreshToken) return Promise.resolve(null);

  apiRefreshPromise = (async function () {
    try {
      const res = await fetch(apiUrl(API.AUTH.REFRESH_TOKEN), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken })
      });
      const result = await res.json().catch(() => ({}));
      const data = result.data !== undefined ? result.data : result;
      if (!res.ok || !data || !data.access_token) return null;

      localStorage.setItem(AUTH_KEY, data.access_token);
      try {
        const stored = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
        if (stored) {
          stored.expires_at = Date.now() + ((data.expires_in || 0) * 1000);
          localStorage.setItem(USER_KEY, JSON.stringify(stored));
        }
      } catch { /* 忽略本地缓存解析失败 */ }
      return data.access_token;
    } catch {
      return null;
    } finally {
      apiRefreshPromise = null;
    }
  })();

  return apiRefreshPromise;
}

/**
 * 统一请求入口。
 * @param {string} path 接口路径（如 API.AUTH.ME）
 * @param {object} [options]
 *   method  请求方法，默认 GET
 *   body    请求体对象（自动 JSON.stringify）
 *   headers 额外请求头
 *   auth    是否附带 token 并在 401 时续期，默认 true
 *   timeout 超时毫秒，默认 20s
 */
async function apiRequest(path, options) {
  const opts = options || {};
  const method = opts.method || 'GET';
  const body = opts.body;
  const extraHeaders = opts.headers || {};
  const useAuth = opts.auth !== false;
  const timeout = opts.timeout || 20000;

  const send = async (token) => {
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), timeout) : null;
    try {
      return await fetch(apiUrl(path), {
        method,
        headers: {
          ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
          ...(token ? { 'Authorization': 'Bearer ' + token } : {}),
          ...extraHeaders
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller ? controller.signal : undefined
      });
    } finally {
      if (timer) clearTimeout(timer);
    }
  };

  let token = useAuth ? localStorage.getItem(AUTH_KEY) : null;
  let res;
  try {
    res = await send(token);
  } catch (err) {
    if (err && err.name === 'AbortError') {
      throw Object.assign(new Error('请求超时，请稍后重试'), { code: 408 });
    }
    throw new Error('网络连接异常，请检查网络后重试');
  }

  if (res.status === 401 && useAuth) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      try {
        res = await send(newToken);
      } catch {
        throw new Error('网络连接异常，请检查网络后重试');
      }
    }
  }

  const text = await res.text();
  let result = {};
  if (text) {
    try {
      result = JSON.parse(text);
    } catch {
      result = { msg: `服务返回异常 (${res.status})` };
    }
  }

  if (!res.ok || (result.code && result.code >= 400)) {
    if (res.status === 401) logoutLocal();
    throw buildApiError(result, res.status);
  }
  return result.data !== undefined ? result.data : result;
}

// --------------------------------------------------------------------------- //
// PC 端数据资讯收藏（与小程序共用 item_type=news）
// --------------------------------------------------------------------------- //
const NEWS_FAVORITE_ITEMS = {
  'news-population-80b': { title: '全球人口正式突破 80 亿', href: 'index.html' },
  'news-india-largest': { title: '印度成为世界第一人口大国', href: 'global_comparison.html' },
  'news-china-negative': { title: '中国人口进入负增长阶段', href: 'prediction.html' },
  'news-urbanization-55': { title: '全球城市化率跨越 55%', href: 'population_density_map.html' },
  'news-user-prediction': { title: '自定义人口预测实验上线', href: 'user_prediction.html' },
  'news-community-ai': { title: '社区论坛与 AI 助手开放', href: 'community.html' }
};