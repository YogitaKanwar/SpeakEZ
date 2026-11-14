"""Anonymous bearer identities, bounded request rates and safe HTTP headers."""

import hashlib
import hmac
import os
import secrets
import threading
import time
import uuid
from collections import OrderedDict, deque

from fastapi import APIRouter, Header
from starlette.responses import JSONResponse

import config

router = APIRouter()
_development_secret = secrets.token_hex(32)


def identity_token(user_id: str) -> str:
    secret = config.APP_SECRET or _development_secret
    return hmac.new(secret.encode(), user_id.encode(), hashlib.sha256).hexdigest()


def valid_identity(user_id: str, token: str) -> bool:
    if not isinstance(token, str) or len(token) != 64 or any(character not in "0123456789abcdef" for character in token):
        return False
    try:
        canonical = str(uuid.UUID(user_id))
    except (ValueError, TypeError, AttributeError):
        return False
    return canonical == user_id and hmac.compare_digest(identity_token(user_id), token)


@router.post("/identity", status_code=201)
def create_identity(x_user_id: str | None = Header(default=None)):
    # Only local development may adopt an existing prototype UUID. Public
    # deployments always mint IDs on the server; knowing a UUID grants no token.
    try:
        user_id = str(uuid.UUID(x_user_id)) if x_user_id and not config.PRODUCTION else str(uuid.uuid4())
    except ValueError:
        user_id = str(uuid.uuid4())
    return {"user_id": user_id, "token": identity_token(user_id), "identity_type": "anonymous_bearer"}


class RequestSecurity:
    def __init__(self, app):
        self.app = app
        self.buckets = OrderedDict()
        self.lock = threading.Lock()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        path, method = scope["path"], scope["method"]
        public = path in {"/health", "/ready", "/identity"} or method == "OPTIONS"
        if config.PRODUCTION and not public:
            user_id = headers.get(b"x-user-id", b"").decode("latin1")
            token = headers.get(b"x-user-token", b"").decode("latin1")
            if not valid_identity(user_id, token):
                return await JSONResponse({"detail": "A valid anonymous identity token is required."}, 401)(scope, receive, send)
        if not public or path == "/identity":
            client = (scope.get("client") or ("unknown", 0))[0]
            limit = max(1, int(os.getenv("RATE_LIMIT_PER_MINUTE", "60" if config.PRODUCTION else "10000")))
            now = time.monotonic()
            with self.lock:
                # IP-based limits cannot be bypassed by generating new UUIDs.
                bucket = self.buckets.pop(client, deque())
                while bucket and now - bucket[0] >= 60:
                    bucket.popleft()
                allowed = len(bucket) < limit
                if allowed:
                    bucket.append(now)
                self.buckets[client] = bucket
                while len(self.buckets) > 10000:
                    self.buckets.popitem(last=False)
            if not allowed:
                return await JSONResponse({"detail": "Too many requests. Try again in one minute."}, 429,
                                          headers={"Retry-After": "60"})(scope, receive, send)

        async def secure_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []),
                                      (b"cache-control", b"no-store"),
                                      (b"x-content-type-options", b"nosniff"),
                                      (b"referrer-policy", b"no-referrer"),
                                      (b"x-frame-options", b"DENY")]
            await send(message)
        await self.app(scope, receive, secure_send)
