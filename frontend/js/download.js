/**
 * 下载工具模块
 * - 下载图表为图片 (PNG)
 * - 下载图表 + 筛选数据为 PDF
 * - 需要登录，所有下载操作都会在后端备案记录
 *
 * 依赖：js/config.js (API.DOWNLOAD.*)，localStorage 中的 auth_token
 *
 * 使用方式：
 *   1. 在页面引入 <script src="js/download.js"></script>
 *   2. 调用 DownloadUtil.downloadChartImage(echartInstance, {...})
 *   3. 调用 DownloadUtil.downloadAsPDF({images:[...], table:{...}, ...})
 *   4. 或使用 DownloadUtil.createButtons(container, getChartFn, opts) 快速创建按钮组
 */
var DownloadUtil = (function () {
  'use strict';

  var USER_KEY = 'auth_user';

  /* ---------------- 认证辅助 ---------------- */
  function getAuthToken() {
    try {
      var token = localStorage.getItem(AUTH_KEY);
      var user = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
      if (!token || !user) return null;
      if (user.expires_at && Date.now() > user.expires_at) return null;
      return token;
    } catch (e) { return null; }
  }

  function isLoggedIn() {
    return !!getAuthToken();
  }

  function getCurrentUser() {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
    } catch (e) { return null; }
  }

  function requireLogin() {
    if (isLoggedIn()) return true;
    alert('请先登录后再进行下载操作');
    // 跳转到登录页
    window.location.href = 'login.html?redirect=' + encodeURIComponent(window.location.pathname);
    return false;
  }

  /* ---------------- 获取图表 base64 ---------------- */
  function chartToBase64(chart, opts) {
    opts = opts || {};
    if (!chart) return null;
    try {
      // ECharts: getDataURL
      if (typeof chart.getDataURL === 'function') {
        return chart.getDataURL({
          type: 'png',
          pixelRatio: opts.pixelRatio || 2,
          backgroundColor: opts.backgroundColor || '#ffffff'
        });
      }
      // Plotly: use toImage (async — not supported here, use downloadChartImageAsync)
      return null;
    } catch (e) {
      console.error('[DownloadUtil] chartToBase64 error:', e);
      return null;
    }
  }

  /**
   * 异步获取图表 base64 (支持 Plotly)
   * @param {Object} chart - ECharts instance or {plotly: true, gd: domElement}
   */
  function chartToBase64Async(chart, opts) {
    opts = opts || {};
    return new Promise(function (resolve, reject) {
      try {
        if (chart && typeof chart.getDataURL === 'function') {
          // ECharts
          resolve(chart.getDataURL({
            type: 'png',
            pixelRatio: opts.pixelRatio || 2,
            backgroundColor: opts.backgroundColor || '#ffffff'
          }));
        } else if (chart && chart.plotly === true && chart.gd) {
          // Plotly
          if (window.Plotly) {
            Plotly.toImage(chart.gd, { format: 'png', width: 1200, height: 600, scale: 2 })
              .then(function (url) { resolve(url); })
              .catch(reject);
          } else {
            reject(new Error('Plotly not loaded'));
          }
        } else {
          reject(new Error('Unsupported chart type'));
        }
      } catch (e) { reject(e); }
    });
  }

  /* ---------------- 通用 POST 下载 ---------------- */
  function postAndDownload(url, body, fallbackFilename) {
    return fetch(API.BASE + url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + getAuthToken()
      },
      body: JSON.stringify(body)
    }).then(function (resp) {
      if (!resp.ok) {
        // Try to read error message
        return resp.json().then(function (err) {
          throw new Error(err.msg || err.detail || ('下载失败 (' + resp.status + ')'));
        }).catch(function () {
          throw new Error('下载失败 (' + resp.status + ')');
        });
      }
      return resp.blob();
    }).then(function (blob) {
      // Trigger browser download
      var filename = fallbackFilename;
      var cd = blob.type;
      var url2 = window.URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url2;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(function () { window.URL.revokeObjectURL(url2); }, 1000);
      return true;
    });
  }

  /* ---------------- 公开 API ---------------- */

  /**
   * 下载图表为图片 (支持 ECharts 和 Plotly)
   * @param {Object} chart - ECharts 实例 或 {plotly:true, gd: domEl}
   * @param {Object} opts - {filename, pageSource, description, pixelRatio, backgroundColor}
   */
  function downloadChartImage(chart, opts) {
    opts = opts || {};
    if (!requireLogin()) return Promise.reject(new Error('未登录'));
    if (!chart) return Promise.reject(new Error('图表未初始化'));

    return chartToBase64Async(chart, opts).then(function (b64) {
      if (!b64) throw new Error('无法获取图表图片数据');

      var filename = opts.filename || 'chart.png';
      if (filename.indexOf('.') === -1) filename += '.png';

      return postAndDownload(API.DOWNLOAD.IMAGE, {
        image_base64: b64,
        filename: filename,
        page_source: opts.pageSource || document.title,
        description: opts.description || ''
      }, filename);
    });
  }

  /**
   * 下载为 PDF (图表 + 可选数据表)
   * @param {Object} opts - {
   *   title, filename, pageSource, description,
   *   charts: [echartInstance1, echartInstance2, ...],  // ECharts 实例数组
   *   chartElements: [{plotly:true, gd: domEl}, ...],   // Plotly 图表
   *   table: {headers:[...], rows:[[...], ...]},         // 可选筛选数据
   *   onProgress: function(msg)                          // 可选进度回调
   * }
   */
  function downloadAsPDF(opts) {
    opts = opts || {};
    if (!requireLogin()) return Promise.reject(new Error('未登录'));

    var onProgress = opts.onProgress || function () {};
    onProgress('正在采集图表数据...');

    var imagePromises = [];

    // Collect ECharts images
    if (opts.charts && opts.charts.length) {
      opts.charts.forEach(function (c) {
        if (c) imagePromises.push(chartToBase64Async(c));
      });
    }

    // Collect Plotly images
    if (opts.chartElements && opts.chartElements.length) {
      opts.chartElements.forEach(function (c) {
        if (c) imagePromises.push(chartToBase64Async(c));
      });
    }

    return Promise.all(imagePromises).then(function (images) {
      onProgress('正在生成 PDF 报告...');

      var filename = opts.filename || 'report.pdf';
      if (filename.indexOf('.') === -1) filename += '.pdf';

      var body = {
        title: opts.title || '数据报告',
        filename: filename,
        page_source: opts.pageSource || document.title,
        description: opts.description || '',
        images: images,
        table: opts.table || null
      };

      return postAndDownload(API.DOWNLOAD.PDF, body, filename);
    });
  }

  /* ---------------- 按钮创建工具 ---------------- */
  /**
   * 在容器中创建下载按钮组 (支持 ECharts 和 Plotly)
   * @param {HTMLElement} container - 按钮容器
   * @param {Function} getChartFn - 返回图表实例的函数
   *        - ECharts: 返回 echartInstance 或数组
   *        - Plotly:  返回 {plotly:true, gd: domEl} 或数组
   * @param {Object} opts - {pageSource, chartType, getImageName, getPDFName, getTableFn, getTitleFn, getDescription}
   *        chartType: 'echarts' (默认) 或 'plotly'
   */
  function createButtons(container, getChartFn, opts) {
    opts = opts || {};
    if (!container) return;

    var wrapper = document.createElement('div');
    wrapper.className = 'dl-btn-group';
    wrapper.style.cssText = 'display:inline-flex; gap:0.5rem; margin-left:0.8rem;';

    // 下载图片按钮
    var imgBtn = document.createElement('button');
    imgBtn.className = 'dl-btn-img';
    imgBtn.style.cssText = 'padding:0.45rem 0.9rem; font-size:0.82rem; background:#6c5ce7; color:#fff; border:none; border-radius:8px; cursor:pointer; display:inline-flex; align-items:center; gap:0.3rem; transition:all 0.15s;';
    imgBtn.innerHTML = '<span>🖼️</span> 下载图片';
    imgBtn.title = '下载当前图表为 PNG 图片';
    imgBtn.onmouseenter = function () { imgBtn.style.background = '#5b4cdb'; };
    imgBtn.onmouseleave = function () { imgBtn.style.background = '#6c5ce7'; };
    imgBtn.onclick = function () {
      var chart = getChartFn();
      if (!chart) { alert('请先生成图表'); return; }
      var first = Array.isArray(chart) ? chart[0] : chart;
      var name = (opts.getImageName ? opts.getImageName() : 'chart') + '.png';

      imgBtn.disabled = true;
      imgBtn.innerHTML = '<span>⏳</span> 下载中...';

      downloadChartImage(first, {
        filename: name,
        pageSource: opts.pageSource || document.title,
        description: opts.getDescription ? opts.getDescription() : ''
      }).then(function () {
        imgBtn.disabled = false;
        imgBtn.innerHTML = '<span>🖼️</span> 下载图片';
      }).catch(function (err) {
        imgBtn.disabled = false;
        imgBtn.innerHTML = '<span>🖼️</span> 下载图片';
        if (err.message !== '未登录') alert('下载失败: ' + err.message);
      });
    };

    // 下载 PDF 按钮
    var pdfBtn = document.createElement('button');
    pdfBtn.className = 'dl-btn-pdf';
    pdfBtn.style.cssText = 'padding:0.45rem 0.9rem; font-size:0.82rem; background:#0984e3; color:#fff; border:none; border-radius:8px; cursor:pointer; display:inline-flex; align-items:center; gap:0.3rem; transition:all 0.15s;';
    pdfBtn.innerHTML = '<span>📄</span> 下载PDF';
    pdfBtn.title = '下载图表和筛选数据为 PDF 报告';
    pdfBtn.onmouseenter = function () { pdfBtn.style.background = '#0769b5'; };
    pdfBtn.onmouseleave = function () { pdfBtn.style.background = '#0984e3'; };
    pdfBtn.onclick = function () {
      var chart = getChartFn();
      if (!chart) { alert('请先生成图表'); return; }
      var charts = Array.isArray(chart) ? chart : [chart];
      var tableFn = opts.getTableFn || function () { return null; };

      pdfBtn.disabled = true;
      pdfBtn.innerHTML = '<span>⏳</span> 生成中...';

      downloadAsPDF({
        title: opts.getTitleFn ? opts.getTitleFn() : (document.title.replace(/^[^\s]+\s/, '') || '数据报告'),
        filename: (opts.getPDFName ? opts.getPDFName() : 'report') + '.pdf',
        pageSource: opts.pageSource || document.title,
        description: opts.getDescription ? opts.getDescription() : '',
        charts: opts.chartType === 'plotly' ? null : charts,
        chartElements: opts.chartType === 'plotly' ? charts : null,
        table: tableFn()
      }).then(function () {
        pdfBtn.disabled = false;
        pdfBtn.innerHTML = '<span>📄</span> 下载PDF';
      }).catch(function (err) {
        pdfBtn.disabled = false;
        pdfBtn.innerHTML = '<span>📄</span> 下载PDF';
        if (err.message !== '未登录') alert('下载失败: ' + err.message);
      });
    };

    wrapper.appendChild(imgBtn);
    wrapper.appendChild(pdfBtn);
    container.appendChild(wrapper);

    return wrapper;
  }

  return {
    isLoggedIn: isLoggedIn,
    getAuthToken: getAuthToken,
    getCurrentUser: getCurrentUser,
    downloadChartImage: downloadChartImage,
    downloadAsPDF: downloadAsPDF,
    chartToBase64Async: chartToBase64Async,
    createButtons: createButtons
  };
})();
