# 04 · 图片 / PDF 下载

## 功能简介

各可视化页面提供「下载为图片（PNG）」与「下载为 PDF 报告」能力。仅登录用户可下载；后端在下载时写入 `DownloadLog` 审计记录，管理员可在「下载日志管理」查看哪位用户下载了什么内容。

## 使用方式

1. 在任意已登录的可视化页面（如人口趋势、预测、经济对比等），点击「下载图片」或「下载 PDF」按钮。
2. 前端将当前图表的 ECharts base64 数据图发送给后端。
3. 后端生成 PNG 或 PDF 文件并以流形式返回，浏览器触发下载。
4. 同时记录：用户 UID、下载类型、内容标识、时间。

## 数据流传递方向

```
浏览器（已登录，带 JWT）
  │ POST /api/v1/download/image   body: {dataUrl: base64, name:..}
  │ POST /api/v1/download/pdf      body: {dataUrl: base64, name:.., title:..}
  ▼
download.py
  │  get_current_user 鉴权 → 取出 uid
  │  _strip_data_url(): base64 → 原始字节
  │  图片：直接返回 PNG 字节
  │  PDF：用 reportlab + SimHei 字体（C:\Windows\Fonts\simhei.ttf）生成中文 PDF
  │  同时：写入 DownloadLog 表（uid、类型 DL_IMAGE/DL_PDF、内容、时间）
  ▼
StreamingResponse 返回文件流 → 浏览器下载
  │
  ▼
DownloadLog（SQLite）── 供管理员「下载日志管理」查询
```

## 涉及文件

- 后端：[download.py](file:///d:/trea_hh/population_economy_platform/backend/app/routers/download.py)
- 数据模型：`app/models/download.py`（`DownloadLog`、`DL_IMAGE`、`DL_PDF`）
- 字体：`C:\Windows\Fonts\simhei.ttf`（PDF 中文渲染）
- 前端调用：`API.DOWNLOAD.IMAGE` / `API.DOWNLOAD.PDF`（config.js）

## 使用示例

**示例 1：下载人口趋势图为 PNG**
1. 在「人口趋势洞察」页面选择地区与指标，等待折线图渲染完成。
2. 点击图表右上角或工具栏的「下载图片」按钮（需已登录）。
3. 浏览器弹出文件保存对话框，文件名为 `人口趋势_<地区>_<时间戳>.png`。
4. 同时后台写入 `DownloadLog` 记录该次下载。

**示例 2：下载 PDF 报告**
1. 在可视化页面点击「下载 PDF」按钮（需登录）。
2. 后端将图表嵌入 PDF（使用 SimHei 字体渲染中文标题）。
3. 浏览器下载 `.pdf` 文件。

**示例 3：管理员查看下载记录**
1. 管理员进入「下载日志管理」页面。
2. 查看所有用户的下载记录，包括用户 UID、下载类型（图片/PDF）、内容标识、时间。
3. 可按类型、用户筛选。

## 截图说明

下载功能分布在各可视化页面中，以下以人口趋势洞察页为例（见 [05 人口趋势洞察截图](screenshots/05-population-insight.png)）：

- ① 图表区：ECharts 渲染的折线图，右上角含下载按钮。
- ② 「下载图片」按钮：生成 PNG 并记录审计日志。
- ③ 「下载 PDF」按钮：生成含中文的 PDF 报告。

管理员查看下载记录见 [18 下载日志管理截图](screenshots/18-admin-downloads.png)。
