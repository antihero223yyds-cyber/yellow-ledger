"""真实浏览器（Chrome Headless + CDP）端到端冒烟：登录、核心页面渲染与截图。

用法（需后端 8000 与前端 5173 已启动、已执行 scripts/seed_demo.py）：
  python scripts/e2e_ui_smoke.py
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

from websockets.sync.client import connect

FRONT = os.environ.get("YL_FRONT", "http://127.0.0.1:5173")
OUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "screenshots"))
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


class CDP:
    def __init__(self, ws_url: str):
        self.ws = connect(ws_url, max_size=80 * 1024 * 1024)
        self.seq = 0
        self.errors: list[str] = []
        self.requests: list[str] = []

    def send(self, method: str, params: dict | None = None, timeout: float = 20):
        self.seq += 1
        mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = json.loads(self.ws.recv(timeout=max(0.1, deadline - time.time())))
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self._collect(msg)
        raise TimeoutError(method)

    def _collect(self, msg: dict):
        method = msg.get("method")
        params = msg.get("params", {})
        if method == "Runtime.exceptionThrown":
            d = params.get("exceptionDetails", {})
            text = d.get("exception", {}).get("description") or d.get("text") or "exception"
            self.errors.append(f"exception: {text[:300]}")
        elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            args = " ".join(str(a.get("value", a.get("description", ""))) for a in params.get("args", []))
            self.errors.append(f"console.error: {args[:300]}")
        elif method == "Network.requestWillBeSent":
            url = params.get("request", {}).get("url", "")
            if url:
                self.requests.append(url)
        elif method == "Log.entryAdded" and params.get("entry", {}).get("level") == "error":
            e = params["entry"]
            self.errors.append(f"log: {e.get('text', '')[:300]} {e.get('url', '')}")

    def eval(self, expr: str, await_promise: bool = False):
        res = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": await_promise})
        if res.get("exceptionDetails"):
            raise RuntimeError(str(res["exceptionDetails"])[:400])
        return res.get("result", {}).get("value")

    def wait_for(self, expr: str, timeout: float = 20, label: str = ""):
        end = time.time() + timeout
        last_exc = None
        while time.time() < end:
            try:
                if self.eval(expr):
                    return True
            except Exception as exc:  # 页面跳转期间上下文可能重建
                last_exc = exc
            time.sleep(0.25)
        raise TimeoutError(f"wait_for timeout: {label or expr} {last_exc or ''}")

    def navigate(self, url: str, settle: float = 1.6):
        self.send("Page.navigate", {"url": url})
        time.sleep(0.6)
        try:
            self.wait_for("document.readyState === 'complete'", timeout=20, label=url)
        except TimeoutError:
            pass
        time.sleep(settle)

    def metrics(self, width: int, height: int, mobile: bool = False):
        self.send("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile,
        })

    def screenshot(self, name: str):
        os.makedirs(OUT_DIR, exist_ok=True)
        data = self.send("Page.captureScreenshot", {"format": "png"})["data"]
        path = os.path.join(OUT_DIR, name)
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        print("  screenshot ->", name)


def find_chrome() -> str:
    for p in CHROME_CANDIDATES:
        if os.path.exists(p):
            return p
    raise SystemExit("未找到 Chrome/Edge 浏览器")


def pick_ledger(c: "CDP", name: str):
    c.eval("document.querySelector('.sidebar .ledger-select .el-select__wrapper').click()")
    time.sleep(0.6)
    ok = c.eval("(() => { const items=[...document.querySelectorAll('.el-select-dropdown__item')]; const it=items.find(e => e.innerText.includes('%s')); if (it) { it.click(); return true } return false })()" % name)
    if not ok:
        raise RuntimeError("ledger option not found: " + name)
    time.sleep(0.5)


def main() -> int:
    chrome = find_chrome()
    profile = tempfile.mkdtemp(prefix="yl-e2e-")
    port = 9333
    proc = subprocess.Popen(
        [chrome, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
         "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars",
         "--window-size=1440,900", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        ws_url = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as r:
                    targets = json.loads(r.read().decode())
                page = next((t for t in targets if t.get("type") == "page"), None)
                if page:
                    ws_url = page["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            time.sleep(0.4)
        if not ws_url:
            raise SystemExit("无法连接 Chrome 调试端口")

        c = CDP(ws_url)
        c.send("Page.enable")
        c.send("Runtime.enable")
        c.send("Log.enable")
        c.send("Network.enable")
        c.metrics(1440, 900)

        print("[0] 失效令牌自愈：/auth/me 401 不得循环")
        c.navigate(FRONT + "/login", settle=1.0)
        c.eval("localStorage.setItem('yl_access_token','stale.invalid.token'); localStorage.setItem('yl_refresh_token','stale.refresh.token'); localStorage.setItem('yl_ledger_id','999999'); true")
        c.navigate(FRONT + "/", settle=1.4)
        c.wait_for("location.pathname === '/login'", label="stale token redirected to login", timeout=15)
        time.sleep(2.0)
        assert c.eval("location.pathname") == "/login"
        me_hits = sum(1 for u in c.requests if "/api/v1/auth/me" in u)
        assert 1 <= me_hits <= 3, f"/auth/me loop detected: {me_hits} hits"
        print("  /auth/me 请求次数（应为 1-3 次）：", me_hits)
        c.eval("localStorage.clear(); true")

        print("[1] 登录页与登录流程")
        c.navigate(FRONT + "/login", settle=1.2)
        c.wait_for("!!document.querySelector('.auth-card input')", label="login form")
        c.screenshot("01-login.png")
        count = c.eval("""(() => {
            const inputs = document.querySelectorAll('.auth-card input');
            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
            setter.call(inputs[0], 'demo'); inputs[0].dispatchEvent(new Event('input', {bubbles:true}));
            setter.call(inputs[1], 'Demo@12345'); inputs[1].dispatchEvent(new Event('input', {bubbles:true}));
            document.querySelector('.auth-card button.el-button--primary').click();
            return inputs.length;
        })()""")
        assert count and count >= 2
        c.wait_for("location.pathname === '/' && document.body.innerText.includes('你好，demo')", label="dashboard after login")
        time.sleep(0.8)

        # 访问令牌损坏但刷新令牌有效：应在无感刷新后自动回到首页，而不是被踢回登录页
        print("    [1b] 访问令牌过期自动续期")
        c.eval("localStorage.setItem('yl_access_token','expired.access.token'); true")
        c.navigate(FRONT + "/", settle=1.4)
        c.wait_for("location.pathname === '/' && document.body.innerText.includes('你好，demo')", label="auto refresh recovery", timeout=15)
        assert c.eval("localStorage.getItem('yl_access_token')") != "expired.access.token", "access token not refreshed"

        # 通过侧边栏切换账本到演示共享账本「家庭账本」
        pick_ledger(c, '家庭账本')
        c.wait_for("document.body.innerText.includes('家庭账本 · 共享账本')", label="switched ledger")
        time.sleep(1.8)
        c.screenshot("02-dashboard.png")
        body = c.eval("document.body.innerText")
        assert "净支出" in body and "预算进度" in body, "dashboard content missing"

        print("[2] 智能记账：示例 -> 解析草稿 -> 取消")
        c.navigate(FRONT + "/smart-entry", settle=1.0)
        c.wait_for("!!document.querySelector('.example-chip')", label="smart entry")
        c.eval("document.querySelector('.example-chip').click()")
        time.sleep(0.2)
        c.eval("[...document.querySelectorAll('button')].find(b => b.innerText.includes('解析为草稿')).click()")
        c.wait_for("document.body.innerText.includes('待确认草稿')", label="draft shown", timeout=15)
        time.sleep(0.6)
        c.screenshot("03-smart-entry-draft.png")
        draft_text = c.eval("document.body.innerText")
        assert "本地规则解析" in draft_text and "确认入账" in draft_text
        # 取消草稿，保持演示数据干净
        c.eval("[...document.querySelectorAll('button')].find(b => b.innerText.includes('取消草稿')).click()")
        c.wait_for("!document.querySelector('.draft-card')", label="draft cancelled")

        print("[3] 账单管理：列表 -> 详情")
        c.navigate(FRONT + "/transactions", settle=1.2)
        c.wait_for("document.body.innerText.includes('账单管理') && document.querySelectorAll('.el-table__row').length > 0", label="transactions list")
        time.sleep(0.6)
        c.screenshot("04-transactions.png")
        # 日历视图
        c.eval("[...document.querySelectorAll('.el-radio-button')].find(e => e.innerText.includes('日历视图')).click()")
        c.wait_for("document.querySelectorAll('.cal-cell').length > 27 && !!document.querySelector('.cal-entry')", label="calendar view")
        time.sleep(0.8)
        c.screenshot("04b-transactions-calendar.png")
        c.eval("[...document.querySelectorAll('.el-radio-button')].find(e => e.innerText.includes('列表视图')).click()")
        c.wait_for("document.querySelectorAll('.el-table__row').length > 0", label="list view back")
        time.sleep(0.3)
        c.eval("document.querySelector('.el-table__row').click()")
        c.wait_for("location.pathname.startsWith('/transactions/')", label="detail route")
        c.wait_for("document.body.innerText.includes('基础信息') && document.body.innerText.includes('变更记录')", label="detail loaded")
        time.sleep(0.8)
        c.screenshot("05-transaction-detail.png")

        print("[4] 统计分析")
        c.navigate(FRONT + "/statistics", settle=1.2)
        c.wait_for("document.body.innerText.includes('收支趋势') && document.body.innerText.includes('分类结构')", label="statistics")
        time.sleep(2.2)
        c.screenshot("06-statistics.png")
        assert c.eval("document.querySelectorAll('canvas').length") >= 2, "charts not rendered"

        print("[5] 预算管理")
        c.navigate(FRONT + "/budgets", settle=1.2)
        c.wait_for("document.body.innerText.includes('预算执行') && document.body.innerText.includes('全部预算规则')", label="budgets")
        time.sleep(0.8)
        c.screenshot("07-budgets.png")
        assert "总预算" in c.eval("document.body.innerText")

        print("[6] AI 财务助手")
        c.navigate(FRONT + "/assistant", settle=1.2)
        c.wait_for("!!document.querySelector('.suggest-item')", label="assistant")
        c.eval("document.querySelector('.suggest-item').click()")
        c.wait_for("!!document.querySelector('.msg-row.assistant') && !document.body.innerText.includes('正在基于账本数据计算')", label="assistant answer", timeout=20)
        time.sleep(0.6)
        c.screenshot("08-assistant.png")
        ans = c.eval("document.querySelector('.msg-row.assistant .msg-text').innerText")
        assert "总支出" in ans or "净支出" in ans, ans

        print("[7] 账本 / 成员 / 分类 / 个人中心")
        c.navigate(FRONT + "/ledgers", settle=1.2)
        c.wait_for("document.body.innerText.includes('账本管理') && document.body.innerText.includes('家庭账本')", label="ledgers")
        time.sleep(0.6)
        c.screenshot("09-ledgers.png")
        lid = c.eval("localStorage.getItem('yl_ledger_id')")
        c.navigate(FRONT + f"/ledgers/{lid}/members", settle=1.2)
        c.wait_for("document.body.innerText.includes('成员管理') && document.body.innerText.includes('邀请成员')", label="members")
        time.sleep(0.6)
        c.screenshot("10-members.png")
        c.navigate(FRONT + f"/ledgers/{lid}/categories", settle=1.2)
        c.wait_for("document.body.innerText.includes('分类管理') && document.body.innerText.includes('餐饮')", label="categories")
        time.sleep(0.6)
        c.screenshot("11-categories.png")
        c.navigate(FRONT + "/profile", settle=1.2)
        c.wait_for("document.body.innerText.includes('个人资料') && document.body.innerText.includes('偏好设置')", label="profile")
        time.sleep(0.6)
        c.screenshot("12-profile.png")

        print("[8] 管理后台（切换管理员）")
        c.eval("""(async () => {
            const r = await fetch('/api/v1/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
              body: JSON.stringify({account:'admin', password:'Admin@12345'})});
            const d = (await r.json()).data;
            localStorage.setItem('yl_access_token', d.access_token);
            localStorage.setItem('yl_refresh_token', d.refresh_token);
            localStorage.removeItem('yl_ledger_id');
            return true;
        })()""", await_promise=True)
        c.navigate(FRONT + "/admin", settle=1.2)
        c.wait_for("document.body.innerText.includes('平台概览') && document.body.innerText.includes('注册用户')", label="admin")
        time.sleep(1.0)
        c.screenshot("13-admin.png")
        c.eval("[...document.querySelectorAll('.el-tabs__item')].find(e => e.innerText.includes('汇率管理')).click()")
        time.sleep(1.0)
        c.screenshot("14-admin-rates.png")
        c.eval("[...document.querySelectorAll('.el-tabs__item')].find(e => e.innerText.includes('系统设置')).click()")
        c.wait_for("document.body.innerText.includes('大模型接入') && document.body.innerText.includes('DeepSeek')", label="admin llm settings")
        time.sleep(0.8)
        assert "API Key" in c.eval("document.body.innerText")
        # 密钥输入框必须是 password 类型，不回显明文
        itype = c.eval("(() => { const inputs=[...document.querySelectorAll('.llm-box input')]; const k=inputs.find(i => (i.placeholder||'').includes('API Key')); return k ? k.type : 'missing' })()")
        assert itype == "password", f"api key input type={itype}"
        c.screenshot("14b-admin-llm-settings.png")

        print("[9] 移动端响应式（390x844）")
        c.eval("""(async () => {
            const r = await fetch('/api/v1/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
              body: JSON.stringify({account:'demo', password:'Demo@12345'})});
            const d = (await r.json()).data;
            localStorage.setItem('yl_access_token', d.access_token);
            localStorage.setItem('yl_refresh_token', d.refresh_token);
            localStorage.setItem('yl_ledger_id', '""" + str(lid) + """');
            return true;
        })()""", await_promise=True)
        c.metrics(390, 844, mobile=True)
        c.navigate(FRONT + "/", settle=1.5)
        c.wait_for("document.body.innerText.includes('你好，demo')", label="mobile dashboard")
        time.sleep(1.8)
        c.screenshot("15-mobile-dashboard.png")
        has_bottom_nav = c.eval("!!document.querySelector('.bottom-nav') && getComputedStyle(document.querySelector('.bottom-nav')).display !== 'none'")
        assert has_bottom_nav, "mobile bottom nav not visible"
        c.navigate(FRONT + "/transactions", settle=1.2)
        c.wait_for("document.querySelectorAll('.tx-card').length > 0", label="mobile tx cards")
        time.sleep(0.5)
        c.screenshot("16-mobile-transactions.png")
        c.navigate(FRONT + "/smart-entry", settle=1.2)
        c.wait_for("!!document.querySelector('.example-chip')", label="mobile smart entry")
        c.eval("document.querySelector('.example-chip').click()")
        c.eval("[...document.querySelectorAll('button')].find(b => b.innerText.includes('解析为草稿')).click()")
        c.wait_for("document.body.innerText.includes('待确认草稿')", label="mobile draft")
        time.sleep(0.6)
        c.screenshot("17-mobile-smart-entry.png")
        c.eval("[...document.querySelectorAll('button')].find(b => b.innerText.includes('取消草稿')).click()")
        c.wait_for("!document.querySelector('.draft-card')", label="mobile draft cancelled")

        # 过滤掉可能来自 favicon/静态资源的无关错误
        def expected(e: str) -> bool:
            if "favicon" in e:
                return True
            # 吊销/失效令牌自愈用例会故意触发一次 401（/auth/me 或 /auth/refresh），属于预期网络日志
            return "401 (Unauthorized)" in e and ("/api/v1/auth/me" in e or "/api/v1/auth/refresh" in e)

        errors = [e for e in c.errors if not expected(e)]
        print("\n浏览器错误数：", len(errors))
        for e in errors[:20]:
            print("  !", e)
        print("E2E UI 冒烟完成，截图目录：", OUT_DIR)
        return 1 if errors else 0
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=8)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
