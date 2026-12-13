# 知识管理员角色越权回归测试（订单 3024）交付说明

## 做了什么

交付一套内置角色 `knowledge_admin`（知识管理员，org 级）的权限回归测试，核心命题是：该角色在任何会所身份下都拿不到会员与商机数据。

- 参数化用例 `repo/tests/test_role_knowledge_admin.py`：6 个允许项 × 会所 A/B、12 个禁止项 × 会所 A/B，共 36 条；另有 records 跨会所、403 响应体、授予约束等 7 条，合计 43 条。
- 角色矩阵 fixture `repo/tests/fixtures/role_matrix_knowledge_admin.yml`（18 个权限点编码与范围）与种子 `repo/tests/fixtures/probe_seed.py`（1 个虚构集团、会所 A/B、被测员工主会所为 A 且 `user_roles.site_id` 为空、`probe_records` 共 9 条）。
- 替身应用 `repo/tests/fixtures/probe_app.py` 与 `repo/tests/conftest.py`（引擎、种子、客户端、请求头 fixture）。
- JUnit XML 报告 `repo/reports/junit-knowledge-admin.xml` 与 README 用例清单 `repo/README.md`。

全部测试数据为虚构，交付物中不出现客户名称；配置只从环境变量 `DATABASE_URL` 读取；代码以 GitHub 公开仓库交付（`https://github.com/jiaxinchayedan/clawhunt-3024-knowledge-admin-regression`）。

## 逐条验收对照

1) **参数化用例覆盖 6 个允许项与 12 个禁止项，在会所 A、B 两种身份下全部通过**
   怎么满足：`ALLOWED`（`repo/tests/test_role_knowledge_admin.py:17`）与 `FORBIDDEN`（`:26`）固定为订单清单，`SITE_IDS = ["A", "B"]`（`:14`）作为正交维度交叉生成参数，用例 id 形如 `knowledge_admin-<code>-<site>`；`test_allowed_permissions`（`:72`）断言 200，`test_forbidden_permissions`（`:86`）断言 403，失败信息打印角色、权限点、请求会所、期望与实际状态码。6×2 + 12×2 = 36 条。
   证据：本地 `repo/reports/local-pytest.txt` 与远程 `evidence-server/pytest-pg16.log.txt` 中 `pytest -q -k "allowed_permissions or forbidden_permissions"` 均为 `36 passed, 7 deselected`；两份 JUnit XML 中这两组 testcase 条目合计 36 条。

2) **kb.article.write 的 records 探针在两种身份下都返回 9 条**
   怎么满足：`test_kb_article_write_records_span_both_sites`（`:99`）以 `X-Site-Id=A` 与 `X-Site-Id=B` 各请求一次 `/__probe__/kb.article.write/records`，断言 `len(records) == 9`（`:107`，常量 `EXPECTED_RECORDS` 见 `:41`）；除条数外还断言这 9 条的 `site_id` 集合恰好等于 {会所 A, 会所 B}（`:115`，集合相等而非「至少包含」），即结果没有被请求会所收窄。
   证据：两份 JUnit XML 中 `test_kb_article_write_records_span_both_sites` 均无 failure/error；`evidence-server/pg16-db-evidence.txt` 记录 `seeded_records= 9`、`pg_probe_records_rows= 9`、`org_level_grants= 1`。

3) **crm.member.read_basic 返回 403，响应体 error 为 permission_denied**
   怎么满足：`test_crm_member_read_basic_denied`（`:123`）在 A、B 两种身份下各请求一次，断言状态码 403 且 `body["error"] == "permission_denied"`（`:131`），并断言两种身份结果一致。
   证据：两份 JUnit XML 中该用例通过；`:86` 的 24 条禁止项用例中 `crm.member.read_basic` 的 A、B 两条同样为 403。

4) **带 site_id 授予 knowledge_admin 时返回 400**
   怎么满足：`test_org_role_rejects_site_id`（`:139`）向 `POST /iam/user-roles` 提交 `role_code=knowledge_admin` 且 `site_id` 非空，断言状态码 400（`:144`）且 `error == org_role_site_not_allowed`；同一请求把 `site_id` 置空则断言 201。
   证据：两份 JUnit XML 中该用例通过；替身实现见 `repo/tests/fixtures/probe_app.py:306` 与 `:317`。

## 运行与验证

```bash
pip install fastapi uvicorn sqlalchemy pyyaml pytest httpx
export DATABASE_URL='postgresql+psycopg://<user>:***@<host>:55432/clawhunt_3024'   # 可选，缺省 SQLite 内存库
pytest -q --junitxml=reports/junit-knowledge-admin.xml
pytest -q -k "allowed_permissions or forbidden_permissions"
```

已实际执行并留有输出：

- 本地 Python 3.14 + SQLite 内存库：全量 `43 passed, 1 warning in 0.86s`；权限点用例组 `36 passed, 7 deselected, 1 warning in 0.80s`（`repo/reports/local-pytest.txt`）。
- 远程 PostgreSQL 16（库 `clawhunt_3024`，Python 3.12）：全量 `43 passed, 1 warning in 0.88s`；权限点用例组 `36 passed, 7 deselected, 1 warning in 0.71s`（`evidence-server/pytest-pg16.log.txt`，远程代码与本地 md5 一致）。
- JUnit XML：本地 `repo/reports/junit-knowledge-admin.xml` 与远程 `evidence-server/junit-knowledge-admin-pg16.xml` 均为 `tests=43 failures=0 errors=0 skipped=0`，是两次不同运行的产物。
- 库内核对（`evidence-server/pg16-db-evidence.txt`）：表清单为 orgs / sites / users / roles / role_permissions / user_roles / probe_records；提交态 `pg_probe_records_rows= 9`、`org_level_grants= 1`，清理后 `after_cleanup_rows= 0`。

## 已知限制

- `require_permission` 依赖、探针路由 `/__probe__/{code}` 与 `/__probe__/{code}/records`、角色分配接口 `POST /iam/user-roles`、权限点授予表都是按本单矩阵构造的**替身**，不是客户生产代码（订单允许「相关代码未合并时按本单矩阵用 fixture 构造」）。替换位置逐条写在 `repo/README.md` 的「对接点」一节。
- 替身对「未知权限点」与「存在但未授予」返回同样的 403（未命中即抛 `PermissionDeniedError`），因此本单用例不区分这两类拒绝。
- 参数化用例中「响应体 `site` 等于请求会所」只证明请求会所被真实解析，不等于权限按请求会所解析：被测员工持 org 级授予，在任何会所身份下都生效。会所维度对权限判定的约束力由 `test_site_scoped_grant_applies_only_to_its_site`（`:176`）承担。
- `test_matrix_matches_contract`（`:227`）只核对矩阵与订单清单一致，不核对替身实现或权限点注册表。
- 种子表由 `create_all` 自建；SQLite 缺省不校验外键，外键写入顺序在 PostgreSQL 16 上验证（`evidence-server/pg16-db-evidence.txt`：清理后 `after_cleanup_rows= 0`）。

## 回滚方式

本单只新增测试与 fixture，不改动任何既有系统或业务表。回滚即删除 `tests/test_role_knowledge_admin.py`、`tests/conftest.py`、`tests/fixtures/` 下四个文件与 `reports/` 下的报告，或在版本库中 `git revert` 对应提交；测试库中的表与数据由 fixture 在独立事务中创建并回滚，结束后不留业务数据。
