"""Authentication and user-ownership enforcement.

Derives the authenticated user ID strictly from a verified Firebase ID token.
Never trusts a client-supplied user_id.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.settings import Settings, get_settings

logger = logging.getLogger(__name__)
bearer_scheme = HTTPBearer(auto_error=False)

_firebase_app: Any = None
_firebase_init_attempted = False


@dataclass(frozen=True)
class AuthenticatedUser:
    uid: str
    email: str | None = None
    email_verified: bool = False
    auth_provider: str = "firebase"


def _load_firebase_certificate(settings: Settings, credentials_module: Any) -> Any | None:
    """Resolve Firebase Admin Certificate from env JSON, base64 env, or file path.

    Never logs credential contents or private keys.
    """
    if settings.firebase_credentials_json:
        raw_dict = json.loads(settings.firebase_credentials_json)
        return credentials_module.Certificate(raw_dict)
    if settings.firebase_credentials_base64:
        decoded = base64.b64decode(settings.firebase_credentials_base64).decode("utf-8")
        raw_dict = json.loads(decoded)
        return credentials_module.Certificate(raw_dict)
    if settings.firebase_credentials_path:
        return credentials_module.Certificate(settings.firebase_credentials_path)
    return None


def get_firebase_app(settings: Settings) -> Any:
    """Lazily initialize Firebase Admin SDK when credentials are configured."""
    global _firebase_app, _firebase_init_attempted
    if _firebase_app is not None:
        return _firebase_app
    if _firebase_init_attempted:
        return None
    _firebase_init_attempted = True

    try:
        import firebase_admin
        from firebase_admin import credentials

        if firebase_admin._apps:
            _firebase_app = firebase_admin.get_app()
            return _firebase_app

        options: dict[str, str] = {}
        if settings.firebase_project_id:
            options["projectId"] = settings.firebase_project_id
        if settings.firebase_storage_bucket:
            options["storageBucket"] = settings.firebase_storage_bucket

        cert = _load_firebase_certificate(settings, credentials)
        if cert is not None:
            _firebase_app = firebase_admin.initialize_app(cert, options or None)
            logger.info("Firebase Admin SDK initialized from configured service account credentials.")
            return _firebase_app

        if settings.storage_backend == "firestore":
            # Use Application Default Credentials when explicitly running on Firestore
            _firebase_app = firebase_admin.initialize_app(options=options or None)
            logger.info("Firebase Admin SDK initialized using Application Default Credentials.")
            return _firebase_app
    except Exception as exc:  # pragma: no cover - depends on external creds
        logger.warning("Firebase Admin SDK not initialized: %s", type(exc).__name__)
        _firebase_app = None
    return _firebase_app


def _verify_firebase_token(token: str, settings: Settings) -> AuthenticatedUser:
    app = get_firebase_app(settings)
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured. Provide Firebase credentials.",
        )
    try:
        from firebase_admin import auth

        decoded = auth.verify_id_token(
            token,
            app=app,
            check_revoked=False,
            clock_skew_seconds=10,
        )
        uid = decoded.get("uid")
        if not uid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing valid user identifier.",
            )
        return AuthenticatedUser(
            uid=str(uid),
            email=decoded.get("email"),
            email_verified=bool(decoded.get("email_verified", False)),
            auth_provider="firebase",
        )
    except HTTPException:
        raise
    except Exception as exc:
        err_name = type(exc).__name__
        logger.warning("Firebase ID token verification failed: %s", err_name)
        if err_name == "ExpiredIdTokenError":
            detail = "Firebase authentication token expired. Refreshing session required."
        elif err_name == "RevokedIdTokenError":
            detail = "Firebase authentication token has been revoked. Please sign in again."
        else:
            detail = "Invalid or expired Firebase authentication token."
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Resolve the currently authenticated user for protected endpoints."""
    # Explicit, opt-in local/test override only when NOT in production
    if settings.allow_dev_auth and settings.app_env in {"development", "test"}:
        dev_uid = request.headers.get("X-Dev-User-Id", "").strip()
        if dev_uid and credentials is None:
            return AuthenticatedUser(
                uid=dev_uid,
                email=request.headers.get("X-Dev-User-Email"),
                email_verified=True,
                auth_provider="dev_header",
            )

    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer ID token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials.strip()
    if settings.allow_dev_auth and settings.app_env in {"development", "test"} and token.startswith("dev:"):
        uid = token.split(":", 1)[1].strip()
        if not uid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid development token format.",
            )
        return AuthenticatedUser(uid=uid, email=f"{uid}@local.spendwise", email_verified=True, auth_provider="dev_token")

    return _verify_firebase_token(token, settings)


def assert_owner(resource_user_id: str | None, current_user: AuthenticatedUser) -> None:
    """Enforce strict user ownership on loaded resources."""
    if not resource_user_id or resource_user_id != current_user.uid:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this resource.",
        )
