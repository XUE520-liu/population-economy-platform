// globe.js
function getColorByPopulation(popInBillions) {
  const maxPop = 15.0;
  const ratio = Math.min(Math.max(popInBillions, 0) / maxPop, 1.0);
  const g = 200 - Math.floor(ratio * 140);
  const b = 200 - Math.floor(ratio * 140);
  return `rgb(230, ${g}, ${b})`;
}

function updateLegend() {
  const legendEl = document.querySelector('.globe-legend');
  if (!legendEl) return;
  const steps = [2, 5, 8, 11, 14];
  let html = '<div style="font-size:0.75rem;">🎨 人口颜色图例（越深越多）</div>';
  steps.forEach(pop => {
    const color = getColorByPopulation(pop);
    html += `<span style="display:inline-block; margin:0 8px;">
               <span style="display:inline-block; width:14px; height:14px; background:${color}; border-radius:2px;"></span>
               ≥${pop}亿
             </span>`;
  });
  legendEl.innerHTML = html;
}

function initGlobe(data) {
  console.log('🌐 地球接收数据:', data);
  if (data.length > 0) {
    console.log('🌐 第一个数据点:', JSON.stringify(data[0]));
  }
  if (!Array.isArray(data)) {
    console.error('地球数据不是数组');
    return;
  }
  const validData = data.filter(d => 
      d && 
      typeof d.lat === 'number' && 
      (typeof d.lng === 'number' || typeof d.lon === 'number') && 
      (d.pop != null || d.population_billion != null) && 
      (!isNaN(d.pop) || !isNaN(d.population_billion)) &&
      (Number(d.pop) >= 0 || Number(d.population_billion) >= 0)
  ).map(d => ({
    lat: d.lat,
    lng: d.lon || d.lng,
    name: d.name,
    pop: Number(d.population_billion) || Number(d.pop) || 0
  }));
  if (validData.length === 0) {
    console.warn('没有有效的地球数据点');
    return;
  }

  const container = document.getElementById('globe-container');
  if (!container) {
    console.warn('地球容器不存在');
    return;
  }
  if (container.clientWidth === 0 || container.clientHeight === 0) {
    console.warn('地球容器尺寸为0，延迟初始化');
    setTimeout(() => initGlobe(validData), 500);
    return;
  }

  if (window.myGlobe) {
    updateGlobe(validData);
    return;
  }

  window.myGlobe = Globe()(container)
    .globeImageUrl('https://cdn.jsdelivr.net/npm/three-globe/example/img/earth-blue-marble.jpg')
    .backgroundImageUrl('https://cdn.jsdelivr.net/npm/three-globe/example/img/night-sky.png')
    .showAtmosphere(true)
    .atmosphereColor('#3a6ea1')
    .atmosphereAltitude(0.25)
    .pointAltitude(0)
    .pointRadius(0.6)
    .pointColor(d => getColorByPopulation(d.pop))
    .pointLabel(d => `${d.name}: ${d.pop.toFixed(1)} 亿`);

  updateGlobe(validData);
  updateLegend();
}

function updateGlobe(data) {
  if (!window.myGlobe) return;
  console.log('原始地球数据:', data);
  const points = data.map(c => ({
    lat: c.lat,
    lng: c.lon || c.lng,
    name: c.name,
    pop: Number(c.population_billion) || Number(c.pop) || 0
  }));
  console.log('转换后地球点:', points);
  window.myGlobe.pointsData(points);
}