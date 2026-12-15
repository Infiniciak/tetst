import html
import subprocess
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
VENV_PYTHON = BASE_DIR / ".venv" / "Scripts" / "python.exe"
PYTHON_EXE = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable

ALLOWED_COMMANDS = {
    "up": ["docker", "compose", "up", "-d"],
    "up_build": ["docker", "compose", "up", "-d", "--build"],
    "ps": ["docker", "compose", "ps"],
    "restart_gw": ["docker", "compose", "restart", "api-gateway"],
    "down": ["docker", "compose", "down"],
    "pytest": [PYTHON_EXE, "-m", "pytest", "-q"],
}

ALLOWED_URLS = {
    "reports": "http://127.0.0.1:8080/api/reports",
    "dept1": "http://127.0.0.1:8080/api/departments/1",
    "dept_info1": "http://127.0.0.1:8080/api/reports/1/department-info",
    "eureka": "http://127.0.0.1:8761/",
}


def run_cmd(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        out = (proc.stdout or "") + ("\n--- STDERR ---\n" + proc.stderr if proc.stderr else "")
        return f"$ {' '.join(cmd)}\n[exit code: {proc.returncode}]\n\n{out.strip()}"
    except Exception as exc:
        return f"$ {' '.join(cmd)}\n[error]: {exc}"


def check_url(url: str) -> str:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return f"GET {url}\nHTTP {resp.status}\n\n{body}"
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return f"GET {url}\nHTTP {exc.code}\n\n{body}"
    except Exception as exc:
        return f"GET {url}\n[error]: {exc}"


def post_report(payload_json: str) -> str:
    url = "http://127.0.0.1:8080/api/reports"
    try:
        data = payload_json.encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return f"POST {url}\nHTTP {resp.status}\n\n{body}"
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return f"POST {url}\nHTTP {exc.code}\n\n{body}"
    except Exception as exc:
        return f"POST {url}\n[error]: {exc}"


def render_page(output: str = "Gotowe. Kliknij przycisk, aby uruchomić akcję.", payload: str = '{"department_id":1,"reported_by":"bartosz","report_type":"incident","description":"Printer offline"}') -> str:
    escaped_out = html.escape(output)
    escaped_payload = html.escape(payload)
    return f"""<!doctype html>
<html lang="pl">
<head>
  <meta charset="utf-8">
  <title>LAB6 Runner</title>
  <style>
    body {{ font-family: Arial, sans-serif; max-width: 960px; margin: 24px auto; padding: 0 16px; background: #f7f8fa; color: #111; }}
    h1 {{ font-size: 20px; margin-bottom: 12px; }}
    .row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }}
    button {{ padding: 8px 12px; cursor: pointer; border: 1px solid #888; background: #fff; border-radius: 4px; font-size: 13px; }}
    button:hover {{ background: #eef1f5; }}
    textarea {{ width: 100%; height: 64px; font-family: Consolas, monospace; font-size: 12px; padding: 8px; box-sizing: border-box; }}
    pre {{ background: #111317; color: #e6edf3; padding: 14px; border-radius: 6px; overflow: auto; min-height: 320px; font-size: 12px; line-height: 1.45; }}
  </style>
</head>
<body>
  <h1>LAB6 Runner ({html.escape(str(BASE_DIR))})</h1>

  <div class="row">
    <form method="post" action="/run"><input type="hidden" name="cmd" value="up"><button type="submit">docker compose up -d</button></form>
    <form method="post" action="/run"><input type="hidden" name="cmd" value="up_build"><button type="submit">docker compose up -d --build</button></form>
    <form method="post" action="/run"><input type="hidden" name="cmd" value="ps"><button type="submit">docker compose ps</button></form>
    <form method="post" action="/run"><input type="hidden" name="cmd" value="restart_gw"><button type="submit">restart api-gateway</button></form>
    <form method="post" action="/run"><input type="hidden" name="cmd" value="pytest"><button type="submit">pytest -q</button></form>
    <form method="post" action="/run"><input type="hidden" name="cmd" value="down"><button type="submit">docker compose down</button></form>
  </div>

  <div class="row">
    <form method="post" action="/http"><input type="hidden" name="target" value="reports"><button type="submit">GET /api/reports</button></form>
    <form method="post" action="/http"><input type="hidden" name="target" value="dept1"><button type="submit">GET /api/departments/1</button></form>
    <form method="post" action="/http"><input type="hidden" name="target" value="dept_info1"><button type="submit">GET /api/reports/1/department-info</button></form>
    <form method="post" action="/http"><input type="hidden" name="target" value="eureka"><button type="submit">GET Eureka (:8761)</button></form>
  </div>

  <form method="post" action="/post-report">
    <textarea name="payload">{escaped_payload}</textarea>
    <div class="row" style="margin-top: 8px;">
      <button type="submit">POST /api/reports</button>
    </div>
  </form>

  <pre>{escaped_out}</pre>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send_html(self, content: str, status: int = 200) -> None:
        raw = content.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self._send_html(render_page())
        else:
            self._send_html("Not Found", 404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        form = parse_qs(raw)
        path = urlparse(self.path).path

        if path == "/run":
            cmd_key = form.get("cmd", [""])[0]
            cmd = ALLOWED_COMMANDS.get(cmd_key)
            result = run_cmd(cmd) if cmd else f"Nieznana komenda: {cmd_key}"
            self._send_html(render_page(result))
        elif path == "/http":
            target = form.get("target", [""])[0]
            url = ALLOWED_URLS.get(target)
            result = check_url(url) if url else f"Nieznany cel: {target}"
            self._send_html(render_page(result))
        elif path == "/post-report":
            payload = form.get("payload", ["{}"])[0]
            result = post_report(payload)
            self._send_html(render_page(result, payload=payload))
        else:
            self._send_html("Not Found", 404)

    def log_message(self, format: str, *args) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8787), Handler)
    print("LAB6 Runner działa na http://127.0.0.1:8787 (Ctrl+C aby zatrzymać)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()