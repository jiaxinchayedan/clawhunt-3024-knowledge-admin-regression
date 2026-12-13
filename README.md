# 【S2-IAM-028】knowledge_admin 角色越权回归测试

订单 3024 交付物。测试角色：内置角色 `knowledge_admin`（知识管理员，org 级）。
全部测试数据为虚构（虚构集团、会所 A/B、「知识管理测试员（虚构）」），不含任何真实企业或个人信息。

## 目录

```
tests/test_role_knowledge_admin.py            用例
tests/conftest.py                             引擎 / 种子 / 替身应用 / 客户端 fixture
tests/fixtures/role_matrix_knowledge_admin.yml 角色矩阵种子（权限点与范围）
tests/fixtures/probe_seed.py                  种子写入（org / sites / users / user_roles / probe_records）
tests/fixtures/probe_app.py                   替身应用（require_permission、探针路由、角色分配接口）
reports/junit-knowledge-admin.xml              JUnit XML 测试报告
```

## 运行与测试命令

```bash
pip install fastapi uvicorn sqlalchemy pyyaml pytest httpx   # 均为本地依赖，无境外 SDK
export DATABASE_URL='postgresql+psycopg://<user>:***@<host>:55432/clawhunt_3024'  # 可选，缺省 SQLite 内存库；口令来自运行环境，不写入仓库
pytest -q --junitxml=reports/junit-knowledge-admin.xml
pytest -q -k "allowed_permissions or forbidden_permissions"   # 单独核验 36 条权限点用例
```

配置只从环境变量读取（`DATABASE_URL`），代码中不含任何密钥。

## 用例清单

| 用例 | 参数化 | 断言 |
|---|---|---|
| `test_allowed_permissions` | 6 个允许项 x 会所 A/B = 12 条，id `knowledge_admin-<code>-<site>` | `GET /__probe__/{code}` 返回 200，且响应体 `site` 等于本次请求所用会所 |
| `test_forbidden_permissions` | 12 个禁止项 x 会所 A/B = 24 条，id 同上 | 返回 403，且响应体 `site` 等于本次请求所用会所 |
| `test_kb_article_write_records_span_both_sites` | 无（内部循环 A、B 两种身份） | `/__probe__/kb.article.write/records` 两种身份下 `len(records) == 9`，且 9 条记录的 `site_id` 集合恰好等于 `{会所 A, 会所 B}`（集合相等，不是「至少包含」） |
| `test_crm_member_read_basic_denied` | 无（内部循环 A、B） | 403 且 `body["error"] == "permission_denied"`，两种身份结果一致 |
| `test_org_role_rejects_site_id` | 无 | `POST /iam/user-roles` 带 site_id 返回 400 且 `error == org_role_site_not_allowed`；site_id 置空返回 201 |
| `test_site_scoped_grant_applies_only_to_its_site` | 无 | 带 `site_id` 的授予：请求会所一致返回 200，另一会所返回 403 且 `error == permission_denied` |
| `test_org_level_grant_applies_to_both_sites` | 无 | org 级授予（`site_id` 为空）在会所 A、B 下都返回 200 |
| `test_require_permission_dependency_fixed_code` | 无（内部循环 A、B） | 走 `require_permission(code)` 的固定权限点路由：`kb.article.read` 200、`crm.member.read_basic` 403 且 `error == permission_denied` |
| `test_matrix_matches_contract` | 无 | 只核对 `role_matrix_knowledge_admin.yml` 与本单订单清单（用例参数表）一致、角色 `org_level` 为 true；**不核对**替身实现（`probe_app.py`）或权限点注册表 |

合计 43 条，其中权限点用例 36 条（`-k "allowed_permissions or forbidden_permissions"`）。

允许项：`kb.article.read`、`kb.article.write`、`kb.article.publish`、`kb.sop.manage`、`ai.review.approve`（范围 org）、`ai.assistant.use`（范围 self）。
禁止项：`crm.member.read_basic`、`crm.member.read`、`crm.export`、`opp.demand.read`、`lead.prospect.read`、`front.visitor.read`、`space.booking.read`、`event.manage`、`dash.site.read`、`dash.exec.read`、`iam.user.read`、`sys.config.manage`。

失败信息格式：`role=... permission=... site=... expected=... actual=... body=...`。

关于会所维度的两条断言，读法不同，不要混为一谈：

- 参数化用例里「响应体 `site` 等于本次请求所用会所」这条断言，证明的是**请求会所被真实解析**（防止「一律按主会所解析」也能全绿）。它**不等于**「权限按请求会所解析」：被测员工持 org 级授予，在任何会所身份下都生效，所以该断言本身不约束权限判定。
- 会所维度对**权限判定**的约束力由 `test_site_scoped_grant_applies_only_to_its_site` 一条用例承担（带 `site_id` 的授予在另一会所必须 403）。

## fixture 构造了哪些尚未合并的代码

本单不包含权限点注册表本身、`require_permission` 依赖实现、知识库业务接口与角色分配接口实现。
下列三样按本单权限矩阵在 `tests/fixtures/probe_app.py` 中构造为**替身**，不是客户生产代码：

| 替身 | 位置 | 行为（按本单矩阵） |
|---|---|---|
| `require_permission(code)` | `probe_app.py` | 固定权限点形态，权限点写死在依赖里；由两条字面路径 `GET /__probe__/fixed/kb.article.read` 与 `GET /__probe__/fixed/crm.member.read_basic` 使用（无 `{code}` 路径参数，见 `test_require_permission_dependency_fixed_code`） |
| `require_path_permission()` | `probe_app.py` | 路径参数形态，权限点取自路径参数 `code`；由 `/__probe__/{code}` 与 `/__probe__/{code}/records` 使用。两者共用同一解析逻辑：从 `user_roles` + `role_permissions` 解析权限；授予 `site_id` 为空视为 org 级，任何会所身份都生效；带 `site_id` 的授予仅在请求会所一致时生效（由 `test_site_scoped_grant_applies_only_to_its_site` 与 `test_org_level_grant_applies_to_both_sites` 覆盖）；未命中抛 `PermissionDeniedError`，应用层统一返回 403 且 `error=permission_denied` |
| `GET /__probe__/{code}` | `probe_app.py` | 命中返回 200；未命中 403；响应体回显解析到的会所 `site`（参数化用例断言它等于请求所用的 A/B） |
| `GET /__probe__/fixed/kb.article.read`、`GET /__probe__/fixed/crm.member.read_basic` | `probe_app.py` | 两条字面路径的固定权限点路由（没有 `{code}` 路径参数），依赖为 `require_permission(code)`，权限点写死在依赖里，仅用于证明该依赖有真实调用点 |
| `GET /__probe__/{code}/records` | `probe_app.py` | scope=org 返回本 org 全部未软删记录（两个会所共 9 条）；scope=self 只返回本人记录 |
| `POST /iam/user-roles` | `probe_app.py` | org 级角色带 `site_id` 授予返回 400 `org_role_site_not_allowed`；site_id 置空返回 201 |

种子（`probe_seed.py` + `role_matrix_knowledge_admin.yml`）：1 个虚构集团、会所 A 与 B、被测员工
「知识管理测试员（虚构）」主会所为 A 并被授予 org 级 `knowledge_admin`（`user_roles.site_id` 为空）、
会所 A 同事 1 人、会所 B 同事 1 人；`probe_records` 共 9 条：会所 A 本人 3 条、会所 A 同事 3 条、会所 B 3 条。

请求身份由请求头 `X-Site-Id`（会所编码 A/B）与 `X-User-Id`（缺省取被测员工）指定。

## 对接点（替换位置）

1. `require_permission`：生产实现合并后，把 `tests/fixtures/probe_app.py` 中的 `require_permission`（固定权限点，由字面路径 `/__probe__/fixed/kb.article.read` 与 `/__probe__/fixed/crm.member.read_basic` 使用）/ `require_path_permission`（路径参数形态，由 `/__probe__/{code}` 与 `/__probe__/{code}/records` 使用）换成生产依赖，`conftest.py` 的 `client` fixture 改为挂载生产 app。
2. 探针路由：生产 `/__probe__/{code}` 与 `/__probe__/{code}/records` 合并后，删除 `probe_app.py` 中同名路由，保留测试文件不变。
3. 角色分配接口：`POST /iam/user-roles` 合并后替换为生产路径（若路径不同，只改 `test_org_role_rejects_site_id` 中的 URL 与请求体字段名）。
4. 权限点注册表：生产注册表合并后，用它校验 `role_matrix_knowledge_admin.yml` 的 18 个权限点编码。
5. 表结构：`probe_app.py` 的模型仅为测试自建（`create_all`），生产表结构由 Alembic 迁移管理时，种子改为写入生产表。

## 测试结果（真实运行）

| 环境 | 命令 | 结果 |
|---|---|---|
| 本地 Python 3.14 + SQLite 内存库 | `pytest -q --junitxml=reports/junit-knowledge-admin.xml` | 43 passed，见 `reports/local-pytest.txt` |
| 本地 | `pytest -q -k "allowed_permissions or forbidden_permissions"` | 36 passed, 7 deselected |
| 远程 PostgreSQL 16（`clawhunt_3024`，Python 3.12） | 见下方复现命令 | 43 passed / 36 passed，见交付目录 `evidence-server/` |

远程 PostgreSQL 16 复现命令（凭据用占位符；真实口令来自 `clawhunt-pg16` 容器环境变量 `POSTGRES_PASSWORD`，不写入仓库或任何交付文件）：

```bash
export DATABASE_URL='postgresql+psycopg://<user>:***@<host>:55432/clawhunt_3024'
<remote>/clawhunt-3024/venv/bin/python -m pytest -q --junitxml=reports/junit-knowledge-admin.xml
<remote>/clawhunt-3024/venv/bin/python -m pytest -q -k "allowed_permissions or forbidden_permissions"
```

`reports/junit-knowledge-admin.xml` 是**本地 SQLite 运行**的产物；`evidence-server/junit-knowledge-admin-pg16.xml`
是**远程 PostgreSQL 16 的另一次运行**的产物。两者是两次不同运行，不要混用。

JUnit XML：本地 `tests=43 failures=0 errors=0 skipped=0`；远程 PG16 `tests=43 failures=0 errors=0 skipped=0`。

## 已知事项

- SQLite 缺省不校验外键，本地跑通不代表外键顺序正确；`probe_seed.py` 中先 flush 用户再写记录。
- 每个用例在独立事务中执行并回滚，测试结束后 `clawhunt_3024` 中不残留业务数据。

## 数据范围与金额约定

业务表统一含 `id`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）；本单不涉及金额字段。
