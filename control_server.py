#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
STATE_DIR = BASE_DIR / "control_state"
LOG_DIR = STATE_DIR / "logs"
AUTH_OUTPUT_DIR = BASE_DIR / "auth_output"
ENV_PATH = BASE_DIR / ".env"
LOG_PATH = LOG_DIR / "latest.log"
JOB_PATH = STATE_DIR / "latest_job.json"
CONTROL_PORT = int(os.environ.get("CONTROL_PORT", "3310"))

PLACEHOLDER_VALUES = {
    "CLOUDMAIL_BASE_URL": {"https://your-cloudmail-host/", "https://你的真实-cloudmail-地址"},
    "CLOUDMAIL_ADMIN_EMAIL": {"admin@example.com"},
    "CLOUDMAIL_DOMAIN": {"example.com", "你的真实收信域名"},
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_dirs() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    AUTH_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            values[key] = value
    merged = dict(values)
    for key, value in os.environ.items():
        if value:
            merged[key] = value
    return merged


def read_job_state() -> dict[str, Any]:
    if not JOB_PATH.exists():
        return {
            "status": "idle",
            "updated_at": utc_now_iso(),
        }
    try:
        return json.loads(JOB_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {
            "status": "unknown",
            "updated_at": utc_now_iso(),
        }


def write_job_state(payload: dict[str, Any]) -> None:
    payload["updated_at"] = utc_now_iso()
    JOB_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def latest_summary() -> dict[str, Any] | None:
    candidates = sorted(AUTH_OUTPUT_DIR.glob("batch_summary_*.json"))
    if not candidates:
        return None
    try:
        return json.loads(candidates[-1].read_text(encoding="utf-8"))
    except Exception:
        return None


def run_worker(count: int) -> None:
    python_exec = os.environ.get("WORKER_PYTHON") or sys.executable
    cmd = [
        python_exec,
        "windsurf_register.py",
        "--count",
        str(count),
        "--output-dir",
        "auth_output",
    ]
    with LOG_PATH.open("w", encoding="utf-8") as handle:
        handle.write(f"[{utc_now_iso()}] Starting job: {' '.join(cmd)}\n")
    write_job_state(
        {
            "status": "running",
            "count": count,
            "started_at": utc_now_iso(),
            "log_path": str(LOG_PATH),
        }
    )
    process = subprocess.Popen(
        cmd,
        cwd=BASE_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=os.environ.copy(),
    )

    assert process.stdout is not None
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        for line in process.stdout:
            handle.write(line)
            handle.flush()

    return_code = process.wait()
    summary = latest_summary()
    write_job_state(
        {
            "status": "success" if return_code == 0 else "failed",
            "count": count,
            "started_at": read_job_state().get("started_at"),
            "finished_at": utc_now_iso(),
            "return_code": return_code,
            "log_path": str(LOG_PATH),
            "summary": summary,
        }
    )


def config_checks() -> dict[str, Any]:
    env_values = load_env_file(ENV_PATH)
    checks: dict[str, Any] = {
        "env_file": str(ENV_PATH),
        "docker_mode": Path("/.dockerenv").exists(),
        "values": {},
        "ready": True,
    }
    required_keys = [
        "CLOUDMAIL_BASE_URL",
        "CLOUDMAIL_ADMIN_EMAIL",
        "CLOUDMAIL_ADMIN_PASSWORD",
        "CLOUDMAIL_DOMAIN",
        "WINDSURF_POOL_API_BASE_URL",
        "WINDSURF_POOL_API_KEY",
    ]
    for key in required_keys:
        value = (env_values.get(key) or "").strip()
        placeholder = value in PLACEHOLDER_VALUES.get(key, set()) or not value
        masked = value
        if key.endswith("PASSWORD") or key.endswith("API_KEY"):
            masked = "***" if value else ""
        checks["values"][key] = {
            "configured": bool(value),
            "placeholder": placeholder,
            "value": masked,
        }
        if placeholder:
            checks["ready"] = False

    pool_base_url = (env_values.get("WINDSURF_POOL_API_BASE_URL") or "").strip()
    pool_api_key = (env_values.get("WINDSURF_POOL_API_KEY") or "").strip()
    checks["pool_probe"] = probe_pool(pool_base_url, pool_api_key)
    if not checks["pool_probe"]["reachable"]:
        checks["ready"] = False
    return checks


def probe_pool(base_url: str, api_key: str) -> dict[str, Any]:
    if not base_url:
        return {"reachable": False, "message": "WINDSURF_POOL_API_BASE_URL 未配置"}
    try:
        health_req = urllib.request.Request(base_url.rstrip("/") + "/health")
        with urllib.request.urlopen(health_req, timeout=5) as resp:
            health_body = resp.read().decode("utf-8", errors="replace")
        result: dict[str, Any] = {
            "reachable": True,
            "message": "ok",
            "health": health_body[:500],
        }
        if api_key:
            status_req = urllib.request.Request(
                base_url.rstrip("/") + "/auth/status",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(status_req, timeout=5) as resp:
                result["status"] = resp.read().decode("utf-8", errors="replace")[:500]
        return result
    except urllib.error.HTTPError as exc:
        return {
            "reachable": False,
            "message": f"HTTP {exc.code}",
            "body": exc.read().decode("utf-8", errors="replace")[:500],
        }
    except Exception as exc:
        return {
            "reachable": False,
            "message": str(exc),
        }


def import_token_to_pool(base_url: str, api_key: str, token: str) -> dict[str, Any]:
    if not base_url:
        raise RuntimeError("WINDSURF_POOL_API_BASE_URL 未配置")
    normalized = token.strip()
    if not normalized:
        raise RuntimeError("token 不能为空")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = json.dumps({"token": normalized}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/auth/login",
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = response.read().decode("utf-8", errors="replace")
            return {"ok": True, "status": response.status, "body": payload[:1000]}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code}: {body}") from exc
    except Exception as exc:
        raise RuntimeError(str(exc)) from exc


def render_index_html() -> str:
    return """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Windsurf Manager Control</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; background:#0f1117; color:#e5e7eb; margin:0; }
    .wrap { max-width: 1100px; margin: 0 auto; padding: 24px; }
    .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:16px; margin-bottom:16px; }
    .card { background:#171a21; border:1px solid #2b3140; border-radius:12px; padding:16px; }
    .actions { display:flex; gap:12px; margin:16px 0; flex-wrap: wrap; }
    button { background:#4f46e5; color:white; border:0; border-radius:10px; padding:10px 16px; cursor:pointer; }
    button.secondary { background:#1f2937; }
    button:disabled { opacity:.5; cursor:not-allowed; }
    pre { background:#0b0d12; border:1px solid #2b3140; border-radius:12px; padding:12px; overflow:auto; }
    table { width:100%; border-collapse: collapse; }
    th, td { text-align:left; padding:8px; border-bottom:1px solid #2b3140; font-size:14px; }
    .ok { color:#34d399; }
    .bad { color:#f87171; }
    .muted { color:#9ca3af; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Windsurf Manager Control</h1>
    <p class="muted">先看配置状态，再点补池。容器模式会自动优先使用 host.docker.internal 对接宿主机 SSH 隧道。</p>

    <div class="grid" id="cards"></div>

    <div class="actions">
      <button onclick="startJob(1)">补 1 个</button>
      <button onclick="startJob(3)">补 3 个</button>
      <button class="secondary" onclick="refreshAll()">刷新状态</button>
    </div>

    <div class="card" style="margin-bottom:16px;">
      <h3>手工导入 Token</h3>
      <p class="muted">还没配好 CloudMail 时，可以先把现成的 Windsurf token 直接灌进服务器池，先验证 channel 5 能不能承接。</p>
      <textarea id="manualToken" rows="4" style="width:100%; background:#0b0d12; color:#e5e7eb; border:1px solid #2b3140; border-radius:12px; padding:12px; box-sizing:border-box;" placeholder="粘贴 windsurf.com/show-auth-token 拿到的 token"></textarea>
      <div class="actions">
        <button onclick="importToken()">导入 Token</button>
      </div>
      <pre id="importResult">等待导入...</pre>
    </div>

    <div class="card">
      <h3>最近任务</h3>
      <pre id="job">加载中...</pre>
    </div>

    <div class="card" style="margin-top:16px;">
      <h3>最近日志</h3>
      <pre id="logs">加载中...</pre>
    </div>
  </div>
  <script>
    async function loadHealth() {
      const res = await fetch('/health');
      return res.json();
    }
    async function loadJob() {
      const res = await fetch('/jobs/latest');
      return res.json();
    }
    async function loadLogs() {
      const res = await fetch('/logs/latest');
      return res.text();
    }
    async function importToken() {
      const token = document.getElementById('manualToken').value.trim();
      const resultEl = document.getElementById('importResult');
      if (!token) {
        resultEl.textContent = '请先粘贴 token';
        return;
      }
      resultEl.textContent = '导入中...';
      const res = await fetch('/accounts/import-token', {
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({token})
      });
      const data = await res.json();
      resultEl.textContent = JSON.stringify(data, null, 2);
      if (res.ok) {
        document.getElementById('manualToken').value = '';
        await refreshAll();
      }
    }
    function card(title, value, ok) {
      return `<div class="card"><div class="muted">${title}</div><div class="${ok ? 'ok' : 'bad'}">${value}</div></div>`;
    }
    async function refreshAll() {
      const [health, job, logs] = await Promise.all([loadHealth(), loadJob(), loadLogs()]);
      const cards = [];
      cards.push(card('配置就绪', health.ready ? '是' : '否', health.ready));
      cards.push(card('池连通性', health.pool_probe?.reachable ? '已连接' : (health.pool_probe?.message || '失败'), !!health.pool_probe?.reachable));
      cards.push(card('Docker 模式', health.docker_mode ? '是' : '否', true));
      cards.push(card('最近任务状态', job.status || 'idle', job.status === 'success' || job.status === 'idle' || job.status === 'running'));
      document.getElementById('cards').innerHTML = cards.join('');
      document.getElementById('job').textContent = JSON.stringify(job, null, 2);
      document.getElementById('logs').textContent = logs || '暂无日志';
    }
    async function startJob(count) {
      const res = await fetch('/jobs/register', {
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({count})
      });
      const data = await res.json();
      if (!res.ok) {
        alert(data.message || '启动失败');
      }
      await refreshAll();
    }
    refreshAll();
    setInterval(refreshAll, 4000);
  </script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/" or self.path == "/index.html":
            body = render_index_html().encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/health":
            self._send_json(HTTPStatus.OK, config_checks())
            return
        if self.path == "/jobs/latest":
            self._send_json(HTTPStatus.OK, read_job_state())
            return
        if self.path == "/logs/latest":
            text = LOG_PATH.read_text(encoding="utf-8") if LOG_PATH.exists() else ""
            body = text.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path == "/accounts/import-token":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
            except Exception:
                self._send_json(HTTPStatus.BAD_REQUEST, {"message": "请求体不是合法 JSON"})
                return
            env_values = load_env_file(ENV_PATH)
            try:
                result = import_token_to_pool(
                    (env_values.get("WINDSURF_POOL_API_BASE_URL") or "").strip(),
                    (env_values.get("WINDSURF_POOL_API_KEY") or "").strip(),
                    str(payload.get("token") or ""),
                )
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"message": str(exc)})
                return
            self._send_json(HTTPStatus.OK, result)
            return
        if self.path != "/jobs/register":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        state = read_job_state()
        if state.get("status") == "running":
            self._send_json(HTTPStatus.CONFLICT, {"message": "已有补池任务在运行"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"message": "请求体不是合法 JSON"})
            return
        count = int(payload.get("count") or 0)
        if count not in {1, 3}:
            self._send_json(HTTPStatus.BAD_REQUEST, {"message": "count 仅支持 1 或 3"})
            return
        checks = config_checks()
        if not checks.get("ready"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"message": "配置未就绪，请先修正 .env 或池地址连通性"})
            return
        thread = threading.Thread(target=run_worker, args=(count,), daemon=True)
        thread.start()
        self._send_json(HTTPStatus.OK, {"success": True, "message": "任务已启动", "count": count})


def main() -> int:
    ensure_dirs()
    server = ThreadingHTTPServer(("0.0.0.0", CONTROL_PORT), Handler)
    print(f"Windsurf manager control server listening on http://127.0.0.1:{CONTROL_PORT}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
