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

function getAuth() {
  try {
    const token = localStorage.getItem(AUTH_KEY);
    const user = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
    if (!token || !user) return null;
    if (user.expires_at && Date.now() > user.expires_at) {
      logoutLocal();
      return null;
    }
    return { token, user };
  } catch { return null; }
}

function setAuth(tokenData, userData) {
  localStorage.setItem(AUTH_KEY, tokenData.access_token);
  localStorage.setItem(USER_KEY, JSON.stringify({
    ...userData,
    expires_at: Date.now() + (tokenData.expires_in * 1000)
  }));
  if (typeof updateAuthUI === 'function') updateAuthUI();
}

function logoutLocal() {
  localStorage.removeItem(AUTH_KEY);
  localStorage.removeItem(USER_KEY);
  if (typeof updateAuthUI === 'function') updateAuthUI();
}