# evidence-server/ 说明

本目录是订单 3024 的**远程 PostgreSQL 16 实跑证据**，与 `repo/reports/`（本地 SQLite 运行）不是同一次运行，不要混用。

| 文件 | 内容 |
|---|---|
| `junit-knowledge-admin-pg16.xml` | 远程 PG16 上 `pytest -q --junitxml=reports/junit-knowledge-admin.xml` 的 JUnit XML（tests=43 failures=0 errors=0 skipped=0） |
| `pytest-pg16.log.txt` | 远程两次 pytest 运行的终端输出（全量 43 passed；`-k "allowed_permissions or forbidden_permissions"` 36 passed, 7 deselected） |
| `pg16-db-evidence.txt` | 远程 PG16 表清单与提交态种子核验（9 条 probe_records，清理后 0 行） |

脱敏说明：

- `junit-knowledge-admin-pg16.xml` 由**远程运行生成**；其 testsuite 属性 `hostname` 原为远程服务器真实主机名，**已脱敏**为中性占位 `remote-host`（未改动任何 testcase 名称、时间、tests/failures/errors/skipped 数值）。
  说明：占位符未使用带尖括号的写法，是因为尖括号放在 XML 属性值里会让文件不再是良构 XML。
- 服务器 IP、root 家目录路径在所有文件中均以 `<host>` / `<remote>` 占位；真实口令取自容器环境变量，未写入任何交付文件。
- 本地那份 `repo/reports/junit-knowledge-admin.xml` 的 `hostname` 属性原为本机机器名，同样已中性化为 `local-host`（未改动任何 testcase 名称、时间与统计数值）；`repo/reports/local-pytest.txt` 已由 UTF-16 转为 UTF-8。
