from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from fastapi import Request
import httpx
import jwt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEMO_USERS = {
    "anna": ("reporter", 1),
    "marek": ("tech", 1),
    "piotr": ("tech", 2),
    "szef": ("admin", None),
}

def _mint_jwt(subject: str, role: str, department_id: int | None) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": subject,
            "role": role,
            "department_id": None if role == "admin" else department_id,
            "iss": os.getenv("JWT_ISSUER", "pawoom-auth"),
            "aud": os.getenv("JWT_AUDIENCE", "pawoom-api"),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=60)).timestamp()),
        },
        os.getenv("JWT_SECRET", "dev-only-change-me-32-bytes-minimum"),
        algorithm="HS256",
    )

ROOT = Path(__file__).resolve().parent
DASHBOARD_FILE = ROOT / "dashboard.html"
GATEWAY = "http://127.0.0.1:8080"
PYTHON_EXE = sys.executable

BASE_PYTEST = [
    PYTHON_EXE,
    "-m",
    "pytest",
    "-v",
    "--tb=short",
    "-W",
    "ignore",
    "--no-header",
]

ALLOWED = {
    "up": ["docker", "compose", "up", "--build", "-d"],
    "ps": ["docker", "compose", "ps"],
    "logs": [
        "docker",
        "compose",
        "logs",
        "--tail=60",
        "api-gateway",
        "report-service",
        "notification-service",
    ],
    "restart_notif": ["docker", "compose", "restart", "notification-service"],
    "pytest_unit": [*BASE_PYTEST, "--ignore=tests/test_containerized_system.py"],
    "pytest_report": [
        *BASE_PYTEST,
        "--ignore=tests/test_containerized_system.py",
        "-k",
        "report",
    ],
    "pytest_notif": [
        *BASE_PYTEST,
        "--ignore=tests/test_containerized_system.py",
        "-k",
        "notif",
    ],
    "pytest_gateway": [
        *BASE_PYTEST,
        "--ignore=tests/test_containerized_system.py",
        "-k",
        "gateway or cache",
    ],
    "pytest_int": [*BASE_PYTEST, "tests/test_containerized_system.py"],
    "down": ["docker", "compose", "down"],
    "down_v": ["docker", "compose", "down", "-v"],
}



class Handler(BaseHTTPRequestHandler):
    def _session_token(self) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get("helpdesk_jwt")
        return morsel.value if morsel else None

    def _cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key")
        self.send_header("Access-Control-Allow-Private-Network", "true")


    def _send_json(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._cors_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def _check_infra(self):
      checks = {
          "eureka": [
              "docker",
              "compose",
              "exec",
              "-T",
              "eureka",
              "wget",
              "-qO-",
              "http://127.0.0.1:8761/actuator/health",
          ],
          "redis": [
              "docker",
              "compose",
              "exec",
              "-T",
              "redis",
              "redis-cli",
              "ping",
          ],
          "rabbitmq": [
              "docker",
              "compose",
              "exec",
              "-T",
              "rabbitmq",
              "rabbitmq-diagnostics",
              "-q",
              "ping",
          ],
          "report": [
              "docker",
              "compose",
              "exec",
              "-T",
              "report-service",
              "python",
              "-c",
              (
                  "import urllib.request;"
                  " print(urllib.request.urlopen('http://127.0.0.1:8101/health').status)"
              ),
          ],
          "notification": [
              "docker",
              "compose",
              "exec",
              "-T",
              "notification-service",
              "python",
              "-c",
              (
                  "import urllib.request;"
                  " print(urllib.request.urlopen('http://127.0.0.1:8102/health').status)"
              ),
          ],
      }
      target = self.path.removeprefix("/infra/").strip("/")
      selected = (
          {target: checks[target]}
          if target in checks
          else (checks if target == "all" else {})
      )
      if not selected:
        self._send_json(404, {"detail": f"Nieznana usluga: {target}"})
        return

      out = {}
      for name, cmd in selected.items():
        try:
          proc = subprocess.run(
              cmd,
              cwd=str(ROOT),
              capture_output=True,
              text=True,
              encoding="utf-8",
              errors="replace",
              timeout=10,
          )
          text = (proc.stdout or proc.stderr).strip().splitlines()
          out[name] = {
              "ok": proc.returncode == 0,
              "detail": text[-1] if text else f"rc={proc.returncode}",
          }
        except Exception as exc:
          out[name] = {"ok": False, "detail": str(exc)}

      ok_all = all(item["ok"] for item in out.values())
      self._send_json(200 if ok_all else 503, out)

    def _check_services_health(self):
        results = {}
        for name, path in (
            ("report-service", "/api/reports"),
            ("notification-service", "/api/notifications"),
        ):
            req = urllib.request.Request(GATEWAY + path, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    results[name] = f"ok ({resp.status})"
            except urllib.error.HTTPError as e:
                results[name] = (
                    f"ok ({e.code})" if e.code in (401, 403) else f"error ({e.code})"
                )
            except Exception as e:
                results[name] = f"down ({e})"
        all_ok = all(v.startswith("ok") for v in results.values())
        self._send_json(200 if all_ok else 503, results)

    def _proxy_api(self, method: str):
        url = GATEWAY + self.path
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else None
        headers = {}
        for name in ("Content-Type", "Authorization", "X-API-Key"):
            value = self.headers.get(name)
            if value:
                headers[name] = value

        if "Authorization" not in headers and "X-API-Key" not in headers:
            cookie_token = self._session_token()
            if cookie_token:
                headers["Authorization"] = f"Bearer {cookie_token}"
            fallback_key = os.getenv("RUNNER_API_KEY", "").strip()
            if fallback_key:
                headers["X-API-Key"] = fallback_key

        req = urllib.request.Request(url, data=body, headers=headers, method=method)

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status, raw = resp.status, resp.read()
                ctype = resp.headers.get("Content-Type", "application/json; charset=utf-8")
                xcache = resp.headers.get("X-Cache")
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
            ctype = e.headers.get("Content-Type", "application/json; charset=utf-8")
            xcache = e.headers.get("X-Cache")
        except Exception as e:
            self._send_json(502, {"detail": f"Gateway niedostępny: {e}"})
            return

        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if xcache:
            self.send_header("X-Cache", xcache)
        self._cors_headers()
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors_headers()
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if path == "/app":
            html = (ROOT / "app_ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        if self.path == "/api/health":
            self._check_services_health()
            return
        if self.path.startswith("/api/"):
            self._proxy_api("GET")
            return
        if self.path in ("/", "/dashboard.html"):
            if not DASHBOARD_FILE.exists():
                self._send_json(404, {"detail": f"Brak pliku {DASHBOARD_FILE.name} w {ROOT}"})
                return
            html = DASHBOARD_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        if path == "/app":
            html = (ROOT / "app_ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if path == "/auth/me":
            token = self._session_token()
            if not token:
                self._send_json(401, {"detail": "Brak aktywnej sesji."})
                return
            claims = jwt.decode(
                token,
                os.getenv("JWT_SECRET", "dev-only-change-me-32-bytes-minimum"),
                algorithms=["HS256"],
                audience=os.getenv("JWT_AUDIENCE", "pawoom-api"),
                issuer=os.getenv("JWT_ISSUER", "pawoom-auth"),
            )
            self._send_json(
                200,
                {
                    "subject": claims["sub"],
                    "role": claims["role"],
                    "department_id": claims.get("department_id"),
                },
            )
            return
        if self.path.startswith("/infra/"):
            self._check_infra()
            return
        elif self.path == "/health":
            self._send_json(200, {"status": "ok", "cwd": str(ROOT), "python": PYTHON_EXE})
        elif self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._send_json(404, {"detail": "Not found"})

    def do_POST(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if self.path.startswith("/api/"):
            self._proxy_api("POST")
            return
        if self.path == "/dev-token":
            from datetime import datetime, timedelta, timezone
            import jwt

            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or "{}")
            role = data.get("role", "admin")
            if role not in ("reporter", "tech", "admin"):
                self._send_json(400, {"detail": f"Nieprawidłowa rola: {role}"})
                return

            department_id = None if role == "admin" else int(data.get("department_id", 1))
            subject = str(data.get("subject") or f"dev-{role}")
            now = datetime.now(timezone.utc)
            token = jwt.encode(
                {
                    "sub": subject,
                    "role": role,
                    "department_id": department_id,
                    "iss": os.getenv("JWT_ISSUER", "pawoom-auth"),
                    "aud": os.getenv("JWT_AUDIENCE", "pawoom-api"),
                    "iat": int(now.timestamp()),
                    "exp": int((now + timedelta(minutes=60)).timestamp()),
                },
                os.getenv("JWT_SECRET", "dev-only-change-me-32-bytes-minimum"),
                algorithm="HS256",
            )
            self._send_json(200, {"token": token})
            return

        if path == "/auth/login":
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length) or "{}")
            username = str(data.get("username", "")).strip().lower()
            if username not in DEMO_USERS:
                self._send_json(401, {"detail": "Nieznany użytkownik."})
                return

            role, department_id = DEMO_USERS[username]
            token = _mint_jwt(username, role, department_id)
            body = json.dumps(
                {"subject": username, "role": role, "department_id": department_id}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header(
                "Set-Cookie",
                f"helpdesk_jwt={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=3600",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/auth/logout":
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header(
                "Set-Cookie",
                "helpdesk_jwt=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        
        if path != "/run":
            self._send_json(404, {"detail": "Not found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        data = json.loads(self.rfile.read(length) or "{}")
        cmd_id = data.get("id", "")
        args = ALLOWED.get(cmd_id)
        if not args:
            self._send_json(400, {"detail": f"Niedozwolone polecenie: {cmd_id}"})
            return

        env = os.environ.copy()

        try:
            proc = subprocess.run(
                args,
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            self._send_json(504, {"output": "Przekroczono limit 180 s"})
            return

        out = (proc.stdout + "\n" + proc.stderr).strip()
        self._send_json(
            200 if proc.returncode == 0 else 500,
            {
                "returncode": proc.returncode,
                "output": out[-6000:] if out else f"Zakończono kodem {proc.returncode}",
            },
        )

    def do_PATCH(self):
        if self.path.startswith("/api/"):
            self._proxy_api("PATCH")
            return
        self._send_json(404, {"detail": "Not found"})

    def do_PUT(self):
        if self.path.startswith("/api/"):
            self._proxy_api("PUT")
            return
        self._send_json(404, {"detail": "Not found"})

    def do_DELETE(self):
        if self.path.startswith("/api/"):
            self._proxy_api("DELETE")
            return
        self._send_json(404, {"detail": "Not found"})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8099), Handler)
    print("Dashboard i Runner działają pod adresem: http://127.0.0.1:8099/")
    server.serve_forever()

