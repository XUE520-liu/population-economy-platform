import matplotlib.pyplot as plt
import numpy as np
import os

plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

test_data = [
    {"name": "获取地区列表", "latency": 7.12, "category": "人口数据"},
    {"name": "获取人口数据", "latency": 9.04, "category": "人口数据"},
    {"name": "获取人口排名", "latency": 3.06, "category": "人口数据"},
    {"name": "获取属性序列", "latency": 4.02, "category": "人口数据"},
    {"name": "获取多指标", "latency": 9.08, "category": "人口数据"},
    {"name": "获取地球数据", "latency": 21.17, "category": "人口数据"},
    {"name": "获取可预测国家", "latency": 17.59, "category": "ML预测"},
    {"name": "训练模型", "latency": 52.25, "category": "ML预测"},
    {"name": "人口预测", "latency": 8.04, "category": "ML预测"},
    {"name": "SHAP分析", "latency": 24.8, "category": "ML预测"},
    {"name": "经济国家列表", "latency": 1.52, "category": "经济数据"},
    {"name": "经济指标列表", "latency": 1.51, "category": "经济数据"},
    {"name": "国家多指标", "latency": 8.58, "category": "经济数据"},
    {"name": "经济趋势", "latency": 4.02, "category": "经济数据"},
    {"name": "经济摘要", "latency": 3.01, "category": "经济数据"},
    {"name": "经济预测", "latency": 3.11, "category": "经济数据"},
    {"name": "获取3D数据", "latency": 89.23, "category": "可视化"},
]

categories = {"人口数据": "#3498db", "ML预测": "#e74c3c", "经济数据": "#2ecc71", "可视化": "#9b59b6"}

fig, axes = plt.subplots(2, 2, figsize=(20, 14))
ax1, ax2, ax3, ax4 = axes.flatten()

names = [d["name"] for d in test_data]
latencies = [d["latency"] for d in test_data]
colors = [categories[d["category"]] for d in test_data]

bars = ax1.barh(names, latencies, color=colors)
ax1.set_xlabel('响应时间 (ms)', fontsize=12)
ax1.set_title('API响应时间对比', fontsize=16, fontweight='bold')
ax1.grid(True, axis='x', alpha=0.3)
for bar in bars:
    width = bar.get_width()
    ax1.text(width + 0.5, bar.get_y() + bar.get_height()/2,
             f'{width:.2f}ms', va='center', fontsize=9)

concurrent_data = [
    {"name": "/api/locations", "min": 10.15, "avg": 19.25, "max": 23.83},
    {"name": "/api/attribute-series", "min": 25.23, "avg": 34.23, "max": 36.9},
    {"name": "/api/economy/trend", "min": 4.52, "avg": 11.14, "max": 15.21},
]

bar_width = 0.25
x = np.arange(len(concurrent_data))
ax2.bar(x - bar_width, [d["min"] for d in concurrent_data], bar_width, label='最小', color='#27ae60')
ax2.bar(x, [d["avg"] for d in concurrent_data], bar_width, label='平均', color='#3498db')
ax2.bar(x + bar_width, [d["max"] for d in concurrent_data], bar_width, label='最大', color='#e74c3c')
ax2.set_xticks(x)
ax2.set_xticklabels([d["name"] for d in concurrent_data], rotation=15, fontsize=10)
ax2.set_ylabel('响应时间 (ms)', fontsize=12)
ax2.set_title('并发10请求性能测试', fontsize=16, fontweight='bold')
ax2.legend()
ax2.grid(True, axis='y', alpha=0.3)

train_data = [
    {"name": "首次训练JPN", "latency": 59.53},
    {"name": "缓存后训练JPN", "latency": 75.44},
]
ax3.bar([d["name"] for d in train_data], [d["latency"] for d in train_data], 
        color=['#e74c3c', '#3498db'])
ax3.set_ylabel('训练时间 (ms)', fontsize=12)
ax3.set_title('模型训练性能', fontsize=16, fontweight='bold')
ax3.grid(True, axis='y', alpha=0.3)

load_data = [
    {"name": "人口数据(33592行)", "latency": 814.47},
    {"name": "经济数据(14416行)", "latency": 21.73},
]
ax4.bar([d["name"] for d in load_data], [d["latency"] for d in load_data], 
        color=['#9b59b6', '#f39c12'])
ax4.set_ylabel('加载时间 (ms)', fontsize=12)
ax4.set_title('数据加载性能', fontsize=16, fontweight='bold')
ax4.grid(True, axis='y', alpha=0.3)

fig.suptitle('人口与经济数据分析平台 - 性能测试报告', fontsize=22, fontweight='bold', y=0.98)

from matplotlib.patches import Patch
legend_elements = [Patch(facecolor=color, label=cat) for cat, color in categories.items()]
fig.legend(handles=legend_elements, loc='upper center', bbox_to_anchor=(0.5, 0.94), ncol=4, fontsize=12)

fig.text(0.5, 0.02, f'测试时间: 2026-07-09 00:55:43 | 测试地址: http://127.0.0.1:8000 | 平均响应时间: 15.71ms | 成功率: 100%', 
         ha='center', fontsize=11, color='gray')

output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_results")
os.makedirs(output_dir, exist_ok=True)
output_path = os.path.join(output_dir, "performance_test_report.png")
plt.tight_layout(rect=[0, 0.05, 1, 0.95])
plt.savefig(output_path, dpi=150, bbox_inches='tight')
print(f"性能测试报告已保存到: {output_path}")