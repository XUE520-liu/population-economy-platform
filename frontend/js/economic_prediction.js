// ==================== economic_prediction.js —— 经济指标查询页面 ====================

// ---------- 通用状态栏 ----------
function showStatus(barId, type, message) {
    const bar = document.getElementById(barId);
    if (!bar) return;
    bar.textContent = message;
    bar.className = `status-bar ${type}`;
    if (type === 'success') {
        setTimeout(() => { bar.style.display = 'none'; }, 5000);
    }
}

// ==================== API 请求封装 ====================
async function apiGet(path) {
    try {
        const res = await axios.get(`${API.BASE}${path}`);
        return res.data;
    } catch (err) {
        const detail = err.response?.data?.detail || err.message;
        throw new Error(detail);
    }
}

async function apiPost(path, body) {
    try {
        const res = await axios.post(`${API.BASE}${path}`, body);
        return res.data;
    } catch (err) {
        const detail = err.response?.data?.detail || err.message;
        throw new Error(detail);
    }
}

async function fetchCountries() {
    return apiGet('/api/countries');
}

async function fetchIndicators(location, startYear, endYear) {
    return apiGet(`/api/economy/country-indicators?country=${location}&start_year=${startYear}&end_year=${endYear}`);
}

async function trainModelAPI(location, trainStart, trainEnd) {
    return apiPost(`/api/train?location=${location}&train_start=${trainStart}&train_end=${trainEnd}`);
}

async function predictPopulationAPI(location, trainStart, trainEnd, predictionYears) {
    return apiPost('/api/predict', {
        location,
        train_start: trainStart,
        train_end: trainEnd,
        prediction_years: predictionYears
    });
}

async function fetchSHAP(location) {
    return apiGet(`/api/shap?location=${location}`);
}

// ==================== 图表渲染 ====================
// 人口趋势图
function renderPopulationChart(divId, data) {
    const traceHist = {
        x: data.historical.years,
        y: data.historical.population,
        type: 'scatter',
        mode: 'lines',
        name: '历史人口',
        line: { color: '#2563eb', width: 2.5 }
    };
    const traceFore = {
        x: data.forecast.years,
        y: data.forecast.population,
        type: 'scatter',
        mode: 'lines+markers',
        name: '预测人口',
        line: { color: '#dc2626', dash: 'dash', width: 2.5 },
        marker: { size: 6, color: '#dc2626' }
    };
    const layout = {
        title: `${data.location} 人口趋势`,
        xaxis: { title: '年份', dtick: 5 },
        yaxis: { title: '人口', tickformat: ',.0f' },
        legend: { orientation: 'h', y: 1.12 },
        hovermode: 'x unified'
    };
    Plotly.newPlot(divId, [traceHist, traceFore], layout, { responsive: true });
}

// 指标表格
function renderMetrics(divId, modelInfo) {
    const m = modelInfo.metrics;
    const r2Class = m.r2 >= 0.9 ? 'r2-good' : (m.r2 >= 0.7 ? 'r2-ok' : '');
    const html = `
        <table class="metrics-table">
            <tr><th>指标</th><th>值</th></tr>
            <tr><td>模型类型</td><td><strong>${modelInfo.model_name}</strong></td></tr>
            <tr><td>R²</td><td class="${r2Class}">${m.r2.toFixed(4)}</td></tr>
            <tr><td>MAE</td><td>${m.mae.toLocaleString()}</td></tr>
            <tr><td>RMSE</td><td>${m.rmse.toLocaleString()}</td></tr>
            <tr><td>训练截止年</td><td>${modelInfo.last_year}</td></tr>
        </table>
    `;
    document.getElementById(divId).innerHTML = html;
}

// 特征重要性
function renderImportance(divId, featureImportance) {
    if (!featureImportance || featureImportance.length === 0) return;
    const sorted = [...featureImportance].sort((a, b) => b.importance - a.importance);
    const trace = {
        x: sorted.map(f => f.importance),
        y: sorted.map(f => f.feature),
        type: 'bar',
        orientation: 'h',
        marker: { color: sorted.map((_, i) => `rgba(37, 99, 235, ${1 - i * 0.05})`) }
    };
    const layout = {
        title: '特征重要性',
        margin: { l: 160, r: 20 },
        xaxis: { title: '重要性' }
    };
    Plotly.newPlot(divId, [trace], layout, { responsive: true });
}

// SHAP 贡献
function renderSHAP(divId, data) {
    const sorted = [...data.shap_contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
    const labels = sorted.map(c => c.feature);
    const values = sorted.map(c => c.contribution);
    const colors = values.map(v => v >= 0 ? '#16a34a' : '#dc2626');
    const trace = {
        x: values,
        y: labels,
        type: 'bar',
        orientation: 'h',
        marker: { color: colors }
    };
    const layout = {
        title: `SHAP 因子贡献 (预测值: ${data.prediction.toLocaleString()})`,
        margin: { l: 160, r: 20 },
        xaxis: { title: 'SHAP 贡献值' }
    };
    Plotly.newPlot(divId, [trace], layout, { responsive: true });
}

// 经济指标趋势图
function renderEconTrend(divId, data) {
    const keyIndicators = ['population', 'GDP_per_capita_current_USD', 'GDP_growth_pct',
        'birth_rate', 'death_rate', 'life_expectancy'];
    const colors = ['#2563eb', '#16a34a', '#dc2626', '#ca8a04', '#9333ea', '#0891b2'];
    const traces = [];
    keyIndicators.forEach((key, i) => {
        if (data.columns[key]) {
            traces.push({
                x: data.years,
                y: data.columns[key],
                type: 'scatter',
                mode: 'lines+markers',
                name: key,
                line: { color: colors[i % colors.length], width: 2 },
                yaxis: i >= 2 ? 'y2' : 'y'
            });
        }
    });
    const layout = {
        title: `${data.location} 经济与人口指标`,
        xaxis: { title: '年份' },
        yaxis: { title: '数值' },
        yaxis2: { title: '比率 (%)', overlaying: 'y', side: 'right' },
        legend: { orientation: 'h', y: 1.15 },
        hovermode: 'x unified'
    };
    Plotly.newPlot(divId, traces, layout, { responsive: true });
}

// 经济详细指标表格
function renderEconDetail(divId, data) {
    const keyIndicators = ['population', 'GDP_per_capita_current_USD', 'GDP_growth_pct',
        'birth_rate', 'death_rate', 'life_expectancy'];
    let html = '<table class="metrics-table"><tr><th>指标</th><th>最新值</th><th>均值</th><th>趋势</th></tr>';
    keyIndicators.forEach(key => {
        if (data.columns[key]) {
            const vals = data.columns[key];
            const latest = vals[vals.length - 1];
            const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
            const trend = latest > vals[0] ? '📈 上升' : '📉 下降';
            html += `<tr>
                <td>${key}</td>
                <td><strong>${latest?.toLocaleString() ?? 'N/A'}</strong></td>
                <td>${avg?.toLocaleString() ?? 'N/A'}</td>
                <td>${trend}</td>
            </tr>`;
        }
    });
    html += '</table>';
    document.getElementById(divId).innerHTML = html;
}

// ==================== 页面逻辑 ====================
document.addEventListener('DOMContentLoaded', () => {
    // 判断当前页面类型
    const isPopulationPage = !!document.getElementById('locationSelect');
    const isEconomicPage = !!document.getElementById('econLocationSelect');

    // ----- 人口预测页面初始化 -----
    if (isPopulationPage) {
        const locationSelect = document.getElementById('locationSelect');
        const trainStartInput = document.getElementById('trainStart');
        const trainEndInput = document.getElementById('trainEnd');
        const predictYearsInput = document.getElementById('predictYears');
        const trainBtn = document.getElementById('trainBtn');
        const predictBtn = document.getElementById('predictBtn');
        const statusBar = document.getElementById('statusBar');

        async function initCountries() {
            try {
                const countries = await fetchCountries();
                locationSelect.innerHTML = '';
                countries.forEach(c => {
                    const opt = document.createElement('option');
                    opt.value = c.iso_code;
                    opt.textContent = `${c.country_name} (${c.iso_code})`;
                    if (c.iso_code === 'CHN') opt.selected = true;
                    locationSelect.appendChild(opt);
                });
            } catch (err) {
                showStatus('statusBar', 'error', `❌ 加载国家失败: ${err.message}`);
            }
        }

        trainBtn.addEventListener('click', async () => {
            const loc = locationSelect.value;
            const start = parseInt(trainStartInput.value);
            const end = parseInt(trainEndInput.value);
            showStatus('statusBar', 'info', `⏳ 正在训练 ${loc} 的模型...`);
            trainBtn.disabled = true;
            try {
                const result = await trainModelAPI(loc, start, end);
                showStatus('statusBar', 'success', `✅ 训练完成！模型: ${result.model}, R²=${result.r2.toFixed(4)}`);
            } catch (err) {
                showStatus('statusBar', 'error', `❌ 训练失败: ${err.message}`);
            } finally {
                trainBtn.disabled = false;
            }
        });

        predictBtn.addEventListener('click', async () => {
            const loc = locationSelect.value;
            const start = parseInt(trainStartInput.value);
            const end = parseInt(trainEndInput.value);
            const years = parseInt(predictYearsInput.value);
            showStatus('statusBar', 'info', `⏳ 预测中...`);
            predictBtn.disabled = true;
            try {
                const data = await predictPopulationAPI(loc, start, end, years);
                renderPopulationChart('plotPopulation', data);
                renderMetrics('metricsContent', data.model_info);
                renderImportance('plotImportance', data.model_info.metrics.feature_importance);
                showStatus('statusBar', 'success', `✅ 预测完成！R²=${data.model_info.metrics.r2.toFixed(4)}`);

                // 尝试获取 SHAP
                try {
                    const shapData = await fetchSHAP(loc);
                    renderSHAP('plotSHAP', shapData);
                } catch (shapErr) {
                    document.getElementById('plotSHAP').innerHTML = `<p class="placeholder">${shapErr.message}</p>`;
                }
            } catch (err) {
                showStatus('statusBar', 'error', `❌ 预测失败: ${err.message}`);
            } finally {
                predictBtn.disabled = false;
            }
        });

        initCountries();
    }

    // ----- 经济指标页面初始化 -----
    if (isEconomicPage) {
        const econLocationSelect = document.getElementById('econLocationSelect');
        const econStartYear = document.getElementById('econStartYear');
        const econEndYear = document.getElementById('econEndYear');
        const econQueryBtn = document.getElementById('econQueryBtn');

        async function initEconCountries() {
            try {
                const countries = await fetchCountries();
                econLocationSelect.innerHTML = '';
                countries.forEach(c => {
                    const opt = document.createElement('option');
                    opt.value = c.iso_code;
                    opt.textContent = `${c.country_name} (${c.iso_code})`;
                    if (c.iso_code === 'CHN') opt.selected = true;
                    econLocationSelect.appendChild(opt);
                });
            } catch (err) {
                console.error('加载国家失败:', err);
            }
        }

        econQueryBtn.addEventListener('click', async () => {
            const loc = econLocationSelect.value;
            const start = parseInt(econStartYear.value);
            const end = parseInt(econEndYear.value);
            try {
                const data = await fetchIndicators(loc, start, end);
                renderEconTrend('plotEconOverview', data);
                renderEconDetail('econDetailContent', data);
            } catch (err) {
                document.getElementById('econDetailContent').innerHTML = `<p class="placeholder">❌ ${err.message}</p>`;
            }
        });

        initEconCountries();
    }
});