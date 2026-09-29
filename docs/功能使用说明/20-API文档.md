# 20 · API 文档

## 功能简介

平台内置 FastAPI 自动生成的交互式 API 文档:`/docs`(Swagger UI)与 `/redoc`(ReDoc)。仅管理员导航中可见入口,便于开发者查阅与调试接口规范。

平台所有 JSON 接口遵循**统一响应信封**:`{code, msg, data}`——成功时 `code=200`、业务数据放在 `data`;失败时 `code` 为对应 HTTP 状态码、`msg` 为错误信息。Swagger / ReDoc 中展示的响应结构与运行时真实返回一致(由后端 OpenAPI 定制逻辑保证)。完整字段约定、29 条错误码全表、例外端点清单见 [API_RESPONSE_FORMAT.md](../API_RESPONSE_FORMAT.md)。

## 使用方式

1. 管理员登录后从「管理」分组点击「API 文档」或「ReDoc 文档」进入。
2. `/docs`:Swagger UI,可直接在线试调各接口。
3. `/redoc`:ReDoc,适合阅读接口规范与数据模型。
4. 右上角「Authorize」按钮填入 `Bearer <JWT>` 后,需登录的接口可直接在线调用,无需手动拼请求头。

## Swagger UI 中可以看到什么

- 每个 JSON 接口的 **200 响应都是信封结构** `{code, msg, data}`,`data` 字段内嵌该接口真实的业务 schema(Pydantic 模型)。
- 错误响应按接口真实依赖**精确标注**,不是所有接口都挂一套通用错误码:
  - `401` 未登录:仅出现在需要 `get_current_user` 的接口;
  - `403` 无权限:仅出现在需要 `get_admin_user` 的管理员接口;
  - `429` 限流:仅出现在挂了限流依赖的接口(如登录);
  - `422` 参数校验失败:`data` 为字段级错误数组(字段名、错误类型、错误信息);
  - `500` 服务器内部错误:所有接口统一提供。
- 例外端点(不使用信封,文档中按真实内容类型展示):
  - 遗留 Pydantic 契约接口 `/api/population`、`/api/ranking`、`/api/attribute-series` 直接返回业务字段;
  - 二进制流接口 `/tiles/cog/tiles/{z}/{x}/{y}`(`image/png`)、`/api/v1/download/image`(`image/png`)、`/api/v1/download/pdf`(`application/pdf`)。

## 数据流传递方向

```
管理员浏览器
  │ GET /docs     → FastAPI 渲染 Swagger UI
  │ GET /redoc    → FastAPI 渲染 ReDoc
  │ GET /openapi.json  → OpenAPI schema(文档背后数据源)
  ▼
FastAPI 框架内置生成
  │  汇总所有 APIRouter 的路由、Pydantic schema、依赖
  │  生成 OpenAPI 3.x 原始规范
  ▼
custom_openapi() 后处理(main.py,只改文档不改运行时)
  │  ① 每个 JSON 端点的 200 schema 包进 ApiResponse 信封的 data 字段
  │  ② 遍历路由依赖树,按 get_current_user/get_admin_user/rate_limit 真实依赖
  │     补充 401/403/429,统一 422 为字段错误数组、补 500
  │  ③ 鉴权方案归一为 bearerAuth(Authorize 按钮)
  │  ④ 二进制端点按真实 media type 标注(image/png、application/pdf)
  ▼
Swagger UI / ReDoc 前端渲染
  │  试调时仍走真实接口(带 JWT 鉴权),返回真实 {code,msg,data}
```

## 涉及文件

- 后端:[main.py](file:///d:/trea_hh/population_economy_platform/backend/app/main.py) 的 `custom_openapi()`(OpenAPI schema 后处理;FastAPI 默认提供 /docs、/redoc)
- 信封模型:[schemas/common.py](file:///d:/trea_hh/population_economy_platform/backend/app/schemas/common.py)(`ApiResponse[T]`、`ErrorResponse`、`ValidationErrorResponse`)
- 运行时信封构造:[utils/response.py](file:///d:/trea_hh/population_economy_platform/backend/app/utils/response.py)(`success_response / error_response`)
- 各路由模块的请求 schema:`app/schemas/`
- 规范文档:[API_RESPONSE_FORMAT.md](../API_RESPONSE_FORMAT.md)

> 注意:`custom_openapi()` 只加工发给文档的 schema,不参与请求处理;接口实际响应仍由各路由的 `success_response()` 决定。

## 使用示例

**示例 1:在线调试接口(Swagger UI)**
1. 管理员访问 `/docs`。
2. 点击右上角「Authorize」,输入登录获得的 JWT(格式 `Bearer xxx.xxx.xxx`),点击授权。
3. 展开某个接口(如 `POST /api/v1/auth/login`)。
4. 点击「Try it out」,填写请求体参数。
5. 点击「Execute」,查看实际请求与响应:成功响应体形如 `{"code":200,"msg":"success","data":{...}}`,业务字段一律从 `data` 中取。

**示例 2:阅读接口规范(ReDoc)**
1. 访问 `/redoc`。
2. 左侧目录浏览所有 API 分组(population、economy、auth、community、admin 等)。
3. 点击接口查看参数、信封内 `data` 的结构、可能的错误码与字段校验错误格式。

## 截图说明

API 文档由 FastAPI 自动生成并经 `custom_openapi()` 统一加工,无独立截图。访问入口:
- Swagger UI:`/docs`
- ReDoc:`/redoc`

路由、schema、依赖变化后文档自动更新,无需手动维护接口清单;但新增端点时仍需按 [API_RESPONSE_FORMAT.md](../API_RESPONSE_FORMAT.md) 的 Checklist 使用 `success_response()`,文档与运行时才会保持一致。
