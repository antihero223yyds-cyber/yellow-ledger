# 云端部署指南：Vercel（前端）+ Render（后端）+ TiDB Cloud（MySQL）

> 方案 A：前端静态站放 Vercel，FastAPI 后端放 Render 免费 Web Service，数据库用 TiDB Cloud Starter（MySQL 兼容）。
> **全程免费额度内 ¥0**，不需要 Docker，本机电脑关机后网站仍可访问。云端无法访问你电脑上的 Ollama，AI 可选 DeepSeek API 或默认的本地规则 + 统计事实模板。

```
浏览器
  │  https://<你的项目>.vercel.app
  ▼
Vercel（frontend/ 构建为静态站，SPA 重写见 frontend/vercel.json）
  │  VITE_API_BASE_URL = https://<你的服务>.onrender.com/api/v1
  ▼
Render 免费 Web Service（backend/，bash start.sh → alembic upgrade head → uvicorn）
  │  环境变量 DATABASE_URL（TLS 连接）
  ▼
TiDB Cloud Starter（MySQL 兼容，5 GiB 免费存储）
```

## 0. 免费额度一览（2026-12 查询官方文档）

| 服务 | 免费额度 | 说明 |
| --- | --- | --- |
| Vercel Hobby | $0，无需绑卡 | 100 GB 流量/月、100 万次函数调用；个人非商业用途；自带 `*.vercel.app` 与 HTTPS |
| Render Free Web Service | $0，无需绑卡 | 750 实例小时/月；**15 分钟无访问休眠，下次请求约 1 分钟唤醒**；免费库仅 Postgres（30 天到期），所以数据库用 TiDB |
| TiDB Cloud Starter | $0，无需绑卡 | 每实例 5 GiB 行存储 + 50M RU/月，最多 5 个实例；MySQL 协议兼容 |
| 大模型 | 可选 | 不配置 = 规则解析 + 统计事实模板（完整可用）；配 DeepSeek API Key 按量付费；后台也可填写 Key（加密入库） |

> 想彻底不要那 1 分钟冷启动，可把 Render 升到付费常驻（约 $7/月起）；其它组件仍可保持免费。

## 1. 准备 TiDB Cloud Starter（数据库）

1. 打开 <https://tidbcloud.com> 注册/登录 → **Create Cluster** → 选 **Starter**（免费）。
2. 云厂商/地域建议选 **AWS / Singapore**（离 Render 的 Singapore 节点近），创建集群（约 1 分钟）。
3. 进入集群 → **Connect** → 选择 **General / PyMySQL**，页面会给出：
   - Host（形如 `gateway01.ap-southeast-1.prod.aws.tidbcloud.com`）、端口 `4000`
   - 用户名（形如 `xxxx.root`）与 **Generate Password** 生成的密码
4. 在集群的 **SQL Editor** 里建库（字符集用 `utf8mb4`）：

   ```sql
   CREATE DATABASE IF NOT EXISTS yellow_ledger CHARACTER SET utf8mb4;
   ```

5. 拼出给 Render 用的连接串（**必须带 TLS 参数**，`/etc/ssl/certs/ca-certificates.crt` 是 Render Python 镜像自带的系统 CA）：

   ```text
   mysql+pymysql://<用户名>:<密码>@<host>:4000/yellow_ledger?charset=utf8mb4&ssl_ca=/etc/ssl/certs/ca-certificates.crt&ssl_verify_cert=true&ssl_verify_identity=true
   ```

   - 密码里若出现 `@ : / # ? %` 等特殊字符，需做 URL 编码（`@`→`%40`、`#`→`%23`、`:`→`%3A`）。
   - 表结构不用手动建：后端启动脚本会自动执行 `alembic upgrade head`。

## 2. 部署后端到 Render

### 方式一：Blueprint（推荐，仓库已带 `render.yaml`）

1. 打开 <https://dashboard.render.com>，用 GitHub 登录并授权访问仓库 `antihero223yyds-cyber/yellow-ledger`。
2. 右上角 **New → Blueprint** → 选择 `yellow-ledger` 仓库 → Apply。
3. 按提示填写两个 `sync: false` 的环境变量：
   - `DATABASE_URL`：第 1 步拼好的 TiDB 连接串
   - `CORS_ORIGINS`：先随便填 `http://localhost:5173` 占位，等第 3 步拿到 Vercel 域名后再回来改（也可留空后补）
4. `JWT_SECRET` 会由 Render 自动生成随机值；其余（`ENV=production`、`CORS_ORIGIN_REGEX=https://.*\.vercel\.app`、`RATE_LIMIT_ENABLED=true` 等）已在 `render.yaml` 配好。
5. 点 **Apply** 开始构建（首次约 3–6 分钟）。

### 方式二：手动创建 Web Service

1. **New → Web Service** → 连接 `yellow-ledger` 仓库。
2. 填写：
   - **Root Directory**：`backend`
   - **Runtime**：Python 3（可在环境变量加 `PYTHON_VERSION=3.12.7`）
   - **Build Command**：`pip install -r requirements.txt`
   - **Start Command**：`bash start.sh`
   - **Instance Type**：**Free**
   - **Region**：Singapore
   - **Health Check Path**：`/api/v1/health`
3. 环境变量（Environment）新增：

   | Key | Value |
   | --- | --- |
   | `PYTHON_VERSION` | `3.12.7` |
   | `ENV` | `production` |
   | `DATABASE_URL` | 第 1 步的 TiDB 连接串 |
   | `JWT_SECRET` | 随机长字符串（至少 32 位，可用 `python -c "import secrets;print(secrets.token_urlsafe(48))"` 生成） |
   | `CORS_ORIGINS` | 先填 `http://localhost:5173` 占位，第 3 步后改成 Vercel 域名 |
   | `CORS_ORIGIN_REGEX` | `https://.*\.vercel\.app` |
   | `RATE_LIMIT_ENABLED` | `true` |
   | `ALLOW_REGISTRATION_WITHOUT_INVITE` | `false` |
   | `AI_LOG_RETENTION_DAYS` | `30` |

4. 点 **Create Web Service**。日志里看到 `[start] 执行数据库迁移` 与 `Uvicorn running on http://0.0.0.0:…` 即成功。

### 验证后端

- 健康检查：`https://<服务名>.onrender.com/api/v1/health` 应返回 `{"code":0,"message":"success","data":{"status":"ok"}}`
- 接口文档：`https://<服务名>.onrender.com/api/docs`

### 创建管理员账号（线上库）

线上是全新的空库，需要初始化平台管理员：

- **方式 A（推荐）**：Render 服务页 → **Shell**，执行：

  ```bash
  python -m app.cli create-admin --username admin --email 你的邮箱@example.com --password "一个强密码"
  ```

- **方式 B（任意本机终端，只要网络能连 TiDB）**：把 `DATABASE_URL` 临时设为上面的 TiDB 连接串后执行同一条命令，例如 Git Bash：

  ```bash
  cd backend
  DATABASE_URL='mysql+pymysql://...' \
  JWT_SECRET='任意临时值' \
  python -m app.cli create-admin --username admin --email 你的邮箱@example.com --password "一个强密码"
  ```

  （本机需已 `pip install -r requirements.txt`；执行后建议清掉终端历史或改用临时变量。）
- 忘记密码时同样可在 Shell 或本机用 `python -m app.cli reset-password --username admin --password "新密码"` 重置（旧登录会话全部失效）。

## 3. 部署前端到 Vercel

1. 打开 <https://vercel.com> 用 GitHub 登录 → **Add New → Project** → 导入 `yellow-ledger` 仓库。
2. 在配置页 **修改以下项目**（默认值不对，必须改）：
   - **Root Directory**：点 Edit → 选择 `frontend`
   - **Framework Preset**：应自动识别为 `Vite`；若没有，手动选 Vite
   - **Build Command**：`npm run build`
   - **Output Directory**：`dist`
   - **Install Command**：`npm install`
3. 展开 **Environment Variables**，新增：
   - **Key**：`VITE_API_BASE_URL`
   - **Value**：`https://<你的Render服务名>.onrender.com/api/v1`（**末尾带 `/api/v1`，不要带结尾斜杠**）
4. 点 **Deploy**，约 1–2 分钟得到 `https://<项目名>.vercel.app`。
5. 仓库里已有 `frontend/vercel.json`：将任意前端路由重写到 `/index.html`，刷新 `/transactions`、`/statistics` 等子页面不会 404。

## 4. 回填 CORS（让前端能调用后端）

回到 Render 服务的 **Environment**，把 `CORS_ORIGINS` 改成 Vercel 域名（多个用英文逗号分隔，末尾不要斜杠）：

```text
https://<项目名>.vercel.app
```

保存后 Render 会自动重新部署（约 1–2 分钟）。`CORS_ORIGIN_REGEX=https://.*\.vercel\.app` 会让每次 PR/预览部署的临时域名也能访问。

## 5. 验证上线

1. 打开 `https://<项目名>.vercel.app`，用第 2 步创建的管理员登录（若页面刚加载较慢，可能是 Render 免费实例正在唤醒，约 1 分钟，超时提示后重试一次）。
2. 登录后在「管理后台 → 邀请码」生成邀请码，给新用户注册；或直接用管理员记账。
3. 刷新任意子页面（如 `/budgets`）确认不 404；退出再登录确认令牌续期正常。
4. 如需大模型：
   - 上线后在「管理后台 → 系统设置 → 大模型接入」填 DeepSeek API Key（加密入库，优先于环境变量）；或
   - 在 Render 环境变量设置 `LLM_API_KEY / LLM_BASE_URL=https://api.deepseek.com / LLM_MODEL=deepseek-chat`。
   - **本机 Ollama 在云端不可用**；不配任何 Key 时自动使用本地规则解析 + 统计事实模板，功能完整。

## 6. 上线安全清单

- [ ] 线上管理员不要使用演示密码 `Admin@12345`、`Demo@12345`；不要对线上运行 `seed_demo.py`。
- [ ] `JWT_SECRET` 使用随机强密钥（Render 自动生成或自己用 `secrets.token_urlsafe(48)`）。
- [ ] 生产环境 `CORS_ORIGINS` 只填自己的前端域名，不要写 `*`。
- [ ] 不要把 `DATABASE_URL`、`LLM_API_KEY`、`.env` 提交到 GitHub（仓库 `.gitignore` 已忽略 `.env`）。
- [ ] 公开仓库里的演示账号仅用于本机演示，与线上数据库无关。
- [ ] Render 免费实例休眠期间首次登录会慢约 1 分钟，属正常现象；介意可升级付费常驻。

## 7. 常见问题排查

| 现象 | 原因与处理 |
| --- | --- |
| Vercel 构建报 `No package.json found` | Root Directory 没改：必须设为 `frontend` |
| 打开页面正常但登录提示“网络异常/请求超时” | ① `VITE_API_BASE_URL` 未填或末尾漏了 `/api/v1`；② Render 免费实例在休眠唤醒（等约 1 分钟重试）；③ 改完环境变量后 Vercel 需 **Redeploy** 才生效 |
| 控制台 CORS 报错 | Render 的 `CORS_ORIGINS` 没填 Vercel 域名（协议 `https://` 和域名要完全一致，末尾无斜杠） |
| 后端日志 `SSL` / `Access denied` | `DATABASE_URL` 缺 `ssl_ca/ssl_verify_cert/ssl_verify_identity` 参数，或密码含特殊字符未 URL 编码，或用户名/库名不对 |
| 刷新子页面 404 | 确认部署时 Root Directory 是 `frontend`（这样才会用 `frontend/vercel.json`），或手动在 Vercel 项目 Settings → Rewrites 添加 `/(.*)` → `/index.html` |
| 后端启动失败 / `Unknown database` | TiDB 里没有建 `yellow_ledger` 库，回到第 1 步执行建库 SQL |
| 首次访问 502/504 | Render 免费实例冷启动中，等待 1 分钟后刷新 |
| 想改后端配置 | Render → Environment 修改变量保存会自动重新部署；改前端变量则在 Vercel 重新 Deploy |

## 8. 成本与后续升级

- 当前方案 **¥0** 可长期演示：Vercel Hobby + Render Free + TiDB Starter +（可不配）DeepSeek 按量付费。
- 建议升级顺序：
  1. 嫌 Render 冷启动 → Render 付费常驻（约 $7/月）；
  2. 商业使用或团队协作 → Vercel Pro（$20/月）；
  3. 数据量增大 → TiDB 付费档或其它托管 MySQL。
- 不推荐的方案：把 FastAPI 也改成 Vercel Serverless（需要改连接池、限流、迁移执行方式，且免费额度下冷启动/超时限制更多）；Render 免费常驻进程与现有代码几乎零改动，更适合本项目。
