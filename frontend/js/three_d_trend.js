/* three_d_trend.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
        (function() {
            const API_URL = getThreeDUrl();
            let allData = {};
            let allCountryCodes = [];      // 全部国家代码（原始顺序）
            let currentCountry = null;
            const chartDom = document.getElementById('chart');
            const myChart = echarts.init(chartDom, 'dark');
            const countrySelect = document.getElementById('countrySelect');
            const countrySearch = document.getElementById('countrySearch');
            const degreeSelect = document.getElementById('degreeSelect');
            const forecastYearsSelect = document.getElementById('forecastYearsSelect');
            const fitToggle = document.getElementById('fitToggle');
            const autoRotateToggle = document.getElementById('autoRotateToggle');
            const forecastBody = document.getElementById('forecastBody');
            const tablePanel = document.getElementById('tablePanel');
            const tableTitle = document.getElementById('tableTitle');
            const collapseBtn = document.getElementById('collapseBtn');
            const legendPanel = document.getElementById('legendPanel');
            const equationPanel = document.getElementById('equationPanel');
            const eqGDP = document.getElementById('eqGDP');
            const eqPop = document.getElementById('eqPop');
            const r2GDP = document.getElementById('r2GDP');
            const r2Pop = document.getElementById('r2Pop');
            const overlay = document.getElementById('overlay');
            const popup = document.getElementById('detailPopup');
            const loadingOverlay = document.getElementById('loadingOverlay');

            // ========== 拟合工具（复用 utils.js 的 polyfit，年份归一化保证数值稳定） ==========
            // polyfit / 已在 utils.js 中实现（高斯消元 + 部分主元），此处直接复用。
            // 原始年份（如 1960~2023）会让 Vandermonde 矩阵病态，先归一化到 [-1,1]。

            // 计算决定系数 R²
            function calcR2(actual, predicted) {
                const n = actual.length;
                if (n === 0) return null;
                const mean = actual.reduce((a, b) => a + b, 0) / n;
                let ssRes = 0, ssTot = 0;
                for (let i = 0; i < n; i++) {
                    ssRes += Math.pow(actual[i] - predicted[i], 2);
                    ssTot += Math.pow(actual[i] - mean, 2);
                }
                return ssTot > 0 ? 1 - ssRes / ssTot : null;
            }

            // 把归一化空间下的系数展开为原始年份 x 的系数，便于以人类可读形式展示方程
            // y = Σ aᵢ·tⁱ，t = (x - c) / s  =>  y = Σ bᵢ·xⁱ
            function expandNormCoeffs(normCoeffs, c, s) {
                const d = normCoeffs.length - 1;
                // bPoly[i] = aᵢ / sⁱ ，作为 (x-c)ⁱ 的系数
                const bPoly = normCoeffs.map((a, i) => a / Math.pow(s, i));
                let result = new Array(d + 1).fill(0);   // result[k] = xᵏ 的系数
                let shift = [1];                          // (x-c)⁰ = 1
                for (let i = 0; i <= d; i++) {
                    for (let j = 0; j < shift.length; j++) result[j] += bPoly[i] * shift[j];
                    // shift *= (x - c)
                    const next = new Array(shift.length + 1).fill(0);
                    for (let j = 0; j < shift.length; j++) {
                        next[j + 1] += shift[j];          // * x
                        next[j]     += shift[j] * (-c);   // * (-c)
                    }
                    shift = next;
                }
                return result;
            }

            // 在归一化空间下预测
            function predictNorm(normCoeffs, year, c, s) {
                const t = (year - c) / s;
                return normCoeffs.reduce((sum, co, i) => sum + co * Math.pow(t, i), 0);
            }

            // 生成拟合曲线 + 预测点 + 系数 + R²
            function getFitCurves(records, degree, numHistory, forecastYears) {
                const empty = { history: [], forecast: [], coeffsGDP: null, coeffsPop: null, r2GDP: null, r2Pop: null };
                if (records.length <= degree) return empty;
                const years = records.map(r => r.Year);
                const gdps = records.map(r => r.GDP);
                const pops = records.map(r => r.Population);
                const yearMin = Math.min(...years);
                const yearMax = Math.max(...years);
                const c = (yearMin + yearMax) / 2;
                const s = (yearMax - yearMin) / 2 || 1;
                const xNorm = years.map(y => (y - c) / s);

                // 缩放 y 值到 ~[-1,1] 再拟合：GDP 可达 1e13，直接拟合会触发
                // utils.js polyfit 的 |coeff|>1e12 安全阈值而返回 null，导致曲线消失。
                const scaleGDP = Math.max(...gdps.map(Math.abs)) || 1;
                const scalePop = Math.max(...pops.map(Math.abs)) || 1;
                const normGDP = polyfit(xNorm, gdps.map(v => v / scaleGDP), degree);
                const normPop = polyfit(xNorm, pops.map(v => v / scalePop), degree);
                if (!normGDP || !normPop) return empty;
                // 还原缩放：y = scale * Σ aᵢ·tⁱ = Σ (scale·aᵢ)·tⁱ
                const coeffGDP = normGDP.map(co => co * scaleGDP);
                const coeffPop = normPop.map(co => co * scalePop);

                // 历史拟合曲线（密集采样）
                const history = [];
                for (let i = 0; i < numHistory; i++) {
                    const year = yearMin + i * (yearMax - yearMin) / (numHistory - 1);
                    history.push([year,
                        Math.max(0, predictNorm(coeffGDP, year, c, s)),
                        Math.max(0, predictNorm(coeffPop, year, c, s))]);
                }
                // 未来预测
                const forecast = [];
                for (let i = 1; i <= forecastYears; i++) {
                    const year = yearMax + i;
                    forecast.push([year,
                        Math.max(0, predictNorm(coeffGDP, year, c, s)),
                        Math.max(0, predictNorm(coeffPop, year, c, s))]);
                }
                // R²（基于训练数据自身拟合优度）
                const predGDP = years.map(y => predictNorm(coeffGDP, y, c, s));
                const predPop = years.map(y => predictNorm(coeffPop, y, c, s));
                const r2g = calcR2(gdps, predGDP);
                const r2p = calcR2(pops, predPop);
                // 展开为原始年份系数，供方程展示
                const coeffsGDP = expandNormCoeffs(coeffGDP, c, s);
                const coeffsPop = expandNormCoeffs(coeffPop, c, s);
                return { history, forecast, coeffsGDP, coeffsPop, r2GDP: r2g, r2Pop: r2p };
            }

            function formatEquation(coeff, variable = 'x') {
                if (!coeff || coeff.length === 0) return '无';
                const parts = [];
                for (let i = coeff.length - 1; i >= 0; i--) {
                    const val = coeff[i];
                    if (Math.abs(val) < 1e-9) continue;
                    const formattedVal = Math.abs(val) >= 1e4 ? val.toExponential(2) : val.toFixed(4);
                    let term = i === 0 ? formattedVal
                             : i === 1 ? formattedVal + variable
                             : formattedVal + variable + '^' + i;
                    parts.push(term);
                }
                let eq = parts.join(' + ').replace(/\+ -/g, '- ');
                return eq || '0';
            }

            function formatNum(val, unit = '') {
                if (val == null || !isFinite(val)) return '-';
                if (Math.abs(val) >= 1e12) return (val / 1e12).toFixed(2) + ' 万亿' + unit;
                if (Math.abs(val) >= 1e8)  return (val / 1e8).toFixed(2) + ' 亿' + unit;
                if (Math.abs(val) >= 1e4)  return (val / 1e4).toFixed(2) + ' 万' + unit;
                return val.toFixed(2) + ' ' + unit;
            }

            function r2Class(r2) {
                if (r2 == null) return 'r2-bad';
                if (r2 >= 0.9) return 'r2-good';
                if (r2 >= 0.7) return 'r2-ok';
                return 'r2-bad';
            }
            function r2Text(r2) {
                if (r2 == null || !isFinite(r2)) return 'R² N/A';
                return 'R² ' + r2.toFixed(3);
            }

            function getGDPColor(gdp, min, max) {
                if (max === min) return '#6366f1';
                const ratio = (gdp - min) / (max - min);
                const stops = [[0,[56,189,248]],[0.4,[34,197,94]],[0.7,[234,179,8]],[1,[239,68,68]]];
                let lo = stops[0], hi = stops[stops.length-1];
                for (let i=0; i<stops.length-1; i++) {
                    if (ratio >= stops[i][0] && ratio <= stops[i+1][0]) { lo = stops[i]; hi = stops[i+1]; break; }
                }
                const t = (ratio - lo[0]) / (hi[0] - lo[0]);
                const r = Math.round(lo[1][0] + t * (hi[1][0] - lo[1][0]));
                const g = Math.round(lo[1][1] + t * (hi[1][1] - lo[1][1]));
                const b = Math.round(lo[1][2] + t * (hi[1][2] - lo[1][2]));
                return `rgb(${r},${g},${b})`;
            }

            function updateForecastTable(forecastData) {
                forecastBody.innerHTML = '';
                forecastData.forEach(pt => {
                    const row = document.createElement('tr');
                    row.innerHTML = `<td>${pt[0]}</td><td>${formatNum(pt[1], '美元')}</td><td>${formatNum(pt[2], '人')}</td>`;
                    forecastBody.appendChild(row);
                });
                if (forecastData.length > 0) {
                    tablePanel.classList.remove('collapsed');
                    collapseBtn.textContent = '−';
                } else {
                    tablePanel.classList.add('collapsed');
                    collapseBtn.textContent = '+';
                }
            }

            function updateEquationPanel(coeffsGDP, coeffsPop, r2g, r2p) {
                if (coeffsGDP && coeffsPop) {
                    eqGDP.textContent = formatEquation(coeffsGDP, 'x');
                    eqPop.textContent = formatEquation(coeffsPop, 'x');
                    r2GDP.textContent = r2Text(r2g);
                    r2GDP.className = 'r2-badge ' + r2Class(r2g);
                    r2Pop.textContent = r2Text(r2p);
                    r2Pop.className = 'r2-badge ' + r2Class(r2p);
                    equationPanel.style.display = 'block';
                } else {
                    equationPanel.style.display = 'none';
                }
            }

            function showDetail(country, year, gdp, pop) {
                document.getElementById('popupCountry').textContent = country;
                document.getElementById('popYear').textContent = year;
                document.getElementById('popGDP').textContent = formatNum(gdp, '美元');
                document.getElementById('popPop').textContent = formatNum(pop, '人');
                popup.classList.add('active');
                overlay.classList.add('active');
            }

            const DEGREE_LABELS = { 1: '线性', 2: '二次多项式', 3: '三次多项式' };

            function renderChart() {
                const code = currentCountry;
                if (!code || !allData[code] || allData[code].length === 0) {
                    myChart.setOption({ title: { text: '暂无数据', left: 'center', top: 'center' } }, true);
                    updateForecastTable([]);
                    legendPanel.style.display = 'none';
                    equationPanel.style.display = 'none';
                    return;
                }
                const records = allData[code];
                const degree = parseInt(degreeSelect.value, 10);
                const forecastYears = parseInt(forecastYearsSelect.value, 10);
                const gdps = records.map(r => r.GDP);
                const gdpMin = Math.min(...gdps);
                const gdpMax = Math.max(...gdps);

                const scatterData = records.map(item => ({
                    value: [item.Year, item.GDP, item.Population],
                    itemStyle: { color: getGDPColor(item.GDP, gdpMin, gdpMax) },
                    _raw: item,
                    _type: 'history'
                }));

                const series = [{
                    type: 'scatter3D',
                    name: '历史数据',
                    data: scatterData,
                    symbolSize: 8,
                    itemStyle: {
                        borderColor: 'rgba(255,255,255,0.3)',
                        borderWidth: 1,
                        shadowBlur: 10,
                        shadowColor: 'rgba(0,0,0,0.5)'
                    },
                    emphasis: {
                        itemStyle: { color: '#facc15', shadowBlur: 20, borderWidth: 2 },
                        scale: 1.4
                    }
                }];

                let forecastPoints = [];
                let coeffsGDP = null, coeffsPop = null, r2g = null, r2p = null;
                if (fitToggle.checked && records.length > degree) {
                    const curves = getFitCurves(records, degree, 100, forecastYears);
                    coeffsGDP = curves.coeffsGDP;
                    coeffsPop = curves.coeffsPop;
                    r2g = curves.r2GDP;
                    r2p = curves.r2Pop;
                    if (curves.history.length > 0) {
                        series.push({
                            type: 'line3D',
                            name: '历史拟合',
                            data: curves.history,
                            lineStyle: { color: '#00f0ff', width: 2, opacity: 0.9 },
                            itemStyle: { color: '#00f0ff' },
                            silent: true
                        });
                    }
                    if (curves.forecast.length > 0) {
                        series.push({
                            type: 'line3D',
                            name: '未来预测',
                            data: curves.forecast,
                            lineStyle: { color: '#ffaa00', width: 2.5, type: 'dashed', opacity: 0.85 },
                            itemStyle: { color: '#ffaa00' },
                            silent: true
                        });
                        forecastPoints = curves.forecast.map(pt => ({
                            value: pt,
                            _raw: { Year: pt[0], GDP: pt[1], Population: pt[2] },
                            _type: 'forecast'
                        }));
                        series.push({
                            type: 'scatter3D',
                            name: '预测散点',
                            data: forecastPoints,
                            symbol: 'diamond',
                            symbolSize: 12,
                            itemStyle: {
                                color: '#fbbf24',
                                borderColor: '#ffaa00',
                                borderWidth: 2,
                                shadowBlur: 8,
                                shadowColor: '#fbbf24'
                            },
                            emphasis: {
                                itemStyle: { color: '#fde047', shadowBlur: 15 },
                                scale: 1.3
                            }
                        });
                    }
                }

                updateForecastTable(fitToggle.checked ? forecastPoints.map(p => p.value) : []);
                legendPanel.style.display = fitToggle.checked ? 'block' : 'none';
                updateEquationPanel(coeffsGDP, coeffsPop, r2g, r2p);
                tableTitle.textContent = `📋 未来 ${forecastYears} 年预测数据（基于${DEGREE_LABELS[degree]}拟合）`;

                const option = {
                    backgroundColor: 'transparent',
                    title: {
                        text: `📍 ${code} 经济·人口演变`,
                        left: 'center', top: 10,
                        textStyle: { color: '#e2e8f0', fontSize: 20, fontWeight: 600,
                                     textShadowColor: 'rgba(0,0,0,0.5)', textShadowBlur: 10 }
                    },
                    tooltip: {
                        backgroundColor: 'rgba(15,23,42,0.9)',
                        borderColor: '#6366f1',
                        textStyle: { color: '#f1f5f9' },
                        formatter: function(params) {
                            const data = params.data;
                            if (params.seriesType === 'scatter3D' && data && data._raw) {
                                const d = data._raw;
                                return `<strong>${code}</strong><br/>
                                        📅 年份：${d.Year}<br/>
                                        💰 GDP：${formatNum(d.GDP, '美元')}<br/>
                                        👥 人口：${formatNum(d.Population, '人')}`;
                            } else if (params.seriesType === 'line3D') {
                                const val = data.value || data;
                                return `拟合趋势<br/>
                                        📅 年份：${val[0].toFixed(0)}<br/>
                                        💰 GDP：${formatNum(val[1], '美元')}<br/>
                                        👥 人口：${formatNum(val[2], '人')}`;
                            }
                            return '';
                        }
                    },
                    grid3D: {
                        viewControl: {
                            projection: 'perspective',
                            autoRotate: autoRotateToggle.checked,
                            autoRotateSpeed: 5,
                            rotateSensitivity: 1.2,
                            zoomSensitivity: 1.5,
                            panSensitivity: 1.2,
                            distance: 200,
                            alpha: 25,
                            beta: 40
                        },
                        boxWidth: 110, boxHeight: 90, boxDepth: 90,
                        axisLine: { lineStyle: { color: '#475569' } },
                        splitLine: { lineStyle: { color: '#1e293b' } },
                        axisPointer: { lineStyle: { color: '#6366f1' } },
                        environment: '#0f172a'
                    },
                    xAxis3D: {
                        name: '年份', type: 'value',
                        min: 'dataMin', max: 'dataMax',
                        nameTextStyle: { color: '#94a3b8', fontSize: 14, fontWeight: 'bold' },
                        axisLabel: { color: '#cbd5e1', fontSize: 11 }
                    },
                    yAxis3D: {
                        name: 'GDP（美元）', type: 'value',
                        nameTextStyle: { color: '#94a3b8', fontSize: 14, fontWeight: 'bold' },
                        axisLabel: { color: '#cbd5e1', fontSize: 10, formatter: val => formatNum(val) }
                    },
                    zAxis3D: {
                        name: '人口', type: 'value',
                        nameTextStyle: { color: '#94a3b8', fontSize: 14, fontWeight: 'bold' },
                        axisLabel: { color: '#cbd5e1', fontSize: 10, formatter: val => formatNum(val) }
                    },
                    series: series
                };

                myChart.setOption(option, true);

                myChart.off('click');
                myChart.on('click', function(params) {
                    if (params.seriesType === 'scatter3D' && params.data && params.data._raw) {
                        const d = params.data._raw;
                        showDetail(code, d.Year, d.GDP, d.Population);
                    }
                });
            }

            // ========== 国家下拉过滤 ==========
            function repopulateCountrySelect(filter) {
                const f = (filter || '').trim().toUpperCase();
                const list = f ? allCountryCodes.filter(c => c.includes(f)) : allCountryCodes;
                countrySelect.innerHTML = '';
                list.forEach(code => {
                    const opt = document.createElement('option');
                    opt.value = code;
                    opt.textContent = code;
                    countrySelect.appendChild(opt);
                });
                // 保留当前选择
                if (currentCountry && list.includes(currentCountry)) {
                    countrySelect.value = currentCountry;
                } else if (list.length > 0) {
                    currentCountry = list[0];
                    countrySelect.value = list[0];
                    renderChart();
                } else {
                    countrySelect.innerHTML = '<option disabled>无匹配</option>';
                }
            }

            // ========== 事件绑定 ==========
            collapseBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                tablePanel.classList.toggle('collapsed');
                collapseBtn.textContent = tablePanel.classList.contains('collapsed') ? '+' : '−';
            });
            document.getElementById('toggleTable').addEventListener('click', () => {
                tablePanel.classList.toggle('collapsed');
                collapseBtn.textContent = tablePanel.classList.contains('collapsed') ? '+' : '−';
            });

            fitToggle.addEventListener('change', renderChart);
            degreeSelect.addEventListener('change', renderChart);
            forecastYearsSelect.addEventListener('change', renderChart);
            autoRotateToggle.addEventListener('change', () => {
                // 仅更新自动旋转，避免全量重绘打断视角
                myChart.setOption({ grid3D: { viewControl: { autoRotate: autoRotateToggle.checked } } });
            });

            // 阻止图表区域右键菜单，使 ECharts GL 的“右键拖拽平移”可用
            chartDom.addEventListener('contextmenu', e => e.preventDefault());

            // 重置视角：恢复默认相机参数（全量重绘以确保内部视角状态被覆盖）
            document.getElementById('resetViewBtn').addEventListener('click', () => {
                autoRotateToggle.checked = false;
                renderChart();
            });

            countrySelect.addEventListener('change', (e) => {
                currentCountry = e.target.value;
                renderChart();
            });
            countrySearch.addEventListener('input', (e) => {
                repopulateCountrySelect(e.target.value);
            });

            document.getElementById('closePopup').addEventListener('click', () => {
                popup.classList.remove('active');
                overlay.classList.remove('active');
            });
            overlay.addEventListener('click', () => {
                popup.classList.remove('active');
                overlay.classList.remove('active');
            });
            document.addEventListener('keydown', (e) => {
                if (e.key === 'Escape') {
                    popup.classList.remove('active');
                    overlay.classList.remove('active');
                }
            });

            // ========== 数据加载 ==========
            loadingOverlay.classList.add('active');
            fetch(API_URL)
                .then(res => res.json())
                .then(d => {
                    allData = d.data;
                    allCountryCodes = Object.keys(d.data).sort();
                    loadingOverlay.classList.remove('active');
                    // 先确定默认国家，再填充下拉（避免重复渲染）
                    if (allCountryCodes.includes('CHN')) {
                        currentCountry = 'CHN';
                    } else if (allCountryCodes.length > 0) {
                        currentCountry = allCountryCodes[0];
                    }
                    repopulateCountrySelect('');
                    renderChart();
                })
                .catch(err => {
                    console.error('数据加载失败:', err);
                    loadingOverlay.classList.remove('active');
                    myChart.setOption({
                        title: { text: '⚠️ 无法连接后端，请确认服务已启动', left: 'center', top: 'center' }
                    });
                });

            window.addEventListener('resize', () => myChart.resize());
        })();
