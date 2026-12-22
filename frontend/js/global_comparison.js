/* global_comparison.html 页面逻辑（由内联脚本拆分，依赖 js/config.js 与 js/utils.js） */
    (function() {
        'use strict';

        // ========== 配置 ==========
        const DEFAULT_COUNTRIES = ['CHN', 'USA', 'IND', 'JPN', 'DEU', 'GBR', 'BRA'];
        // ========== 国家信息映射（ISO3 → {en, zh}） ==========
        // 完整覆盖 API 返回的全部 213 个国家/地区
        const COUNTRY_INFO = {
            ABW: { en: 'Aruba', zh: '阿鲁巴' },
            AFG: { en: 'Afghanistan', zh: '阿富汗' },
            AGO: { en: 'Angola', zh: '安哥拉' },
            ALB: { en: 'Albania', zh: '阿尔巴尼亚' },
            AND: { en: 'Andorra', zh: '安道尔' },
            ARE: { en: 'United Arab Emirates', zh: '阿联酋' },
            ARG: { en: 'Argentina', zh: '阿根廷' },
            ARM: { en: 'Armenia', zh: '亚美尼亚' },
            ASM: { en: 'American Samoa', zh: '美属萨摩亚' },
            ATG: { en: 'Antigua and Barbuda', zh: '安提瓜和巴布达' },
            AUS: { en: 'Australia', zh: '澳大利亚' },
            AUT: { en: 'Austria', zh: '奥地利' },
            AZE: { en: 'Azerbaijan', zh: '阿塞拜疆' },
            BDI: { en: 'Burundi', zh: '布隆迪' },
            BEL: { en: 'Belgium', zh: '比利时' },
            BEN: { en: 'Benin', zh: '贝宁' },
            BFA: { en: 'Burkina Faso', zh: '布基纳法索' },
            BGD: { en: 'Bangladesh', zh: '孟加拉国' },
            BGR: { en: 'Bulgaria', zh: '保加利亚' },
            BHR: { en: 'Bahrain', zh: '巴林' },
            BHS: { en: 'Bahamas', zh: '巴哈马' },
            BIH: { en: 'Bosnia and Herzegovina', zh: '波黑' },
            BLR: { en: 'Belarus', zh: '白俄罗斯' },
            BLZ: { en: 'Belize', zh: '伯利兹' },
            BMU: { en: 'Bermuda', zh: '百慕大' },
            BOL: { en: 'Bolivia', zh: '玻利维亚' },
            BRA: { en: 'Brazil', zh: '巴西' },
            BRB: { en: 'Barbados', zh: '巴巴多斯' },
            BRN: { en: 'Brunei Darussalam', zh: '文莱' },
            BTN: { en: 'Bhutan', zh: '不丹' },
            BWA: { en: 'Botswana', zh: '博茨瓦纳' },
            CAF: { en: 'Central African Republic', zh: '中非共和国' },
            CAN: { en: 'Canada', zh: '加拿大' },
            CHE: { en: 'Switzerland', zh: '瑞士' },
            CHL: { en: 'Chile', zh: '智利' },
            CHN: { en: 'China', zh: '中国' },
            CIV: { en: "Cote d'Ivoire", zh: '科特迪瓦' },
            CMR: { en: 'Cameroon', zh: '喀麦隆' },
            COD: { en: 'Dem. Rep. Congo', zh: '刚果（金）' },
            COG: { en: 'Congo', zh: '刚果（布）' },
            COL: { en: 'Colombia', zh: '哥伦比亚' },
            COM: { en: 'Comoros', zh: '科摩罗' },
            CPV: { en: 'Cabo Verde', zh: '佛得角' },
            CRI: { en: 'Costa Rica', zh: '哥斯达黎加' },
            CUB: { en: 'Cuba', zh: '古巴' },
            CUW: { en: 'Curacao', zh: '库拉索' },
            CYM: { en: 'Cayman Islands', zh: '开曼群岛' },
            CYP: { en: 'Cyprus', zh: '塞浦路斯' },
            CZE: { en: 'Czechia', zh: '捷克' },
            DEU: { en: 'Germany', zh: '德国' },
            DJI: { en: 'Djibouti', zh: '吉布提' },
            DMA: { en: 'Dominica', zh: '多米尼克' },
            DNK: { en: 'Denmark', zh: '丹麦' },
            DOM: { en: 'Dominican Republic', zh: '多米尼加' },
            DZA: { en: 'Algeria', zh: '阿尔及利亚' },
            ECU: { en: 'Ecuador', zh: '厄瓜多尔' },
            EGY: { en: 'Egypt', zh: '埃及' },
            ERI: { en: 'Eritrea', zh: '厄立特里亚' },
            ESP: { en: 'Spain', zh: '西班牙' },
            EST: { en: 'Estonia', zh: '爱沙尼亚' },
            ETH: { en: 'Ethiopia', zh: '埃塞俄比亚' },
            FIN: { en: 'Finland', zh: '芬兰' },
            FJI: { en: 'Fiji', zh: '斐济' },
            FRA: { en: 'France', zh: '法国' },
            FRO: { en: 'Faroe Islands', zh: '法罗群岛' },
            FSM: { en: 'Micronesia', zh: '密克罗尼西亚' },
            GAB: { en: 'Gabon', zh: '加蓬' },
            GBR: { en: 'United Kingdom', zh: '英国' },
            GEO: { en: 'Georgia', zh: '格鲁吉亚' },
            GHA: { en: 'Ghana', zh: '加纳' },
            GIN: { en: 'Guinea', zh: '几内亚' },
            GMB: { en: 'Gambia', zh: '冈比亚' },
            GNB: { en: 'Guinea-Bissau', zh: '几内亚比绍' },
            GNQ: { en: 'Equatorial Guinea', zh: '赤道几内亚' },
            GRC: { en: 'Greece', zh: '希腊' },
            GRD: { en: 'Grenada', zh: '格林纳达' },
            GRL: { en: 'Greenland', zh: '格陵兰' },
            GTM: { en: 'Guatemala', zh: '危地马拉' },
            GUM: { en: 'Guam', zh: '关岛' },
            GUY: { en: 'Guyana', zh: '圭亚那' },
            HKG: { en: 'Hong Kong', zh: '中国香港' },
            HND: { en: 'Honduras', zh: '洪都拉斯' },
            HRV: { en: 'Croatia', zh: '克罗地亚' },
            HTI: { en: 'Haiti', zh: '海地' },
            HUN: { en: 'Hungary', zh: '匈牙利' },
            IDN: { en: 'Indonesia', zh: '印度尼西亚' },
            IMN: { en: 'Isle of Man', zh: '马恩岛' },
            IND: { en: 'India', zh: '印度' },
            IRL: { en: 'Ireland', zh: '爱尔兰' },
            IRN: { en: 'Iran', zh: '伊朗' },
            IRQ: { en: 'Iraq', zh: '伊拉克' },
            ISL: { en: 'Iceland', zh: '冰岛' },
            ISR: { en: 'Israel', zh: '以色列' },
            ITA: { en: 'Italy', zh: '意大利' },
            JAM: { en: 'Jamaica', zh: '牙买加' },
            JOR: { en: 'Jordan', zh: '约旦' },
            JPN: { en: 'Japan', zh: '日本' },
            KAZ: { en: 'Kazakhstan', zh: '哈萨克斯坦' },
            KEN: { en: 'Kenya', zh: '肯尼亚' },
            KGZ: { en: 'Kyrgyzstan', zh: '吉尔吉斯斯坦' },
            KHM: { en: 'Cambodia', zh: '柬埔寨' },
            KIR: { en: 'Kiribati', zh: '基里巴斯' },
            KNA: { en: 'Saint Kitts and Nevis', zh: '圣基茨和尼维斯' },
            KOR: { en: 'South Korea', zh: '韩国' },
            KWT: { en: 'Kuwait', zh: '科威特' },
            LAO: { en: 'Laos', zh: '老挝' },
            LBN: { en: 'Lebanon', zh: '黎巴嫩' },
            LBR: { en: 'Liberia', zh: '利比里亚' },
            LBY: { en: 'Libya', zh: '利比亚' },
            LCA: { en: 'Saint Lucia', zh: '圣卢西亚' },
            LIE: { en: 'Liechtenstein', zh: '列支敦士登' },
            LKA: { en: 'Sri Lanka', zh: '斯里兰卡' },
            LSO: { en: 'Lesotho', zh: '莱索托' },
            LTU: { en: 'Lithuania', zh: '立陶宛' },
            LUX: { en: 'Luxembourg', zh: '卢森堡' },
            LVA: { en: 'Latvia', zh: '拉脱维亚' },
            MAC: { en: 'Macao', zh: '中国澳门' },
            MAF: { en: 'Saint Martin', zh: '圣马丁' },
            MAR: { en: 'Morocco', zh: '摩洛哥' },
            MCO: { en: 'Monaco', zh: '摩纳哥' },
            MDA: { en: 'Moldova', zh: '摩尔多瓦' },
            MDG: { en: 'Madagascar', zh: '马达加斯加' },
            MDV: { en: 'Maldives', zh: '马尔代夫' },
            MEX: { en: 'Mexico', zh: '墨西哥' },
            MHL: { en: 'Marshall Islands', zh: '马绍尔群岛' },
            MKD: { en: 'North Macedonia', zh: '北马其顿' },
            MLI: { en: 'Mali', zh: '马里' },
            MLT: { en: 'Malta', zh: '马耳他' },
            MMR: { en: 'Myanmar', zh: '缅甸' },
            MNE: { en: 'Montenegro', zh: '黑山' },
            MNG: { en: 'Mongolia', zh: '蒙古' },
            MNP: { en: 'Northern Mariana Islands', zh: '北马里亚纳群岛' },
            MOZ: { en: 'Mozambique', zh: '莫桑比克' },
            MRT: { en: 'Mauritania', zh: '毛里塔尼亚' },
            MUS: { en: 'Mauritius', zh: '毛里求斯' },
            MWI: { en: 'Malawi', zh: '马拉维' },
            MYS: { en: 'Malaysia', zh: '马来西亚' },
            NAM: { en: 'Namibia', zh: '纳米比亚' },
            NCL: { en: 'New Caledonia', zh: '新喀里多尼亚' },
            NER: { en: 'Niger', zh: '尼日尔' },
            NGA: { en: 'Nigeria', zh: '尼日利亚' },
            NIC: { en: 'Nicaragua', zh: '尼加拉瓜' },
            NLD: { en: 'Netherlands', zh: '荷兰' },
            NOR: { en: 'Norway', zh: '挪威' },
            NPL: { en: 'Nepal', zh: '尼泊尔' },
            NRU: { en: 'Nauru', zh: '瑙鲁' },
            NZL: { en: 'New Zealand', zh: '新西兰' },
            OMN: { en: 'Oman', zh: '阿曼' },
            PAK: { en: 'Pakistan', zh: '巴基斯坦' },
            PAN: { en: 'Panama', zh: '巴拿马' },
            PER: { en: 'Peru', zh: '秘鲁' },
            PHL: { en: 'Philippines', zh: '菲律宾' },
            PLW: { en: 'Palau', zh: '帕劳' },
            PNG: { en: 'Papua New Guinea', zh: '巴布亚新几内亚' },
            POL: { en: 'Poland', zh: '波兰' },
            PRI: { en: 'Puerto Rico', zh: '波多黎各' },
            PRT: { en: 'Portugal', zh: '葡萄牙' },
            PRY: { en: 'Paraguay', zh: '巴拉圭' },
            PSE: { en: 'Palestine', zh: '巴勒斯坦' },
            PYF: { en: 'French Polynesia', zh: '法属波利尼西亚' },
            QAT: { en: 'Qatar', zh: '卡塔尔' },
            ROU: { en: 'Romania', zh: '罗马尼亚' },
            RUS: { en: 'Russia', zh: '俄罗斯' },
            RWA: { en: 'Rwanda', zh: '卢旺达' },
            SAU: { en: 'Saudi Arabia', zh: '沙特阿拉伯' },
            SDN: { en: 'Sudan', zh: '苏丹' },
            SEN: { en: 'Senegal', zh: '塞内加尔' },
            SGP: { en: 'Singapore', zh: '新加坡' },
            SLB: { en: 'Solomon Islands', zh: '所罗门群岛' },
            SLE: { en: 'Sierra Leone', zh: '塞拉利昂' },
            SLV: { en: 'El Salvador', zh: '萨尔瓦多' },
            SMR: { en: 'San Marino', zh: '圣马力诺' },
            SOM: { en: 'Somalia', zh: '索马里' },
            SRB: { en: 'Serbia', zh: '塞尔维亚' },
            SSD: { en: 'South Sudan', zh: '南苏丹' },
            STP: { en: 'Sao Tome and Principe', zh: '圣多美和普林西比' },
            SUR: { en: 'Suriname', zh: '苏里南' },
            SVK: { en: 'Slovakia', zh: '斯洛伐克' },
            SVN: { en: 'Slovenia', zh: '斯洛文尼亚' },
            SWE: { en: 'Sweden', zh: '瑞典' },
            SWZ: { en: 'Eswatini', zh: '斯威士兰' },
            SXM: { en: 'Sint Maarten', zh: '荷属圣马丁' },
            SYC: { en: 'Seychelles', zh: '塞舌尔' },
            SYR: { en: 'Syria', zh: '叙利亚' },
            TCA: { en: 'Turks and Caicos Islands', zh: '特克斯和凯科斯群岛' },
            TCD: { en: 'Chad', zh: '乍得' },
            TGO: { en: 'Togo', zh: '多哥' },
            THA: { en: 'Thailand', zh: '泰国' },
            TJK: { en: 'Tajikistan', zh: '塔吉克斯坦' },
            TKM: { en: 'Turkmenistan', zh: '土库曼斯坦' },
            TLS: { en: 'Timor-Leste', zh: '东帝汶' },
            TON: { en: 'Tonga', zh: '汤加' },
            TTO: { en: 'Trinidad and Tobago', zh: '特立尼达和多巴哥' },
            TUN: { en: 'Tunisia', zh: '突尼斯' },
            TUR: { en: 'Turkey', zh: '土耳其' },
            TUV: { en: 'Tuvalu', zh: '图瓦卢' },
            TZA: { en: 'Tanzania', zh: '坦桑尼亚' },
            UGA: { en: 'Uganda', zh: '乌干达' },
            UKR: { en: 'Ukraine', zh: '乌克兰' },
            URY: { en: 'Uruguay', zh: '乌拉圭' },
            USA: { en: 'United States', zh: '美国' },
            UZB: { en: 'Uzbekistan', zh: '乌兹别克斯坦' },
            VCT: { en: 'Saint Vincent and Grenadines', zh: '圣文森特和格林纳丁斯' },
            VEN: { en: 'Venezuela', zh: '委内瑞拉' },
            VIR: { en: 'U.S. Virgin Islands', zh: '美属维尔京群岛' },
            VNM: { en: 'Vietnam', zh: '越南' },
            VUT: { en: 'Vanuatu', zh: '瓦努阿图' },
            WSM: { en: 'Samoa', zh: '萨摩亚' },
            XKX: { en: 'Kosovo', zh: '科索沃' },
            YEM: { en: 'Yemen', zh: '也门' },
            ZAF: { en: 'South Africa', zh: '南非' },
            ZMB: { en: 'Zambia', zh: '赞比亚' },
            ZWE: { en: 'Zimbabwe', zh: '津巴布韦' }
        };
        const COUNTRY_COLORS = [
            '#ef4444', '#22c55e', '#3b82f6', '#f59e0b', '#8b5cf6',
            '#ec4899', '#14b8a6', '#f97316', '#06b6d4', '#6366f1',
            '#84cc16', '#a855f7', '#f43f5e', '#0ea5e9', '#eab308',
            '#10b981', '#64748b', '#d946ef', '#0891b2', '#65a30d',
            '#dc2626', '#7c3aed', '#2563eb', '#ca8a04'
        ];

        // ========== 语言模式管理 ==========
        // 三种模式：'zh'（纯中文）、'en'（纯英文）、'mixed'（英文 (中文)）
        const LANG_MODES = ['zh', 'en', 'mixed'];
        const LANG_LABELS = { zh: '中文', en: 'EN', mixed: '双语' };
        let langMode = localStorage.getItem('gc_langMode') || 'zh';
        if (!LANG_MODES.includes(langMode)) langMode = 'zh';

        function saveLangMode(mode) {
            langMode = mode;
            localStorage.setItem('gc_langMode', mode);
        }

        // 根据当前语言模式获取国家显示名称
        function getCountryName(code) {
            const info = COUNTRY_INFO[code];
            if (!info) return code;
            if (langMode === 'en') return info.en;
            if (langMode === 'mixed') return info.en + ' (' + info.zh + ')';
            return info.zh;
        }

        // ========== 状态 ==========
        let allData = {};
        let activeCountries = new Set(DEFAULT_COUNTRIES);
        let currentYear = 2023;
        let minYear = 1960;
        let maxYear = 2023;
        let isPlaying = false;
        let playInterval = null;
        let playPausedByHidden = false;
        let charts = {};
        const chartDomIds = [
            'populationChart', 'gdpChart', 'gdpPerCapitaChart',
            'scatterChart', 'gdpTrendChart', 'popTrendChart'
        ];

        // ========== DOM 引用 ==========
        const loadingOverlay = document.getElementById('loadingOverlay');
        const yearSlider = document.getElementById('yearSlider');
        const yearDisplay = document.getElementById('yearDisplay');
        const playBtn = document.getElementById('playBtn');
        const countryTagsContainer = document.getElementById('countryTags');
        const kpiGrid = document.getElementById('kpiGrid');
        const sliderMarks = document.getElementById('sliderMarks');

        // ========== 工具函数 ==========
        function formatPopulation(num) {
            if (num == null || !isFinite(num)) return '-';
            if (Math.abs(num) >= 1e8) return (num / 1e8).toFixed(2) + ' 亿人';
            if (Math.abs(num) >= 1e4) return (num / 1e4).toFixed(2) + ' 万人';
            return num.toLocaleString() + ' 人';
        }

        function formatGDP(num) {
            if (num == null || !isFinite(num)) return '-';
            if (Math.abs(num) >= 1e12) return (num / 1e12).toFixed(2) + ' 万亿美元';
            if (Math.abs(num) >= 1e8) return (num / 1e8).toFixed(2) + ' 亿美元';
            if (Math.abs(num) >= 1e4) return (num / 1e4).toFixed(2) + ' 万美元';
            return num.toLocaleString() + ' 美元';
        }

        function formatGDPPerCapita(num) {
            if (num == null || !isFinite(num)) return '-';
            if (Math.abs(num) >= 1e4) return '$' + (num / 1e4).toFixed(2) + ' 万';
            return '$' + num.toFixed(0);
        }

        function getCountryColor(code, idx) {
            const i = DEFAULT_COUNTRIES.indexOf(code);
            return COUNTRY_COLORS[i >= 0 ? i : (idx % COUNTRY_COLORS.length)];
        }

        function getDataAtYear(code, year) {
            const records = allData[code];
            if (!records) return null;
            const record = records.find(r => r.Year === year);
            return record || null;
        }

        function getGrowthRate(code, year) {
            const current = getDataAtYear(code, year);
            const previous = getDataAtYear(code, year - 1);
            if (!current || !previous || !previous.GDP || previous.GDP === 0) return null;
            return ((current.GDP - previous.GDP) / previous.GDP) * 100;
        }

        function getPopGrowthRate(code, year) {
            const current = getDataAtYear(code, year);
            const previous = getDataAtYear(code, year - 1);
            if (!current || !previous || !previous.Population || previous.Population === 0) return null;
            return ((current.Population - previous.Population) / previous.Population) * 100;
        }

        // ========== 国家标签初始化（显示全部国家，支持搜索过滤） ==========
        let allOrderedCodes = []; // 全部国家代码有序列表

        function initCountryTags() {
            const availableCodes = Object.keys(allData).sort();
            // 优先展示默认国家 + 其他按字母顺序，不截断
            allOrderedCodes = [
                ...DEFAULT_COUNTRIES.filter(c => availableCodes.includes(c)),
                ...availableCodes.filter(c => !DEFAULT_COUNTRIES.includes(c))
            ];
            renderCountryTags('');
        }

        function renderCountryTags(filterText) {
            const f = (filterText || '').trim().toLowerCase();
            countryTagsContainer.innerHTML = '';

            // 根据搜索词过滤：同时匹配英文、中文、ISO3代码
            const filteredCodes = allOrderedCodes.filter(code => {
                if (!f) return true;
                const info = COUNTRY_INFO[code];
                if (!info) return code.toLowerCase().includes(f);
                return info.en.toLowerCase().includes(f) ||
                       info.zh.toLowerCase().includes(f) ||
                       code.toLowerCase().includes(f);
            });

            if (filteredCodes.length === 0) {
                countryTagsContainer.innerHTML = '<span style="color:var(--text-muted);font-size:13px;padding:8px;">无匹配国家</span>';
                return;
            }

            filteredCodes.forEach((code, idx) => {
                const tag = document.createElement('div');
                tag.className = 'country-tag' + (activeCountries.has(code) ? ' active' : '');
                tag.dataset.code = code;
                const color = getCountryColor(code, idx);
                if (activeCountries.has(code)) {
                    tag.style.background = hexToRgba(color, 0.25);
                    tag.style.borderColor = color;
                    tag.style.color = '#fff';
                }
                tag.innerHTML = `
                    <span class="dot" style="background:${color}"></span>
                    <span class="tag-name">${getCountryName(code)}</span>
                `;
                tag.title = COUNTRY_INFO[code]
                    ? COUNTRY_INFO[code].en + ' / ' + COUNTRY_INFO[code].zh + ' (' + code + ')'
                    : code;
                tag.addEventListener('click', () => toggleCountry(code, tag, color, idx));
                countryTagsContainer.appendChild(tag);
            });

            // 更新计数
            const countEl = document.getElementById('countryCount');
            if (countEl) {
                countEl.textContent = filteredCodes.length + ' / ' + allOrderedCodes.length + ' 个国家/地区';
            }
        }

        function hexToRgba(hex, alpha) {
            const r = parseInt(hex.slice(1, 3), 16);
            const g = parseInt(hex.slice(3, 5), 16);
            const b = parseInt(hex.slice(5, 7), 16);
            return `rgba(${r},${g},${b},${alpha})`;
        }

        function toggleCountry(code, tagEl, color, idx) {
            if (activeCountries.has(code)) {
                if (activeCountries.size <= 1) return; // 至少保留1个
                activeCountries.delete(code);
                tagEl.classList.remove('active');
                tagEl.style.background = '';
                tagEl.style.borderColor = '';
                tagEl.style.color = '';
            } else {
                activeCountries.add(code);
                tagEl.classList.add('active');
                tagEl.style.background = hexToRgba(color, 0.25);
                tagEl.style.borderColor = color;
                tagEl.style.color = '#fff';
            }
            updateAll();
        }

        // ========== 滑块刻度 ==========
        function initSliderMarks() {
            const step = 10;
            let html = '';
            for (let y = minYear; y <= maxYear; y += step) {
                html += `<span class="slider-mark">${y}</span>`;
            }
            if ((maxYear - minYear) % step !== 0) {
                html += `<span class="slider-mark">${maxYear}</span>`;
            }
            sliderMarks.innerHTML = html;
        }

        // ========== KPI 卡片 ==========
        function renderKPICards() {
            const countries = Array.from(activeCountries);
            // 当前年份数据
            const dataList = countries.map(code => {
                const d = getDataAtYear(code, currentYear);
                return {
                    code,
                    name: getCountryName(code),
                    population: d ? d.Population : 0,
                    gdp: d ? d.GDP : 0,
                    gdpPerCapita: (d && d.Population) ? d.GDP / d.Population : 0,
                    gdpGrowth: getGrowthRate(code, currentYear),
                    popGrowth: getPopGrowthRate(code, currentYear)
                };
            }).sort((a, b) => b.gdp - a.gdp);

            const totalGDP = dataList.reduce((s, d) => s + (d.gdp || 0), 0);
            const totalPop = dataList.reduce((s, d) => s + (d.population || 0), 0);
            const avgGDPPerCapita = totalPop > 0 ? totalGDP / totalPop : 0;
            const topGDP = dataList[0];

            const kpis = [
                {
                    label: '所选国家GDP总和',
                    icon: '💰',
                    value: formatGDP(totalGDP),
                    country: `共 ${dataList.length} 国`,
                    change: topGDP.gdpGrowth != null ? { value: topGDP.gdpGrowth, text: `${topGDP.name}增长` } : null,
                    accent: '#3b82f6'
                },
                {
                    label: '所选国家人口总和',
                    icon: '👥',
                    value: formatPopulation(totalPop),
                    country: `共 ${dataList.length} 国`,
                    change: topGDP.popGrowth != null ? { value: topGDP.popGrowth, text: `${topGDP.name}增长` } : null,
                    accent: '#22c55e'
                },
                {
                    label: '平均人均 GDP',
                    icon: '💎',
                    value: formatGDPPerCapita(avgGDPPerCapita),
                    country: '所选国家均值',
                    change: null,
                    accent: '#f59e0b'
                },
                {
                    label: 'GDP 最高国家',
                    icon: '🏆',
                    value: formatGDP(topGDP.gdp),
                    country: topGDP.name,
                    change: topGDP.gdpGrowth != null ? { value: topGDP.gdpGrowth, text: '同比' } : null,
                    accent: '#8b5cf6'
                }
            ];

            kpiGrid.innerHTML = kpis.map(kpi => {
                let changeHTML = '';
                if (kpi.change) {
                    const isPos = kpi.change.value > 0;
                    const isNeg = kpi.change.value < 0;
                    const cls = isPos ? 'positive' : (isNeg ? 'negative' : 'neutral');
                    const arrow = isPos ? '▲' : (isNeg ? '▼' : '■');
                    changeHTML = `<span class="kpi-change ${cls}">${arrow} ${Math.abs(kpi.change.value).toFixed(2)}% ${kpi.change.text}</span>`;
                }
                return `
                    <div class="kpi-card" style="--card-accent:${kpi.accent}">
                        <div class="kpi-header">
                            <span class="kpi-label">${kpi.label}</span>
                            <span class="kpi-icon">${kpi.icon}</span>
                        </div>
                        <div class="kpi-value">${kpi.value}</div>
                        <div class="kpi-footer">
                            <span class="kpi-country">${kpi.country}</span>
                            ${changeHTML}
                        </div>
                    </div>
                `;
            }).join('');
        }

        // ========== 图表初始化 ==========
        function initCharts() {
            chartDomIds.forEach(id => {
                const dom = document.getElementById(id);
                const chart = echarts.init(dom, 'dark');
                charts[id] = chart;
            });
            window.addEventListener('resize', () => {
                Object.values(charts).forEach(c => c.resize());
            });
        }

        function renderPopulationChart() {
            const countries = Array.from(activeCountries);
            const dataList = countries.map(code => {
                const d = getDataAtYear(code, currentYear);
                return {
                    code,
                    name: getCountryName(code),
                    value: d ? d.Population : 0,
                    color: getCountryColor(code, countries.indexOf(code))
                };
            }).sort((a, b) => b.value - a.value);

            const option = {
                backgroundColor: 'transparent',
                tooltip: {
                    trigger: 'axis',
                    axisPointer: { type: 'shadow' },
                    backgroundColor: 'rgba(15, 23, 42, 0.95)',
                    borderColor: '#6366f1',
                    textStyle: { color: '#f1f5f9' },
                    formatter: params => {
                        const p = params[0];
                        return `<strong>${p.name}</strong><br/>👥 人口：${formatPopulation(p.value)}`;
                    }
                },
                grid: { left: '3%', right: '6%', bottom: '10%', top: '8%', containLabel: true },
                xAxis: {
                    type: 'category',
                    data: dataList.map(d => d.name),
                    axisLabel: { color: '#cbd5e1', fontSize: 12, rotate: countries.length > 6 ? 30 : 0 },
                    axisLine: { lineStyle: { color: '#475569' } }
                },
                yAxis: {
                    type: 'value',
                    name: '人口',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => {
                            if (val >= 1e8) return (val / 1e8).toFixed(1) + '亿';
                            if (val >= 1e4) return (val / 1e4).toFixed(1) + '万';
                            return val;
                        }
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.4)' } }
                },
                series: [{
                    type: 'bar',
                    data: dataList.map(d => ({
                        value: d.value,
                        itemStyle: {
                            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                                { offset: 0, color: d.color },
                                { offset: 1, color: hexToRgba(d.color, 0.5) }
                            ]),
                            borderRadius: [6, 6, 0, 0]
                        }
                    })),
                    barMaxWidth: 50,
                    animationDuration: 800,
                    animationEasing: 'cubicOut',
                    label: {
                        show: true,
                        position: 'top',
                        color: '#e2e8f0',
                        fontSize: 11,
                        formatter: p => formatPopulation(p.value).replace(' ', '\n')
                    }
                }]
            };
            charts.populationChart.setOption(option, true);
        }

        function renderGDPChart() {
            const countries = Array.from(activeCountries);
            const dataList = countries.map(code => {
                const d = getDataAtYear(code, currentYear);
                return {
                    code,
                    name: getCountryName(code),
                    value: d ? d.GDP : 0,
                    color: getCountryColor(code, countries.indexOf(code))
                };
            }).sort((a, b) => b.value - a.value);

            const option = {
                backgroundColor: 'transparent',
                tooltip: {
                    trigger: 'axis',
                    axisPointer: { type: 'shadow' },
                    backgroundColor: 'rgba(15, 23, 42, 0.95)',
                    borderColor: '#6366f1',
                    textStyle: { color: '#f1f5f9' },
                    formatter: params => {
                        const p = params[0];
                        return `<strong>${p.name}</strong><br/>💰 GDP：${formatGDP(p.value)}`;
                    }
                },
                grid: { left: '3%', right: '6%', bottom: '10%', top: '8%', containLabel: true },
                xAxis: {
                    type: 'category',
                    data: dataList.map(d => d.name),
                    axisLabel: { color: '#cbd5e1', fontSize: 12, rotate: countries.length > 6 ? 30 : 0 },
                    axisLine: { lineStyle: { color: '#475569' } }
                },
                yAxis: {
                    type: 'value',
                    name: 'GDP（美元）',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => {
                            if (val >= 1e12) return (val / 1e12).toFixed(1) + 'T';
                            if (val >= 1e8) return (val / 1e8).toFixed(1) + '亿';
                            return val;
                        }
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.4)' } }
                },
                series: [{
                    type: 'bar',
                    data: dataList.map(d => ({
                        value: d.value,
                        itemStyle: {
                            color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
                                { offset: 0, color: hexToRgba(d.color, 0.6) },
                                { offset: 1, color: d.color }
                            ]),
                            borderRadius: [0, 6, 6, 0]
                        }
                    })),
                    barMaxWidth: 50,
                    animationDuration: 800,
                    animationEasing: 'cubicOut',
                    label: {
                        show: true,
                        position: 'right',
                        color: '#e2e8f0',
                        fontSize: 11,
                        formatter: p => {
                            if (p.value >= 1e12) return (p.value / 1e12).toFixed(2) + 'T';
                            if (p.value >= 1e8) return (p.value / 1e8).toFixed(1) + '亿';
                            return p.value;
                        }
                    }
                }]
            };
            charts.gdpChart.setOption(option, true);
        }

        function renderGDPPerCapitaChart() {
            const countries = Array.from(activeCountries);
            const dataList = countries.map(code => {
                const d = getDataAtYear(code, currentYear);
                const value = (d && d.Population) ? d.GDP / d.Population : 0;
                return {
                    code,
                    name: getCountryName(code),
                    value: value,
                    color: getCountryColor(code, countries.indexOf(code))
                };
            }).sort((a, b) => b.value - a.value);

            const option = {
                backgroundColor: 'transparent',
                tooltip: {
                    trigger: 'axis',
                    axisPointer: { type: 'shadow' },
                    backgroundColor: 'rgba(15, 23, 42, 0.95)',
                    borderColor: '#6366f1',
                    textStyle: { color: '#f1f5f9' },
                    formatter: params => {
                        const p = params[0];
                        return `<strong>${p.name}</strong><br/>💎 人均GDP：${formatGDPPerCapita(p.value)}`;
                    }
                },
                grid: { left: '3%', right: '6%', bottom: '10%', top: '8%', containLabel: true },
                xAxis: {
                    type: 'category',
                    data: dataList.map(d => d.name),
                    axisLabel: { color: '#cbd5e1', fontSize: 12, rotate: countries.length > 6 ? 30 : 0 },
                    axisLine: { lineStyle: { color: '#475569' } }
                },
                yAxis: {
                    type: 'value',
                    name: '人均GDP（美元）',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => {
                            if (val >= 1e4) return '$' + (val / 1e4).toFixed(1) + '万';
                            return '$' + val.toFixed(0);
                        }
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.4)' } }
                },
                series: [{
                    type: 'bar',
                    data: dataList.map(d => ({
                        value: d.value,
                        itemStyle: {
                            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                                { offset: 0, color: '#fbbf24' },
                                { offset: 1, color: hexToRgba(d.color, 0.8) }
                            ]),
                            borderRadius: [8, 8, 0, 0]
                        }
                    })),
                    barMaxWidth: 50,
                    animationDuration: 800,
                    animationEasing: 'elasticOut',
                    label: {
                        show: true,
                        position: 'top',
                        color: '#e2e8f0',
                        fontSize: 11,
                        fontWeight: 600,
                        formatter: p => formatGDPPerCapita(p.value)
                    }
                }]
            };
            charts.gdpPerCapitaChart.setOption(option, true);
        }

        function renderScatterChart() {
            const countries = Array.from(activeCountries);
            const scatterData = [];
            countries.forEach((code, idx) => {
                // 显示从 minYear 到 currentYear 的所有数据点，轨迹线
                const records = allData[code] || [];
                const points = [];
                records.forEach(r => {
                    if (r.Year >= minYear && r.Year <= currentYear && r.Population && r.GDP) {
                        points.push({
                            value: [r.Population, r.GDP / r.Population, r.GDP, r.Year],
                            year: r.Year
                        });
                    }
                });
                if (points.length > 0) {
                    const color = getCountryColor(code, idx);
                    scatterData.push({
                        name: getCountryName(code),
                        type: 'scatter',
                        data: points,
                        symbolSize: function(data) {
                            return Math.max(6, Math.min(40, Math.sqrt(data[2]) / 1e5));
                        },
                        itemStyle: {
                            color: hexToRgba(color, 0.7),
                            borderColor: color,
                            borderWidth: 1,
                            opacity: function(params) {
                                // 当前年份点高亮
                                return params.data.year === currentYear ? 1 : 0.35;
                            }
                        },
                        emphasis: {
                            itemStyle: { opacity: 1, shadowBlur: 15, shadowColor: color }
                        },
                        // 轨迹线：只连到当前年
                        markLine: null
                    });

                    // 当前年份最大的一个点单独标记
                    const currentPt = points.find(p => p.year === currentYear);
                    if (currentPt) {
                        scatterData.push({
                            name: getCountryName(code) + '_label',
                            type: 'scatter',
                            data: [currentPt],
                            symbolSize: Math.max(14, Math.min(50, Math.sqrt(currentPt.value[2]) / 9e4)),
                            itemStyle: {
                                color: color,
                                borderColor: '#fff',
                                borderWidth: 2,
                                shadowBlur: 18,
                                shadowColor: color
                            },
                            label: {
                                show: true,
                                position: 'top',
                                formatter: getCountryName(code),
                                color: '#e2e8f0',
                                fontWeight: 600,
                                fontSize: 12
                            },
                            z: 100
                        });
                    }
                }
            });

            const option = {
                backgroundColor: 'transparent',
                tooltip: {
                    trigger: 'item',
                    backgroundColor: 'rgba(15, 23, 42, 0.95)',
                    borderColor: '#6366f1',
                    textStyle: { color: '#f1f5f9' },
                    formatter: params => {
                        if (!params.data || !params.data.value) return '';
                        const [pop, perCap, gdp, year] = params.data.value;
                        return `
                            <strong>${params.seriesName.replace('_label', '')}</strong><br/>
                            📅 年份：${year}<br/>
                            👥 人口：${formatPopulation(pop)}<br/>
                            💎 人均GDP：${formatGDPPerCapita(perCap)}<br/>
                            💰 GDP：${formatGDP(gdp)}
                        `;
                    }
                },
                legend: {
                    data: countries.map(c => getCountryName(c)),
                    textStyle: { color: '#cbd5e1' },
                    top: 0,
                    type: 'scroll'
                },
                grid: { left: '3%', right: '4%', bottom: '12%', top: '15%', containLabel: true },
                xAxis: {
                    type: 'log',
                    name: '人口（对数刻度）',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => {
                            if (val >= 1e8) return (val / 1e8).toFixed(0) + '亿';
                            if (val >= 1e4) return (val / 1e4).toFixed(0) + '万';
                            return val;
                        }
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.4)' } },
                    minorSplitLine: { show: true, lineStyle: { color: 'rgba(71, 85, 105, 0.15)' } }
                },
                yAxis: {
                    type: 'log',
                    name: '人均GDP（对数刻度，美元）',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => '$' + formatNumber(val, 0)
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.4)' } },
                    minorSplitLine: { show: true, lineStyle: { color: 'rgba(71, 85, 105, 0.15)' } }
                },
                series: scatterData,
                animationDuration: 800
            };
            charts.scatterChart.setOption(option, true);
        }

        function renderGDPTrendChart() {
            const countries = Array.from(activeCountries);
            const series = [];
            const years = [];
            for (let y = minYear; y <= currentYear; y++) years.push(y);

            countries.forEach((code, idx) => {
                const records = allData[code] || [];
                const data = years.map(y => {
                    const r = records.find(x => x.Year === y);
                    return r ? r.GDP : null;
                });
                const color = getCountryColor(code, idx);
                series.push({
                    name: getCountryName(code),
                    type: 'line',
                    data: data,
                    smooth: true,
                    symbol: 'circle',
                    symbolSize: 6,
                    showSymbol: false,
                    endLabel: {
                        show: true,
                        formatter: getCountryName(code),
                        color: color,
                        fontWeight: 600
                    },
                    lineStyle: {
                        width: 2.5,
                        color: color
                    },
                    itemStyle: { color: color },
                    areaStyle: idx < 2 ? {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: hexToRgba(color, 0.25) },
                            { offset: 1, color: hexToRgba(color, 0) }
                        ])
                    } : null,
                    emphasis: { focus: 'series', lineStyle: { width: 4 } },
                    connectNulls: true
                });
            });

            const option = {
                backgroundColor: 'transparent',
                tooltip: {
                    trigger: 'axis',
                    backgroundColor: 'rgba(15, 23, 42, 0.95)',
                    borderColor: '#6366f1',
                    textStyle: { color: '#f1f5f9' },
                    formatter: params => {
                        if (!params.length) return '';
                        let html = `<strong>📅 ${params[0].axisValue} 年</strong>`;
                        params.forEach(p => {
                            if (p.value != null) {
                                html += `<br/><span style="color:${p.color}">●</span> ${p.seriesName}：${formatGDP(p.value)}`;
                            }
                        });
                        return html;
                    }
                },
                legend: {
                    data: countries.map(c => getCountryName(c)),
                    textStyle: { color: '#cbd5e1' },
                    top: 0,
                    type: 'scroll'
                },
                grid: { left: '3%', right: '8%', bottom: '8%', top: '12%', containLabel: true },
                dataZoom: [
                    {
                        type: 'inside',
                        start: Math.max(0, (1990 - minYear) / (currentYear - minYear) * 100),
                        end: 100
                    },
                    {
                        type: 'slider',
                        start: Math.max(0, (1990 - minYear) / (currentYear - minYear) * 100),
                        end: 100,
                        height: 20,
                        bottom: 2,
                        borderColor: 'rgba(99,102,241,0.3)',
                        fillerColor: 'rgba(99,102,241,0.2)',
                        handleStyle: { color: '#6366f1' },
                        textStyle: { color: '#94a3b8' }
                    }
                ],
                xAxis: {
                    type: 'category',
                    data: years,
                    boundaryGap: false,
                    axisLabel: { color: '#cbd5e1' },
                    axisLine: { lineStyle: { color: '#475569' } }
                },
                yAxis: {
                    type: 'value',
                    name: 'GDP（美元）',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => {
                            if (val >= 1e12) return (val / 1e12).toFixed(1) + 'T';
                            if (val >= 1e8) return (val / 1e8).toFixed(1) + '亿';
                            return val;
                        }
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.3)' } }
                },
                series: series,
                animationDuration: 800,
                animationEasing: 'cubicOut'
            };
            charts.gdpTrendChart.setOption(option, true);
        }

        function renderPopTrendChart() {
            const countries = Array.from(activeCountries);
            const series = [];
            const years = [];
            for (let y = minYear; y <= currentYear; y++) years.push(y);

            countries.forEach((code, idx) => {
                const records = allData[code] || [];
                const data = years.map(y => {
                    const r = records.find(x => x.Year === y);
                    return r ? r.Population : null;
                });
                const color = getCountryColor(code, idx);
                series.push({
                    name: getCountryName(code),
                    type: 'line',
                    data: data,
                    smooth: true,
                    symbol: 'circle',
                    symbolSize: 6,
                    showSymbol: false,
                    endLabel: {
                        show: true,
                        formatter: getCountryName(code),
                        color: color,
                        fontWeight: 600
                    },
                    lineStyle: {
                        width: 2.5,
                        color: color
                    },
                    itemStyle: { color: color },
                    areaStyle: idx < 2 ? {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: hexToRgba(color, 0.2) },
                            { offset: 1, color: hexToRgba(color, 0) }
                        ])
                    } : null,
                    emphasis: { focus: 'series', lineStyle: { width: 4 } },
                    connectNulls: true
                });
            });

            const option = {
                backgroundColor: 'transparent',
                tooltip: {
                    trigger: 'axis',
                    backgroundColor: 'rgba(15, 23, 42, 0.95)',
                    borderColor: '#6366f1',
                    textStyle: { color: '#f1f5f9' },
                    formatter: params => {
                        if (!params.length) return '';
                        let html = `<strong>📅 ${params[0].axisValue} 年</strong>`;
                        params.forEach(p => {
                            if (p.value != null) {
                                html += `<br/><span style="color:${p.color}">●</span> ${p.seriesName}：${formatPopulation(p.value)}`;
                            }
                        });
                        return html;
                    }
                },
                legend: {
                    data: countries.map(c => getCountryName(c)),
                    textStyle: { color: '#cbd5e1' },
                    top: 0,
                    type: 'scroll'
                },
                grid: { left: '3%', right: '8%', bottom: '8%', top: '12%', containLabel: true },
                dataZoom: [
                    {
                        type: 'inside',
                        start: Math.max(0, (1990 - minYear) / (currentYear - minYear) * 100),
                        end: 100
                    },
                    {
                        type: 'slider',
                        start: Math.max(0, (1990 - minYear) / (currentYear - minYear) * 100),
                        end: 100,
                        height: 20,
                        bottom: 2,
                        borderColor: 'rgba(99,102,241,0.3)',
                        fillerColor: 'rgba(99,102,241,0.2)',
                        handleStyle: { color: '#6366f1' },
                        textStyle: { color: '#94a3b8' }
                    }
                ],
                xAxis: {
                    type: 'category',
                    data: years,
                    boundaryGap: false,
                    axisLabel: { color: '#cbd5e1' },
                    axisLine: { lineStyle: { color: '#475569' } }
                },
                yAxis: {
                    type: 'value',
                    name: '人口',
                    nameTextStyle: { color: '#94a3b8' },
                    axisLabel: {
                        color: '#cbd5e1',
                        formatter: val => {
                            if (val >= 1e8) return (val / 1e8).toFixed(1) + '亿';
                            if (val >= 1e4) return (val / 1e4).toFixed(1) + '万';
                            return val;
                        }
                    },
                    splitLine: { lineStyle: { color: 'rgba(71, 85, 105, 0.3)' } }
                },
                series: series,
                animationDuration: 800,
                animationEasing: 'cubicOut'
            };
            charts.popTrendChart.setOption(option, true);
        }

        // ========== 更新所有 ==========
        function updateAll() {
            yearDisplay.textContent = currentYear;
            yearSlider.value = currentYear;
            // 同步更新所有图表旁边的年份徽章，并加闪烁动画提示变更
            const badges = document.querySelectorAll('[data-year-badge]');
            badges.forEach((b, i) => {
                b.textContent = currentYear + ' 年';
                b.classList.remove('flash');
                // 触发重绘后再加动画，确保切换每次都生效
                void b.offsetWidth;
                setTimeout(() => b.classList.add('flash'), i * 30);
            });
            renderKPICards();
            renderPopulationChart();
            renderGDPChart();
            renderGDPPerCapitaChart();
            renderScatterChart();
            renderGDPTrendChart();
            renderPopTrendChart();
        }

        // ========== 播放控制 ==========
        function togglePlay() {
            if (isPlaying) {
                stopPlay();
            } else {
                startPlay();
            }
        }

        function startPlay() {
            isPlaying = true;
            playBtn.textContent = '⏸';
            playBtn.title = '暂停';
            playInterval = setInterval(() => {
                currentYear++;
                if (currentYear > maxYear) currentYear = minYear;
                updateAll();
            }, 650);
        }

        function stopPlay() {
            isPlaying = false;
            playBtn.textContent = '▶';
            playBtn.title = '自动播放';
            if (playInterval) {
                clearInterval(playInterval);
                playInterval = null;
            }
        }

        // ========== 事件绑定 ==========
        function bindEvents() {
            yearSlider.addEventListener('input', (e) => {
                if (isPlaying) stopPlay();
                currentYear = parseInt(e.target.value, 10);
                updateAll();
            });

            playBtn.addEventListener('click', togglePlay);

            // 国家搜索框：实时过滤
            const countrySearchInput = document.getElementById('countrySearch');
            countrySearchInput.addEventListener('input', (e) => {
                renderCountryTags(e.target.value);
            });
            // 阻止搜索框的键盘事件冒泡到全局快捷键
            countrySearchInput.addEventListener('keydown', (e) => {
                if (e.key === 'Escape') {
                    e.target.value = '';
                    renderCountryTags('');
                    e.target.blur();
                }
                e.stopPropagation();
            });

            // 语言切换按钮
            const langSwitcher = document.getElementById('langSwitcher');
            langSwitcher.addEventListener('click', (e) => {
                const btn = e.target.closest('.lang-btn');
                if (!btn) return;
                const mode = btn.dataset.lang;
                if (mode === langMode) return;
                saveLangMode(mode);
                // 更新按钮高亮
                langSwitcher.querySelectorAll('.lang-btn').forEach(b => {
                    b.classList.toggle('active', b.dataset.lang === mode);
                });
                // 重新渲染国家标签 + 所有图表
                renderCountryTags(countrySearchInput.value);
                updateAll();
            });

            // 键盘快捷键
            document.addEventListener('keydown', (e) => {
                if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
                if (e.key === 'ArrowRight' && currentYear < maxYear) {
                    if (isPlaying) stopPlay();
                    currentYear++;
                    updateAll();
                } else if (e.key === 'ArrowLeft' && currentYear > minYear) {
                    if (isPlaying) stopPlay();
                    currentYear--;
                    updateAll();
                } else if (e.key === ' ') {
                    e.preventDefault();
                    togglePlay();
                }
            });

            // 标签页切到后台时暂停年份播放，回来后按原状态恢复
            document.addEventListener('visibilitychange', () => {
                if (document.hidden) {
                    if (isPlaying) {
                        stopPlay();
                        playPausedByHidden = true;
                    }
                } else if (playPausedByHidden) {
                    playPausedByHidden = false;
                    startPlay();
                }
            });
        }

        // 初始化语言按钮高亮
        function initLangButtons() {
            const langSwitcher = document.getElementById('langSwitcher');
            langSwitcher.querySelectorAll('.lang-btn').forEach(b => {
                b.classList.toggle('active', b.dataset.lang === langMode);
            });
        }

        // ========== 数据加载 ==========
        function loadData() {
            fetch(getThreeDUrl())
                .then(res => res.json())
                .then(d => {
                    allData = d.data;
                    // 确定年份范围
                    const allYears = new Set();
                    Object.values(d.data).forEach(records => {
                        records.forEach(r => allYears.add(r.Year));
                    });
                    const yearArr = Array.from(allYears).sort((a, b) => a - b);
                    if (yearArr.length > 0) {
                        minYear = yearArr[0];
                        maxYear = yearArr[yearArr.length - 1];
                        currentYear = maxYear;
                    }
                    yearSlider.min = minYear;
                    yearSlider.max = maxYear;
                    yearSlider.value = currentYear;

                    // 筛选默认国家中存在数据的
                    const availableCodes = Object.keys(d.data);
                    DEFAULT_COUNTRIES.forEach(code => {
                        if (!availableCodes.includes(code)) activeCountries.delete(code);
                    });
                    // 至少保留一个
                    if (activeCountries.size === 0) {
                        const first = availableCodes[0];
                        if (first) activeCountries.add(first);
                    }

                    initLangButtons();
                    initCountryTags();
                    initSliderMarks();
                    initCharts();
                    bindEvents();
                    updateAll();

                    // 初始化下载按钮
                    if (typeof DownloadUtil !== 'undefined') {
                        var dlContainer = document.getElementById('globalCompDownloadBtns');
                        if (dlContainer) {
                            DownloadUtil.createButtons(dlContainer, function () {
                                var activeCharts = [];
                                chartDomIds.forEach(function (id) {
                                    if (charts[id] && !charts[id].isDisposed()) {
                                        activeCharts.push(charts[id]);
                                    }
                                });
                                return activeCharts.length ? activeCharts : null;
                            }, {
                                chartType: 'echarts',
                                pageSource: '全球对比分析',
                                getImageName: function () { return '全球对比分析图'; },
                                getPDFName: function () { return '全球对比分析报告'; },
                                getTitleFn: function () { return '全球对比分析报告'; }
                            });
                        }
                    }

                    setTimeout(() => {
                        loadingOverlay.classList.add('hidden');
                    }, 300);
                })
                .catch(err => {
                    console.error('加载数据失败:', err);
                    document.querySelector('.loading-text').textContent = '⚠️ 数据加载失败，请确认后端服务已启动';
                });
        }

        // 启动
        loadData();
    })();
