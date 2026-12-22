        // ---------- 全局变量 ----------
        let map = null;
        let currentLayer = null;

        // 国家视图配置（中心经纬度 + 缩放）— Leaflet uses [lat, lon]
        const views = {
            china:   { center: [39.90923, 116.397428], zoom: 5 },
            usa:     { center: [37.09024, -95.712891], zoom: 4 },
            russia:  { center: [61.52401, 105.318756], zoom: 3 },
            uk:      { center: [55.378051, -3.435973], zoom: 6 },
            france:  { center: [46.227638, 2.213749], zoom: 6 }
        };

        // ---------- 核心函数 ----------
        function initMap() {
            if (typeof L === 'undefined') {
                document.getElementById('status').innerHTML = 'Leaflet 未加载';
                return;
            }
            document.getElementById('status').innerHTML = '地图加载中...';

            const defaultView = views.china;
            map = L.map('map', {
                center: defaultView.center,
                zoom: defaultView.zoom,
                zoomControl: true,
                attributionControl: false,
                minZoom: 2,
                maxZoom: 7
            });

            // Gaode tile layer (keyless public endpoint)
            L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=2&style=8&x={x}&y={y}&z={z}', {
                subdomains: ['1', '2', '3', '4'],
                maxZoom: 7
            }).addTo(map);

            document.getElementById('status').innerHTML = '地图已就绪';
            addPopulationLayer('china');
        }

        // 添加人口密度图层
        function addPopulationLayer(country) {
            if (!map) {
                console.warn('地图未就绪，稍后重试');
                return;
            }

            if (currentLayer) {
                map.removeLayer(currentLayer);
                currentLayer = null;
            }

            const urlTemplate = getTileUrl('{z}', '{x}', '{y}', country);

            currentLayer = L.tileLayer(urlTemplate, {
                opacity: 0.8,
                maxZoom: 7
            });
            currentLayer.addTo(map);

            document.getElementById('status').innerHTML = '当前显示: ' + country;
        }

        // 切换国家
        window.switchCountry = function(country) {
            if (!map) {
                alert('地图尚未加载完成，请稍后');
                return;
            }
            const view = views[country];
            if (!view) {
                console.warn('未知国家:', country);
                return;
            }

            document.getElementById('status').innerHTML = '切换到 ' + country + '...';
            map.setView(view.center, view.zoom);
            setTimeout(function() {
                addPopulationLayer(country);
            }, 200);
        };

        // 页面加载完成后初始化
        window.onload = function() {
            initMap();
        };

        if (document.readyState === 'complete') {
            initMap();
        }
