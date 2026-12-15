from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import os


from fastapi import FastAPI, HTTPException, Request, Response
import httpx
from py_eureka_client.eureka_client import EurekaClient

GATEWAY_HEADER = "lab4"
TIMEOUT_SECONDS = float(os.getenv("GATEWAY_TIMEOUT_SECONDS", "5.0"))

FALLBACK_URLS = {
    "REPORT-SERVICE": os.getenv("REPORT_SERVICE_URL", "http://127.0.0.1:8101"),
    "NOTIFICATION-SERVICE": os.getenv(
        "NOTIFICATION_SERVICE_URL", "http://127.0.0.1:8102"
    ),
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    eureka_client = EurekaClient(
        eureka_server=os.getenv("EUREKA_SERVER_URL", "http://127.0.0.1:8761"),
        eureka_context="/eureka",
        app_name=os.getenv("SERVICE_NAME", "API-GATEWAY"),
        instance_ip=os.getenv("INSTANCE_IP", "127.0.0.1"),
        instance_host=os.getenv("INSTANCE_HOST", "localhost"),
        instance_port=int(os.getenv("SERVICE_PORT", "8080")),
        strict_service_error_policy=False,
    )
    app.state.eureka_client = eureka_client
    started = False
    try:
        await eureka_client.start()
        started = True
        yield
    finally:
        if started:
            try:
                await eureka_client.stop()
            except Exception:
                pass


app = FastAPI(title="LAB4 API Gateway", lifespan=lifespan)


def _resolve_service_base_url(request: Request, logical_name: str) -> str:
    eureka_client = getattr(request.app.state, "eureka_client", None)
    if eureka_client is not None:
        try:
            apps = getattr(eureka_client, "_EurekaClient__applications", None)
            if apps is not None:
                application = apps.get_application(logical_name.upper())
                if application and application.up_instances:
                    inst = application.up_instances[0]
                    host = inst.ipAddr or inst.hostName
                    port = inst.port.port
                    return f"http://{host}:{port}"
        except Exception:
            pass

    fallback = FALLBACK_URLS.get(logical_name.upper())
    if fallback:
        return fallback

    raise HTTPException(
        status_code=503,
        detail=f"Usługa {logical_name} jest niedostępna w rejestrze.",
    )


async def _proxy(
    request: Request, logical_service: str, downstream_path: str
) -> Response:
    base_url = _resolve_service_base_url(request, logical_service)
    url = f"{base_url.rstrip('/')}/{downstream_path.lstrip('/')}"

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length"}
    }
    body = await request.body()

    try:
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS, trust_env=False
        ) as client:
            downstream_resp = await client.request(
                method=request.method,
                url=url,
                params=request.query_params,
                content=body if body else None,
                headers=headers,
            )
    except httpx.TimeoutException:
        return Response(
            content=f'{{"detail":"Przekroczono czas oczekiwania na {logical_service}."}}',
            status_code=503,
            headers={"x-gateway": GATEWAY_HEADER},
            media_type="application/json",
        )
    except httpx.HTTPError as exc:
        return Response(
            content=f'{{"detail":"Błąd połączenia z {logical_service}: {exc}"}}',
            status_code=503,
            headers={"x-gateway": GATEWAY_HEADER},
            media_type="application/json",
        )

    response_headers = {
        k: v
        for k, v in downstream_resp.headers.items()
        if k.lower() not in {"content-length", "transfer-encoding", "connection"}
    }
    response_headers["x-gateway"] = GATEWAY_HEADER

    return Response(
        content=downstream_resp.content,
        status_code=downstream_resp.status_code,
        headers=response_headers,
        media_type=downstream_resp.headers.get("content-type"),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "API-GATEWAY"}


@app.api_route(
    "/api/reports",
    methods=["GET", "POST"],
)
async def proxy_reports_root(request: Request) -> Response:
    return await _proxy(request, "REPORT-SERVICE", "/reports")


@app.api_route(
    "/api/reports/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
)
async def proxy_reports(path: str, request: Request) -> Response:
    return await _proxy(request, "REPORT-SERVICE", f"/reports/{path}")


@app.api_route(
    "/api/notifications",
    methods=["GET", "POST"],
)
async def proxy_notifications_root(request: Request) -> Response:
    return await _proxy(request, "NOTIFICATION-SERVICE", "/notifications")


@app.api_route(
    "/api/notifications/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
)
async def proxy_notifications(path: str, request: Request) -> Response:
    return await _proxy(request, "NOTIFICATION-SERVICE", f"/notifications/{path}")