from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys

import jwt

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def make_auth_headers(
    sub: str = "szef",
    role: str = "admin",
    department_id: int | None = None,
) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": sub,
            "role": role,
            "department_id": None if role == "admin" else department_id,
            "iss": os.getenv("JWT_ISSUER", "pawoom-auth"),
            "aud": os.getenv("JWT_AUDIENCE", "pawoom-api"),
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        os.getenv("JWT_SECRET", "dev-only-change-me-32-bytes-minimum"),
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}
