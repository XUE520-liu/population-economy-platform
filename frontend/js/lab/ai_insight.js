
'use strict';
const loading = document.getElementById('loadingOverlay');
const revealErr = document.getElementById('revealErr');

let provinces = [];
let indMeta = {};
let targetKeys = [];
const driverChart = labInitChart(document.getElementById('driverChart'));
const globalChart = labInitChart(document.getElementById('globalChart'));

function featureUnit(feature, targetKey) {
  if (feature === 'year_norm') return '';
  if (feature.startsWith(targetKey + '_')) {
    return (indMeta[targetKey] || {}).unit || '';
  }
  const base = Object.keys(indMeta).find(k => feature.startsWith(k + '_') || feature === k);
  return base ? (indMeta[base].unit || '') : '';
}

/* ------------------------------ init ------------------------------ */
(async function init() {
  loading.style.display = 'flex';
  try {
    const [provList, indData] = await Promise.all([
      labGetProvinces(), labGetIndicators()
    ]);
    provinces = provList;
    (indData.indicators || []).forEach(i => { indMeta[i.key] = i; });
    targetKeys = Object.keys(indMeta);

    labFillSelect(document.getElementById('provinceSelect'),
      provinces.map(p => ({ value: p.code, label: p.name })), null);
    document.getElementById('provinceSelect').value = '440000';
    labFillSelect(document.getElementById('targetSelect'),
      targetKeys.map(k => ({ value: k, label: indMeta[k].label })), null);
    document.getElementById('targetSelect').value = 'pop_total';

    document.getElementById('causalBox').appendChild(
      labDisclaimerBanner(LAB_DISCLAIMER_CAUSAL));
    document.getElementById('causalBox2').appendChild(
      labDisclaimerBanner(LAB_DISCLAIMER_CAUSAL));

    await loadGlobal(document.getElementById('targetSelect').value);
  } catch (err) {
    labShowError(revealErr, err);
  } finally {
    loading.style.display = 'none';
  }
})();

document.getElementById('targetSelect').addEventListener('change', (e) => {
  loadGlobal(e.target.value).catch(() => {});
});
document.getElementById('revealBtn').addEventListener('click', reveal);

/* --------------------------- province drivers --------------------------- */
async function reveal() {
  labClearError(revealErr);
  loading.style.display = 'flex';
  try {
    const province = document.getElementById('provinceSelect').value;
    const target = document.getElementById('targetSelect').value;
    const data = await labPost(getUrl('LAB', 'EXPLAIN_PROVINCE'),
      { province: province, target: target, top_n: 8 });
    renderDrivers(data, target);
  } catch (err) {
    labShowError(revealErr, err);
  } finally {
    loading.style.display = 'none';
  }
}

function renderDrivers(data, target) {
  const meta = indMeta[target] || {};
  const prov = provinces.find(p => p.code === data.province_code);
  document.getElementById('provTitle').textContent =
    (prov ? prov.name : data.province_code) + '·';
  document.getElementById('baseBox').innerHTML =
    '解读对象：<b>' + (prov ? prov.name : data.province_code) + '</b>　·　目标：<b>' +
    (meta.label || target) + '</b>　·　数据年份：<b>' + data.year + ' 年</b><br/>' +
    '全国平均基准值：<b>' + labFmt(data.base_value, meta.unit) + '</b>' +
    '　—— 下述各特征把该省的预测从基准推高或压低。';

  driverChart.setOption(labBarOption({
    items: data.drivers.map(d => ({
      label: d.label, value: d.contribution,
      valueLabel: labFmt(d.feature_value, featureUnit(d.feature, target))
    })),
    valueCaption: '贡献度'
  }), true);

  document.getElementById('driverTableBody').innerHTML = data.drivers.map(d => {
    const cls = d.contribution >= 0 ? 'pos' : 'neg';
    const sign = d.contribution >= 0 ? '+' : '';
    return '<tr><td>' + d.label + '</td><td>' +
      labFmt(d.feature_value, featureUnit(d.feature, target)) +
      '</td><td class="' + cls + '">' + sign +
      d.contribution.toLocaleString('zh-CN', { maximumFractionDigits: 2 }) +
      '</td></tr>';
  }).join('');
  document.getElementById('resultCard').style.display = 'block';
  driverChart.resize();
}

/* ---------------------------- global importance ---------------------------- */
async function loadGlobal(target) {
  const data = await labGet(getUrl('LAB', 'EXPLAIN_GLOBAL') + '?target=' + target);
  const meta = indMeta[target] || {};
  globalChart.setOption(labBarOption({
    items: data.importance.map(d => ({ label: d.label, value: d.importance })),
    valueCaption: '平均 |SHAP|'
  }), true);
  document.getElementById('globalNote').textContent =
    '基于 ' + data.n_samples + ' 个省-年样本的全局平均（目标：' +
    (meta.label || target) + '），数值越大表示模型越依赖该特征。';
  globalChart.resize();
}
