from dataclasses import dataclass
import hmac
import json
import logging
import os
from typing import Literal, cast

from fastapi import Depends, Header, HTTPException, status
import jwt

logger = logging.getLogger(__name__)

Role = Literal["reporter", "tech", "admin"]
VALID_ROLES: set[str] = {"reporter", "tech", "admin"}


@dataclass(frozen=True)
class Principal:
    subject: str
    role: Role
    department_id: int | None
    auth_type: Literal["jwt", "api_key"]


class ForbiddenError(Exception):
    pass


def _load_api_keys() -> dict[str, Principal]:
    raw = os.getenv("API_KEYS_JSON", "").strip()
    if not raw:
        return {
            "dev-ingest-dept-1": Principal("ingest-d1", "reporter", 1, "api_key"),
            "dev-worker-tech-1": Principal("worker-d1", "tech", 1, "api_key"),
        }

    parsed = json.loads(raw)
    keys: dict[str, Principal] = {}
    for api_key, entry in parsed.items():
        role = entry["role"]
        department_id = entry.get("department_id")
        if role not in VALID_ROLES:
            raise ValueError(f"Nieprawidłowa rola w API_KEYS_JSON: {role}")
        if role != "admin" and not isinstance(department_id, int):
            raise ValueError(f"Brak department_id dla klucza {entry.get('subject')}")
        keys[api_key] = Principal(
            subject=str(entry["subject"]),
            role=cast(Role, role),
            department_id=None if role == "admin" else department_id,
            auth_type="api_key",
        )
    return keys


def _single_api_key_principal() -> tuple[str, Principal] | None:
    expected_key = os.getenv("API_KEY", "").strip()
    if not expected_key:
        return None
    role = os.getenv("API_KEY_ROLE", "tech").strip()
    if role not in VALID_ROLES:
        logger.warning("Nieprawidłowa rola w API_KEY_ROLE: %s", role)
        raise ValueError(f"Nieprawidłowa rola w API_KEY_ROLE: {role}")
    dept_raw = os.getenv("API_KEY_DEPARTMENT_ID", "1").strip()
    dept_id = None if role == "admin" else int(dept_raw)
    return expected_key, Principal(
        subject=os.getenv("API_KEY_SUBJECT", "service-client"),
        role=cast(Role, role),
        department_id=dept_id,
        auth_type="api_key",
    )


def _principal_from_jwt(token: str) -> Principal:
    secret = os.getenv("JWT_SECRET", "dev-only-change-me-32-bytes-minimum")
    issuer = os.getenv("JWT_ISSUER", "pawoom-auth")
    audience = os.getenv("JWT_AUDIENCE", "pawoom-api")

    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["sub", "exp", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Nieprawidłowy lub wygasły JWT.",
        ) from exc

    role = claims.get("role")
    department_id = claims.get("department_id")
    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nieprawidłowa rola w tokenie.",
        )
    if role != "admin" and (
        isinstance(department_id, bool)
        or not isinstance(department_id, int)
        or department_id <= 0
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak poprawnego department_id w tokenie.",
        )

    return Principal(
        subject=str(claims["sub"]),
        role=cast(Role, role),
        department_id=None if role == "admin" else department_id,
        auth_type="jwt",
    )


def get_principal(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Principal:
    if authorization is not None:
        if not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Oczekiwano nagłówka Bearer.",
            )
        token = authorization.removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Pusty token Bearer.",
            )
        logger.info("Uwierzytelnianie przez nagłówek Authorization (JWT).")
        return _principal_from_jwt(token)

    if x_api_key:
        single = _single_api_key_principal()
        if single is not None and hmac.compare_digest(x_api_key, single[0]):
            logger.info("Uwierzytelniono przez API_KEY jako '%s'.", single[1].subject)
            return single[1]

        for stored_key, principal in _load_api_keys().items():
            if hmac.compare_digest(x_api_key, stored_key):
                logger.info(
                    "Uwierzytelniono przez API_KEYS_JSON jako '%s'.",
                    principal.subject,
                )
                return principal

        logger.warning("Odrzucono żądanie: nieprawidłowy X-API-Key.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Nieprawidłowy X-API-Key.",
            headers={"WWW-Authenticate": "Bearer, ApiKey"},
        )

    logger.warning("Odrzucono żądanie: brak JWT i X-API-Key.")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Brak lub nieprawidłowe dane uwierzytelniające.",
        headers={"WWW-Authenticate": "Bearer, ApiKey"},
    )


require_api_key = get_principal


def require_roles(*allowed: Role):
    def _dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Brak uprawnień dla tej roli.",
            )
        return principal

    return _dependency


def assert_department_access(principal: Principal, department_id: int) -> None:
    if principal.role == "admin":
        return
    if principal.department_id != department_id:
        raise ForbiddenError("Brak dostępu do wskazanego działu.")


def resolve_department_filter(
    principal: Principal, requested_department_id: int | None
) -> int | None:
    if principal.role == "admin":
        return requested_department_id
    if (
        requested_department_id is not None
        and requested_department_id != principal.department_id
    ):
        raise ForbiddenError("Brak dostępu do wskazanego działu.")
    return principal.department_id
