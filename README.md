# 小黄账（Yellow Ledger）· 智能记账 Web 应用

> 多用户智能记账应用：自然语言一句话记多笔收支 + 个人/共享账本 + 多币种收支与退款 + 预算预警 + 财务统计 + AI 财务助手。
> 依据《小黄账_产品需求与开发设计文档 V1.0》实现：**AI 负责理解与表达，后端负责校验与计算，用户负责最终确认**。

![首页](docs/screenshots/02-dashboard.png)

## 1. 已实现功能

| 模块 | 能力 |
| --- | --- |
| 认证与用户 | 邀请码注册、用户名/邮箱登录、JWT 访问令牌 + 刷新令牌旋转、登出/改密/禁用后令牌立即失效、Argon2id 密码哈希、个人资料与偏好设置 |
| 账本与成员 | 个人账本（注册自动创建）、共享账本、邀请码邀请成员（可过期/限次数/可撤销）、角色权限（所有者/管理员/普通成员/只读成员）、按授权修改他人账单、管理成员、退出账本、所有权转移、账本软删除 |
| 分类 | 每账本 18 个系统预设分类（11 支出 + 7 收入，图标与颜色）、自定义分类增删改查/停用、系统或已引用分类不可删只能停用、分类类型必须与交易类型兼容 |
| 收支与退款 | 支出/收入/退款、多币种、交易日期与备注、编辑、软删除、恢复、完整审计（创建/修改/删除/恢复，操作人、前后变更、快照）、**退款必须关联原支出且不得超过累计可退款余额**、批量保存整单原子性 |
| 智能记账 | 本地规则解析 + 可选大模型补全的 Hybrid 解析：多笔拆分、收支混合、相对日期（今天/昨天/N天前/上周五等）、多币种按币种分别汇总、模糊金额确认、缺少金额不猜测、退款自动关联原支出、纠正语句（“不是30，是20”/“把今天午餐从25元改为20元”）走修改而不新增、目标模糊时请求澄清；解析结果进入**待确认草稿**（默认 30 分钟过期），用户可改可删，确认时后端全量复核后一次写入 |
| 预算管理 | 日/周/月/自定义周期，总预算与分类预算（子维度，不重复累加），同账本+分类+币种+周期重叠校验；使用率 80% 黄 / 90% 橙 / 100% 红；按阈值发送预算预警/超支通知（同预算同周期同级别去重）；退款计入退款发生周期；按币种隔离；预测按当前日均线性推算且周期开始/无消费时不预测 |
| 统计分析 | 净支出 = 支出 − 退款，结余 = 收入 − 净支出；按日/周/月趋势、分类占比、周期对比（等长上期/周环比/月环比/年同比）、成员统计；多币种按**明确汇率快照**换算（直接汇率或反向汇率，不做三角换算），缺失汇率绝不假设为 1 并以原币种单独展示 |
| AI 财务助手 | 8 类典型问题的受控查询（本月花了多少、指定分类支出、分类占比、哪一天最高、预算剩余、月底预测、环比变化、消费总结），回答附带结构化统计事实；大模型只负责基于事实润色，失败自动降级模板；多轮会话持久化 |
| 周报 / 月报 | 基于统计事实生成收支总览、分类结构、上期对比、预算执行、异常增长分类、最大单笔支出与规则化建议；可回看历史报告 |
| 通知 | 预算预警、预算超支、成员加入、角色调整、所有权转移等站内通知，未读角标、单条已读、全部已读 |
| 导出 | 账单 CSV 导出（UTF-8 BOM 方便 Excel 打开），支持与列表相同的筛选条件 |
| 管理后台 | 平台概览、平台邀请码生成/撤销/次数与有效期、用户查询与启用/禁用、系统配置（站点名、AI 开关、AI 日志保留天数）、**大模型接入（DeepSeek / OpenAI / 本机 Ollama / 自定义，密钥加密、脱敏、测试连接、读取本机 Ollama 模型）**、AI 日志清理、汇率维护；平台管理员**不能**越权访问其他用户的账本明细 |
| 前端体验 | Vue 3 + TypeScript + Element Plus + Pinia + Vue Router + Axios + ECharts；暖黄主题；桌面侧边栏 + 移动端底部导航的响应式布局（含 390×844 移动端验证） |

截图见 `docs/screenshots/`（由真实 Chrome Headless 打开本地运行的系统截取）。

## 2. 技术栈

- **后端**：Python 3.13、FastAPI、SQLAlchemy 2、Alembic、MySQL 8（PyMySQL 驱动）、Pydantic v2、PyJWT、argon2-cffi、httpx、pytest
- **前端**：Vue 3、TypeScript、Vite 6、Element Plus、@element-plus/icons-vue、Pinia、Vue Router、Axios、ECharts
- **数据库**：MySQL 8.0.37（本机已安装并运行，字符集 `utf8mb4`）
- **部署**：本地直接运行（开发阶段不依赖 Docker / Docker Compose）；云端部署采用 **前端 Vercel + 后端 Render 免费 Web Service + TiDB Cloud Starter（MySQL 兼容）+ 可选 DeepSeek**，详见 [docs/DEPLOY.md](docs/DEPLOY.md) 与根目录 `render.yaml`

## 3. 目录结构

```text
.
├── backend/                  # FastAPI 后端
│   ├── app/
│   │   ├── api/v1/           # 路由（auth/ledgers/categories/transactions/statistics/budgets/ai/notifications/exchange_rates/admin/health）
│   │   ├── core/             # 配置、错误码、JWT/Argon2、限流、依赖、时间工具
│   │   ├── db/               # Base、Session
│   │   ├── models/           # SQLAlchemy 模型（users/ledgers/categories/transactions/budgets/rates/ai/notifications/system_settings）
│   │   ├── services/         # 权限、交易与退款、预算、统计、汇率、规则解析、AI 草稿、助手、报告、通知、序列化
│   │   ├── schemas.py        # Pydantic 请求模型
│   │   ├── cli.py            # create-admin / reset-password / purge-expired-drafts / purge-ai-logs
│   │   └── main.py           # 应用入口、统一异常响应、CORS
│   ├── alembic/              # 初始迁移（18 张表）
│   ├── scripts/              # seed_demo.py（可选演示数据）、e2e_ui_smoke.py（Chrome Headless 冒烟）
│   ├── tests/                # pytest（真实 MySQL 测试库 yellow_ledger_test）
│   ├── requirements.txt
│   ├── start.sh              # 云端启动脚本（alembic upgrade head → uvicorn）
│   ├── .env.example          # 环境变量模板（真实 .env 不提交）
│   └── alembic.ini
├── frontend/                 # Vue 3 + TS 前端
│   ├── src/
│   │   ├── api/              # Axios 封装（VITE_API_BASE_URL 可配置、自动附带令牌、401 自动刷新并重试）
│   │   ├── stores/           # Pinia：auth、ledger
│   │   ├── layouts/          # MainLayout（侧边栏 / 顶栏通知 / 移动端底部导航）
│   │   ├── views/            # Dashboard、SmartEntry、Transactions、TransactionDetail、Statistics、Budgets、Assistant、Ledgers、Members、Categories、Profile、Admin、Login、Register
│   │   ├── components/       # EChart 封装
│   │   ├── utils/            # 金额/日期格式化、图标与颜色、提示与复制
│   │   └── router/
│   ├── vercel.json           # Vercel SPA 重写（子路径刷新不 404）
│   ├── .env.example          # VITE_API_BASE_URL 模板
│   ├── vite.config.ts        # 开发/预览代理 /api -> 127.0.0.1:8000
│   └── package.json
├── deploy/                   # 未来可选 Docker Compose（当前不使用）
├── docs/                     # TESTING.md、DEPLOY.md 与 screenshots/
├── render.yaml               # Render Blueprint（后端免费 Web Service）
└── README.md
```

## 4. 快速开始（Windows，本机 MySQL 8，无需 Docker）

### 4.1 前置条件

- 本机 MySQL 8 已安装并运行在 `127.0.0.1:3306`（验证：`mysql -uroot -p -e "select version()"` 应显示 8.x）
- Python 3.13（后端使用 `backend/.venv`）
- Node.js 22 + npm

### 4.2 初始化数据库（一次性）

用本机 MySQL 管理员账号执行：

```sql
CREATE DATABASE IF NOT EXISTS yellow_ledger CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE IF NOT EXISTS yellow_ledger_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
```

> 测试库 `yellow_ledger_test` 仅用于 `pytest`；`alembic` 迁移只作用于开发库 `yellow_ledger`。

### 4.3 启动后端（端口 8000）

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
# 编辑 .env：DATABASE_URL 填入本机 MySQL 账号密码，JWT_SECRET 改为随机长字符串
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin --username admin --email admin@example.com --password "Admin@12345"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- 健康检查：<http://127.0.0.1:8000/api/v1/health>
- 接口文档（Swagger）：<http://127.0.0.1:8000/api/docs>

### 4.4 启动前端（端口 5173）

```powershell
cd frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:5173>，使用平台管理员 `admin` 登录后可在「管理后台 → 邀请码」生成平台邀请码；新用户在注册页使用邀请码注册。

> 本项目当前开发环境已完成上述初始化（建库、迁移、管理员、演示数据），后端 `8000` 与前端 `5173` 已在本地启动。

### 4.5 当前本地演示账号（仅本地开发环境，公开部署前请修改）

| 账号 | 密码 | 说明 |
| --- | --- | --- |
| `admin` | `Admin@12345` | 平台管理员，可进入「管理后台」；**请勿用于生产** |
| `demo` | `Demo@12345` | 演示用户，拥有个人账本 + 共享账本「家庭账本」，含本月/上月账单、退款、美元账单、4 条预算、汇率与 AI 对话记录 |
| `ming` | `Demo@12345` | 共享账本「家庭账本」的普通成员 |

平台邀请码不随仓库公开：用 `admin` 登录后在「管理后台 → 邀请码」现场生成即可（上面的演示账号密码仅用于本机 seed 数据，线上部署前请改为强密码）。

刷新演示数据（可选，需后端已启动）：

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\seed_demo.py --base-url http://127.0.0.1:8000/api/v1
```

## 5. 环境变量（`backend/.env`）

| 变量 | 默认/说明 |
| --- | --- |
| `DATABASE_URL` | `mysql+pymysql://root:<password>@127.0.0.1:3306/yellow_ledger?charset=utf8mb4` |
| `JWT_SECRET` | 生产环境必须替换为足够长的随机字符串 |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | 30 分钟 / 14 天 |
| `DRAFT_TTL_MINUTES` | AI 草稿有效期，默认 30 分钟 |
| `AI_LOG_RETENTION_DAYS` | AI 解析日志默认保留 30 天（可在后台调整并一键清理或 `python -m app.cli purge-ai-logs`） |
| `CORS_ORIGINS` | 允许的前端来源，逗号分隔 |
| `ALLOW_REGISTRATION_WITHOUT_INVITE` | 默认 `false`（必须邀请码注册） |
| `RATE_LIMIT_ENABLED` / `LOGIN_RATE_LIMIT` / `AI_RATE_LIMIT_PER_MINUTE` | 登录、注册、邀请、AI 接口滑动窗口限流（测试环境关闭） |
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` / `LLM_TIMEOUT_SECONDS` | 可选的大模型环境变量配置（OpenAI 兼容）。**也可直接在管理后台「系统设置 → 大模型接入」填写（优先于 .env）**；都未配置时使用本地规则解析 + 模板回答，系统仍可完整运行 |
| `SUPPORTED_CURRENCIES` | 支持币种（CNY、USD、HKD、EUR、JPY、GBP、SGD、AUD、CAD、KRW、THB、MYR） |

真实密钥只保存在本地 `.env`（已被 `.gitignore` 忽略），不提交版本库、不在前端或后台页面明文展示。

## 忘记密码怎么办

密码使用 **Argon2id 单向哈希**保存（`users.password_hash` 形如 `$argon2id$...`），数据库里**没有明文、也无法还原**原密码，"从数据库找回原密码"并不成立。正确做法是在本机终端重置为新密码（需能访问本机 MySQL）：

```bash
cd backend
.venv/Scripts/python -m app.cli reset-password --username admin --password "NewPass@12345"
```

- 也支持 `--email you@example.com` 定位账号；新密码需 8–64 位、首尾无空格。
- 重置会递增 `token_version`，使该账号**所有已登录会话立即失效**，之后用新密码重新登录即可，原有账单数据不受影响。
- 该命令只面向本机运维（直接改库），不对公网提供 HTTP 接口。

## 6. 核心设计约定

### 6.1 统一接口约定

- 基础路径 `/api/v1`，成功响应 `{"code": 0, "message": "...", "data": ...}`；失败为对应 HTTP 状态码 + `{"code": <业务错误码>, "message": "...", "details"?: ...}`（`backend/app/core/errors.py` 维护全部错误码）。
- 金额：数据库 `DECIMAL(20,6)`，后端全程 `Decimal` 计算，接口统一返回两位小数字符串，前端不再用浮点做金额合计。
- 时间：数据库保存 UTC，业务“某一天/账本时区”按账本 `timezone` 换算；统计/预算/日历均按账本时区自然日归属。
- 列表统一分页（`page` / `page_size` ≤ 100），前端所有写操作均有防重复提交状态。

### 6.2 权限矩阵（后端强校验，前端按权限隐藏入口）

| 操作 | 所有者 | 管理员 | 普通成员 | 只读成员 |
| --- | --- | --- | --- | --- |
| 查看账本/账单/统计/导出 | ✓ | ✓ | ✓ | ✓ |
| 新增账单 / 智能记账 / 确认草稿 | ✓ | ✓ | ✓ | — |
| 修改/删除自己的账单 | ✓ | ✓ | ✓ | — |
| 修改他人账单 | ✓ | 仅所有者授权后 | — | — |
| 邀请成员 | ✓ | ✓（只能邀请普通成员/只读成员） | — | — |
| 管理成员 | ✓ | 仅所有者授权后（不可操作所有者/管理员） | — | — |
| 设置预算 / 管理分类 | ✓ | ✓ | — | — |
| 编辑账本 / 删除账本 / 转移所有权 | ✓ | — | — | — |

- 存疑请求返回 403；非成员访问他人账本一律 403；平台管理员也只能访问平台级接口，不能读取用户账本明细。
- 所有者必须先转移所有权才能退出；账本删除为软删除，删除后所有成员访问返回“账本已删除”。

### 6.3 交易、退款与审计

- 退款：`type=refund` 必须提供 `refund_of_id`，原账单必须是**同一账本内未删除的支出**；退款币种必须与原支出一致；退款金额 + 该原支出已有有效退款累计 ≤ 原支出金额（行锁 `SELECT ... FOR UPDATE` + 服务层校验，返回剩余可退金额）。
- 原支出存在有效退款时：不能删除、不能降低金额到已退款总额以下、不能修改币种、不能变更类型；必须先删除/处理退款。
- 每次创建、修改（记录字段级前后值）、软删除、恢复都写入 `transaction_audits`（操作人、时间、changes、snapshot），详情页展示完整变更时间线。
- 批量创建与 AI 草稿确认均为**同一数据库事务**：任一笔记账校验失败则整批回滚，不会半成功。

### 6.4 统计口径

- `净支出 = 支出 − 退款`；`结余 = 收入 − 净支出`；仅统计未删除账单。
- 统计币种默认账本本位币，用户可在统计页切换。其他币种使用 `exchange_rates` 中生效时间最新的快照（直接 `base→quote`；或反向 `1/(quote→base)`），响应中返回 `exchange_rate_snapshots`（源币种、目标币种、汇率、来源、生效时间、direct/inverse）。
- **不做跨币种三角换算**；某币种缺汇率时不计入合计，在 `unconverted` 与 `missing_rates` 中原币种单独展示，前端给出明确提示。
- 预算按账本 + 币种隔离：只统计与预算同币种的账单，不进行汇率换算。
- 预算已用 = 周期内 `支出 − 退款`（退款计入退款发生周期）；分类预算只统计该分类；分类预算与总预算互不累加。
- 预算状态：使用率 < 预警阈值（默认 80%）正常；≥ 阈值黄色；≥ (阈值+100)/2（默认 90%）橙色；≥ 100% 超支红色。跨越“预警档/超支档”时生成通知，同预算同周期同档位只通知一次（`dedupe_key`）。
- 预测：`当前周期净支出 ÷ 已过天数 × 周期总天数`，周期刚开始（已过天数 < 1）或暂无消费时返回 `null` 不预测。

### 6.5 Hybrid AI 记账解析

```text
用户输入 → 本地规则解析（日期/币种/金额/类型/分类建议/退款线索/纠正语句）
        → 规则不完整且配置了大模型？调用 LLM 补全 JSON（失败自动降级）
        → 后端规范化条目 + 按币种预览合计 + 退款候选/原账单匹配
        → 保存待确认草稿（30 分钟过期）并记录 ai_parse_logs
        → 用户在前端逐项核对、修改、增删 → 确认
        → 后端重新校验：金额>0、币种支持、日期合法、分类属于该账本且启用且类型兼容、
          退款余额（行锁）、权限与草稿状态/有效期 → 同一事务写账单 + 审计 + 预算通知
```

- **不信任模型给出的合计**，`currency_totals` 永远由后端按条目重新计算；缺金额条目为 `null` 不参与合计，确认时会被后端拒绝并提示补全。
- 退款未唯一定位原账单时返回 `refund_candidates`，确认前必须由用户选择原支出。
- 纠正语句（“午餐不是30，是20”“把今天午餐从25元改为20元”“打车改成20元”）：定位唯一原账单后生成 `action=update` 草稿，确认走修改 + 审计，不会新增账单；定位 0 笔或多笔或缺少主语时返回 `clarification` 要求澄清，不写入任何数据。
- 大模型通过 `LLM_*` 环境变量配置（OpenAI 兼容接口，JSON 模式）。未配置/超时/返回异常时：规则结果保留并标记 `llm_failed` / `llm_not_configured`；不会编造账单。
- AI 助手与周报月报同样遵循“受控查询 → 结构化事实 → 模板或 LLM 润色”：模型只看到统计事实，不接触数据库，也没有执行 SQL/修改数据的能力。

## 7. 测试与验证

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q          # 30 passed，真实 MySQL 8 测试库
```

- 详细用例映射见 [docs/TESTING.md](docs/TESTING.md)，覆盖 M1–M7 关键业务规则及后台大模型接入（密钥加密入库、脱敏返回、测试连接、清除回退）（邀请与令牌失效、角色权限、退款余额、审计恢复、批量原子性、统计口径与汇率缺失、预算边界与通知去重、AI 解析/纠正/退款/降级/草稿状态）。
- 浏览器端到端冒烟：`backend/scripts/e2e_ui_smoke.py`（Chrome Headless + CDP，17+ 张截图，0 浏览器错误），截图输出到 `docs/screenshots/`。
- 前端类型检查与构建：`cd frontend && npm run typecheck && npm run build`。

## 8. 接入自己的大模型（如 DeepSeek）

支持任意 **OpenAI 兼容** 的 `/chat/completions` 接口（DeepSeek、OpenAI、自建网关等），有两种方式，**后台页面配置优先于 `.env`**，保存后立即生效，无需重启后端：

### 方式一（推荐）：在页面里填写

1. 用平台管理员 `admin` 登录 → 「管理后台」→「系统设置」→ 页面下方 **大模型接入**；
2. 服务商预设选择 **DeepSeek（深度求索）**，自动带出：
   - Base URL：`https://api.deepseek.com`
   - 模型名称：`deepseek-chat`（也可填 `deepseek-reasoner`）
3. 粘贴你的 DeepSeek API Key（输入框为密码型，仅显示脱敏末四位，如 `sk-***abcd`）；
4. 点 **测试连接** 验证（会真实调用一次模型，返回「连接成功」即通），再点 **保存并启用**。

- 密钥用 `JWT_SECRET` 派生的 Fernet 密钥**加密后**保存在 `system_settings.llm_config`（密文以 `enc:` 开头），接口和日志都不会返回明文；如需更换/停用可点「清除已保存密钥」。
- 若选择「OpenAI」预设：Base URL `https://api.openai.com/v1`，模型 `gpt-4o-mini`；「自定义」可填任意兼容地址（如自建 One-API / Ollama 网关）。
- 生效范围：智能记账的规则不完整时由大模型补全解析；AI 财务助手与周报月报由大模型基于统计事实润色。未接入或调用失败时自动降级为本地规则与统计事实模板，不影响记账、预算、统计。
- 后台「AI 功能开关」可全局关闭 AI 解析 / 助手 / 报告接口（返回 403），与是否配置了密钥相互独立。

### 本机 Ollama 本地模型（同样在页面里配置）

如果电脑装了 [Ollama](https://ollama.com)，可以直接用它跑本地模型，数据不出本机：

1. 先让 Ollama 处于运行状态（Ollama 桌面应用托盘图标，或命令行执行 `ollama serve`）；用 `ollama list` 查看已下载模型。本机当前已安装 `qwen2.5-coder:7b`。
2. 登录 `admin` → 「管理后台」→「系统设置」→「大模型接入」→ 服务商预设选 **Ollama（本机本地模型）**：
   - Base URL 自动为 `http://127.0.0.1:11434/v1`
   - API Key 自动填占位值 `ollama-local`（Ollama 不校验密钥，填任何非空字符串均可）
3. 点「**读取本机模型**」，系统会请求本机 `http://127.0.0.1:11434/api/tags` 自动列出并填入模型名（例如 `qwen2.5-coder:7b`）。
4. 点「**测试连接**」→「**保存并启用**」，之后 AI 解析/助手/报告就会调用本地 Ollama。

注意：

- 本地 7B 模型在 CPU 上生成较慢（简单问答数秒，较长回答可能十几秒到几十秒）；若遇到超时，可在 `backend/.env` 调大 `LLM_TIMEOUT_SECONDS=60` 并重启后端（连接测试超时为 30 秒）。
- 当前本机下载的是 `qwen2.5-coder:7b`（偏代码），用于中文财务总结可用，但建议再 `ollama pull qwen2.5:7b` 或 `ollama pull deepseek-r1:7b` 获得更好的中文理解/归纳效果。
- Ollama 未启动或连接失败时，系统会自动降级回本地规则 + 统计事实模板，不会影响记账功能。
- 不要将 `11434` 端口直接暴露到公网；本机使用保持默认监听即可。

### 方式二：写在 `backend/.env`（适合无后台权限或批量部署）

```env
LLM_API_KEY=sk-xxxx
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

改完需重启后端；当后台没有保存过配置时生效。后台「系统设置」会显示当前来源是「后台配置」还是「环境变量」。

> 当前默认状态：未配置任何密钥 → 使用本地规则解析 + 模板回答；上面的 DeepSeek 填写页已就绪（管理后台 → 系统设置 → 大模型接入）。

## 9. Docker 说明

**开发阶段不需要 Docker / Docker Compose**：后端直接连接本机 MySQL 8，前端使用 Vite，测试与验收也不依赖容器。`deploy/docker-compose.yml` 仅保留一个使用 `optional` profile 的 MySQL 8 示例，供未来真正需要容器化部署时再扩展（详见 `deploy/README.md`）。

## 10. 云端部署（方案 A：Vercel + Render + TiDB Cloud，免费）

> 完整分步操作、截图级细节、安全清单与排查表见 **[docs/DEPLOY.md](docs/DEPLOY.md)**。概览：

| 组件 | 托管 | 免费额度要点 |
| --- | --- | --- |
| 前端 `frontend/` | **Vercel**（Hobby 免费） | Root Directory 设为 `frontend`，Framework 选 Vite；配置 `VITE_API_BASE_URL=https://<后端>.onrender.com/api/v1`；`frontend/vercel.json` 处理 SPA 重写 |
| 后端 `backend/` | **Render** 免费 Web Service | 用根目录 `render.yaml` Blueprint 或手动创建（Root `backend`、Build `pip install -r requirements.txt`、Start `bash start.sh`、Health `/api/v1/health`）；15 分钟无访问休眠，唤醒约 1 分钟 |
| 数据库 | **TiDB Cloud Starter**（MySQL 兼容） | 5 GiB 存储 + 50M RU/月；`DATABASE_URL` 必须带 `ssl_ca=/etc/ssl/certs/ca-certificates.crt&ssl_verify_cert=true&ssl_verify_identity=true` |
| 大模型（可选） | DeepSeek API 或后台填写 | 云端**访问不到本机 Ollama**；不配置时用本地规则 + 统计事实模板；管理员密码、`JWT_SECRET`、CORS 只放线上新值 |

- 线上是空库：首次部署后执行 `python -m app.cli create-admin --username admin --email 你的邮箱 --password "强密码"`（Render Shell 或本机指向 TiDB 执行）。
- 前端域名拿到后，把 Render 的 `CORS_ORIGINS` 改成 `https://<项目>.vercel.app`（可另配 `CORS_ORIGIN_REGEX=https://.*\.vercel\.app` 兼容预览域名）。
- 本地开发不受影响：不配 `VITE_API_BASE_URL` 时仍走 Vite 代理 `/api -> 127.0.0.1:8000`。
