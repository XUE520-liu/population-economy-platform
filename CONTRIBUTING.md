# 贡献指南

感谢参与「人口与经济数据分析平台」。本仓库按企业级工程标准维护，提交前请确认
符合下列约定，详细信息见对应文档。

| 主题 | 文档 |
|---|---|
| 目录结构、分层依赖、命名、提交规范 | [docs/development/开发规范.md](docs/development/开发规范.md) |
| 环境搭建、常用命令、调试、常见坑 | [docs/development/开发指南.md](docs/development/开发指南.md) |
| 模块边界、设计取舍、演进路线 | [docs/architecture/架构说明.md](docs/architecture/架构说明.md) |
| 容量上限与扩容触发条件 | [docs/architecture/ADR-001-容量与扩展策略.md](docs/architecture/ADR-001-容量与扩展策略.md) |
| 部署、备份恢复、监控告警、应急 | [docs/ops/运维手册.md](docs/ops/运维手册.md) |
| 统一响应信封契约 | [docs/API_RESPONSE_FORMAT.md](docs/API_RESPONSE_FORMAT.md) |

---

## 快速开始

```powershell
cd d:\trea_hh\population_economy_platform
python -m pip install -r requirements.lock -r requirements-dev.txt
pip check
Copy-Item .env.example .env          # 填好 JWT_SECRET_KEY
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

自检：`curl.exe http://127.0.0.1:8000/healthz` 返回 `{"status":"ok"}`。

---

## 提交前必过

```powershell
cd backend
python -m unittest discover -s tests -t .   # 全量用例必须全绿
cd ..
ruff check backend                          # 静态检查
black --check backend/app                   # 格式检查

# 改动 models/ 或 migrations/ 时额外执行
powershell -ExecutionPolicy Bypass -File deploy\migrate_drill.ps1

# 改动 requirements.txt 时额外执行
cd backend; python scripts/lock_deps.py; cd ..
```

可选：`pre-commit install` 后由钩子自动执行基础检查。

---

## 提交信息

采用 Conventional Commits，一次提交只做一件事：

```text
feat(community): 新增举报工单批量处理接口
fix(auth): 修正 refresh token 版本校验
refactor(core): 拆解 main.py 为装配层模块
docs(ops): 补充告警阈值说明
```

---

## Pull Request 检查清单

- [ ] 变更范围与标题一致，未夹带无关改动
- [ ] 新增/修改的公共函数有类型注解与 docstring
- [ ] 错误通过统一异常链路返回，未手工拼 `{code, msg}` 字典
- [ ] 新增配置同步 `.env.example` 与运维手册
- [ ] 补了测试（正常 / 边界 / 异常），本地用例全绿
- [ ] 未提交 `.env`、数据库文件、密钥、模型缓存等运行时产物
- [ ] 涉及改动的文档已同步更新

---

## 代码红线

1. 不得在 `routers/` 里直接写 SQL 或直接读 CSV，统一走 `services/`。
2. 不得反向依赖（`services` → `routers`、`models` → `services`）。
3. 不得随意调整中间件与静态挂载顺序（分别由 `app/middleware.py`、
   `app/routes_aux.py` 单点控制）。
4. 不得在日志中输出口令、令牌、密钥等敏感信息。
5. 不得绕过 Alembic 直接改生产库表结构。

---

## 许可

提交即表示同意以仓库根目录 [LICENSE](LICENSE) 的条款授权本项目使用你的贡献。
