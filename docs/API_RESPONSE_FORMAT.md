# API 响应格式规范

> 适用范围:人口与经济数据分析平台后端所有 JSON 接口(FastAPI,单端口 `8000`)
>
> 相关代码:[`app/utils/response.py`](../backend/app/utils/response.py)、[`app/utils/exceptions.py`](../backend/app/utils/exceptions.py)、[`app/main.py`](../backend/app/main.py)(全局异常处理与 OpenAPI 定制)

## 1. 统一响应信封

除二进制流和少数遗留端点外(见第 6 节),所有接口的响应体均为如下三字段结构:

```json
{
  "code": 200,
  "msg": "success",
  "data": { }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `code` | integer | 业务状态码,与 HTTP 状态码一致(成功 200,错误为 4xx/5xx) |
| `msg` | string | 人类可读提示;成功为 `"success"`,业务错误为中文描述 |
| `data` | any / null | 业务负载,可以是对象、数组、标量或 `null` |

## 2. 成功响应

端点直接返回 `success_response(...)`:

```python
from app.utils.response import success_response

@router.get("/countries")
async def list_countries():
    return success_response(data={"countries": get_countries()})
```

请求与响应示例:

```bash
curl -s http://localhost:8000/api/economy/countries
```

```json
{
  "code": 200,
  "msg": "success",
  "data": {
    "countries": ["China", "India", "United States"]
  }
}
```

`data` 也可以是数组或标量:

```json
{ "code": 200, "msg": "success", "data": [{"key": "GDP_current_USD", "label": "GDP (当前美元)"}] }
```

## 3. 错误响应

**不要手写错误信封**。抛出异常,由 [`app/main.py`](../backend/app/main.py) 中的全局处理器统一转换。

### 3.1 异常流转

| 抛出方式 | 处理器 | HTTP / code | `data` 内容 |
|----------|--------|-------------|-------------|
| `raise_error(ErrorCode.X)`(底层抛 `AuthException`) | `auth_exception_handler` | 取 ErrorCode 中的 code | 可选附加详情 |
| `raise HTTPException(status_code=404, detail="...")` | `http_exception_handler` | status_code | `null` |
| Pydantic 请求参数校验失败(`ValidationError`) | `validation_exception_handler` | 422 | `[{"field": "...", "message": "..."}]` |
| 任何未捕获 `Exception` | `global_exception_handler` | 500,msg 固定为 `"服务器内部错误"`,详情写日志 | `null` |

业务错误推荐写法:

```python
from app.utils.exceptions import ErrorCode, raise_error

if user is None:
    raise_error(ErrorCode.ACCOUNT_NOT_FOUND)
# -> HTTP 404
# {"code": 404, "msg": "账号不存在", "data": null}
```

携带额外详情:

```python
raise_error(ErrorCode.PARAM_ERROR, data={"reason": "uid 必须为 8 位数字"})
```

### 3.2 参数校验错误示例(422)

```json
{
  "code": 422,
  "msg": "参数校验失败",
  "data": [
    { "field": "body -> email", "message": "value is not a valid email address" }
  ]
}
```

## 4. 状态码速查

| code | 语义 | 典型场景 |
|------|------|----------|
| 200 | 成功 | 所有正常请求 |
| 400 | 请求错误 | 参数/验证码/管理员密钥/格式错误 |
| 401 | 未认证 | 未登录、令牌无效或过期、令牌已失效 |
| 403 | 禁止访问 | 账号被封禁、非管理员访问管理接口 |
| 404 | 资源不存在 | 账号、数据文件、地区不存在 |
| 409 | 冲突 | 邮箱已注册 |
| 422 | 参数校验失败 | 请求体/查询参数类型或约束不满足 |
| 429 | 限流 | 验证码 60 秒重发、登录失败锁定、IP 限流 |
| 500 | 服务器内部错误 | 未预期异常(兜底,详情见服务端日志) |
| 502 | 上游服务失败 | SMTP 验证码邮件发送失败 |

## 5. ErrorCode 全表

定义于 [`app/utils/exceptions.py`](../backend/app/utils/exceptions.py) 的 `ErrorCode` 类:

| 常量 | code | msg |
|------|------|-----|
| `CAPTCHA_INVALID` | 400 | 验证码无效或已失效 |
| `CAPTCHA_EXPIRED` | 400 | 验证码已过期 |
| `CAPTCHA_SEND_TOO_FREQUENT` | 429 | 验证码发送过于频繁,请60秒后重试 |
| `EMAIL_SEND_FAILED` | 502 | 验证码邮件发送失败,请稍后重试或联系管理员 |
| `PASSWORD_MISMATCH` | 401 | 邮箱或密码错误 |
| `OLD_PASSWORD_MISMATCH` | 400 | 原密码不正确 |
| `PASSWORD_SAME_AS_OLD` | 400 | 新密码不能与原密码相同 |
| `PASSWORD_CHANGE_TOO_FREQUENT` | 429 | 密码每30天仅可修改一次 |
| `ACCOUNT_NOT_FOUND` | 404 | 账号不存在 |
| `ACCOUNT_ALREADY_EXISTS` | 409 | 该邮箱已被注册 |
| `ACCOUNT_BANNED` | 403 | 账号已被封禁 |
| `ACCOUNT_LOCKED` | 429 | 登录失败次数过多,请稍后再试 |
| `EMAIL_FORMAT_INVALID` | 400 | 邮箱格式不正确 |
| `PASSWORD_FORMAT_INVALID` | 400 | 密码格式不符合要求 |
| `NOT_LOGGED_IN` | 401 | 请先登录 |
| `PERMISSION_DENIED` | 403 | 权限不足 |
| `TOKEN_EXPIRED` | 401 | 登录已过期,请重新登录 |
| `TOKEN_INVALID` | 401 | 令牌无效 |
| `TOKEN_VERSION_MISMATCH` | 401 | 登录状态已变更,请重新登录 |
| `TOKEN_BLACKLISTED` | 401 | 令牌已失效 |
| `SECRET_KEY_INVALID` | 400 | 管理员密钥无效 |
| `SECRET_KEY_DISABLED` | 400 | 管理员密钥已失效 |
| `SECRET_KEY_USED` | 400 | 管理员密钥已被使用 |
| `RATE_LIMITED` | 429 | 请求过于频繁,请稍后再试 |
| `CREDIT_LEVEL_INVALID` | 400 | 诚信等级必须为0、1或2 |
| `STATUS_INVALID` | 400 | 状态值必须为0或1 |
| `UID_NOT_FOUND` | 404 | 用户不存在 |
| `ALREADY_ADMIN` | 400 | 您已经是管理员 |
| `PARAM_ERROR` | 400 | 参数错误 |

## 6. 不使用信封的端点

以下端点**不包装**,消费方按原始形态解析:

### 6.1 二进制流

| 方法 | 路径 | Content-Type |
|------|------|--------------|
| GET | `/tiles/cog/tiles/{z}/{x}/{y}` | `image/png` |
| POST | `/api/v1/download/image` | 图片流 |
| POST | `/api/v1/download/pdf` | `application/pdf` |

### 6.2 遗留 Pydantic `response_model` 端点

这些端点直接返回 Pydantic 模型(无 `code/msg/data` 外层),为兼容既有消费方与 OpenAPI 契约,保持不变:

| 方法 | 路径 | 顶层字段 |
|------|------|----------|
| GET | `/api/population` | `time`、`population`、`peaks`、`troughs`、`unit` |
| GET | `/api/ranking` | `ranking: [...]` |
| GET | `/api/attribute-series` | `location`、`attribute`、`time`、`values`、`peaks`、`troughs`、`unit` |

> 新增接口**不得**再使用这种裸模型形态,统一走信封。

## 7. 前端消费约定

### 7.1 Axios

Axios 将 HTTP body 放在 `response.data`,业务负载在信封的 `data` 中,因此多一层:

```javascript
const { data: body } = await axios.get('/api/locations');
if (body.code !== 200) {
  alert(body.msg);
  return;
}
const locations = body.data.locations;
```

### 7.2 原生 fetch

```javascript
const body = await fetch(API.POPULATION.LOCATIONS).then(r => r.json());
if (body.code !== 200) throw new Error(body.msg);
const locations = body.data.locations;
```

### 7.3 422 错误的 data 是数组

```javascript
catch (e) {
  if (e.response?.data?.code === 422) {
    e.response.data.data.forEach(err => console.warn(err.field, err.message));
  }
}
```

> 所有接口路径统一维护在 [`frontend/js/config.js`](../frontend/js/config.js) 的 `API` 对象中,禁止在页面里硬编码 `/api/...`。

## 8. 新增端点 Checklist

1. `from app.utils.response import success_response`
2. 成功:`return success_response(data=...)`
3. 业务错误:`raise_error(ErrorCode.X, data=...)`;资源不存在等简单错误用 `raise HTTPException(status_code=..., detail="...")`
4. 不要返回裸 `dict` / `list`,不要手写 `{"code": 200, ...}`
5. 二进制下载端点返回 `StreamingResponse` / `Response`,不包装
6. 启动后在 Swagger UI(`/docs`)确认该端点的 200 响应显示为信封结构
7. 前端使用 `API.*` 配置路径,按第 7 节方式解包 `body.data`
