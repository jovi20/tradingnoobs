"""Personal deployment only. Both Cloudflare Access and the app session must pass."""
import asyncio
import logging
import os
import secrets
import subprocess
import sys
import threading
import time
import weakref

import httpx
import uvicorn
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from jose import jwt, JOSEError
from sqlalchemy.orm import Session

os.environ['SECRET_KEY'] = secrets.token_urlsafe(48)
from main import app
import personal_admin
from personal_admin import router as personal_router
from database import SessionLocal, get_db
from models import FeatureFlag, User, UserSettings
from release_profile import RuntimeCapability, get_deployment_capability_allowlist
from services.auth_service import (
    create_authenticated_session,
    create_user,
    get_current_user,
    normalize_email,
)
from services.capability_service import (
    capability_rollout_flag_key,
    is_effective_capability_enabled,
)
from services.security_audit_service import add_security_audit_event
from outbox_relay_cli import relay_once
from job_worker_cli import run_worker_batch

OWNER = normalize_email(os.environ['OWNER_EMAIL'])
ISSUER = os.environ['ACCESS_ISSUER']
AUD = os.environ['ACCESS_AUD']
app.include_router(personal_router)

JWT_LEEWAY_SECONDS = 60
JWKS_CACHE_TTL_SECONDS = 600
JWKS_REFRESH_COOLDOWN_SECONDS = 30
JWKS_TIMEOUT_SECONDS = 6
JWKS_RETRY_DELAY_SECONDS = 0.3
JWKS_MAX_ATTEMPTS = 2

keys: dict[str, dict] = {}
expires: float = 0.0
last_jwks_refresh: float | None = None
_jwks_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)


class AccessVerificationUnavailable(Exception):
    """Raised when Cloudflare Access JWKS cannot be fetched to verify a token."""


def _get_jwks_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _jwks_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _jwks_locks[loop] = lock
    return lock


def _cooldown_elapsed(now: float) -> bool:
    return last_jwks_refresh is None or (now - last_jwks_refresh) >= JWKS_REFRESH_COOLDOWN_SECONDS


def _normalize_origin(value: str | None) -> str:
    if not isinstance(value, str):
        return ''
    return value.strip().rstrip('/')


def _allowed_origins() -> set[str]:
    raw = os.environ.get('CORS_ORIGINS', '')
    return {
        normalized
        for part in raw.split(',')
        if (normalized := _normalize_origin(part))
    }


def _is_allowed_origin(origin: str | None) -> bool:
    normalized = _normalize_origin(origin)
    return bool(normalized) and normalized in _allowed_origins()


async def _fetch_jwks() -> dict[str, dict]:
    url = ISSUER.rstrip('/') + '/cdn-cgi/access/certs'
    last_error: Exception | None = None
    for attempt in range(1, JWKS_MAX_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=JWKS_TIMEOUT_SECONDS) as client:
                result = await client.get(url)
                result.raise_for_status()
                payload = result.json()
            raw_keys = payload.get('keys') if isinstance(payload, dict) else None
            if not isinstance(raw_keys, list):
                raise ValueError('invalid_jwks_payload')
            parsed = {
                k['kid']: k
                for k in raw_keys
                if isinstance(k, dict)
                and k.get('kty') == 'RSA'
                and isinstance(k.get('kid'), str)
                and k['kid']
            }
            if not parsed:
                raise ValueError('empty_jwks')
            return parsed
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
            last_error = error
            logging.warning(
                'Access JWKS fetch failed: reason=upstream_error attempt=%d/%d error=%s',
                attempt,
                JWKS_MAX_ATTEMPTS,
                type(error).__name__,
            )
            if attempt < JWKS_MAX_ATTEMPTS and JWKS_RETRY_DELAY_SECONDS > 0:
                await asyncio.sleep(JWKS_RETRY_DELAY_SECONDS)
    logging.warning(
        'Access JWKS unavailable: reason=jwks_unavailable error=%s',
        type(last_error).__name__ if last_error is not None else 'UnknownError',
    )
    raise AccessVerificationUnavailable('jwks_unavailable')


async def _resolve_signing_key(kid: str) -> dict | None:
    global keys, expires, last_jwks_refresh
    now = time.monotonic()
    if not keys or now >= expires:
        async with _get_jwks_lock():
            now = time.monotonic()
            if not keys or now >= expires:
                fetched = await _fetch_jwks()
                refreshed_at = time.monotonic()
                keys = fetched
                expires = refreshed_at + JWKS_CACHE_TTL_SECONDS
                last_jwks_refresh = refreshed_at

    key = keys.get(kid)
    if key is not None:
        return key

    now = time.monotonic()
    if _cooldown_elapsed(now):
        async with _get_jwks_lock():
            key = keys.get(kid)
            if key is not None:
                return key
            now = time.monotonic()
            if _cooldown_elapsed(now):
                fetched = await _fetch_jwks()
                refreshed_at = time.monotonic()
                keys = fetched
                expires = refreshed_at + JWKS_CACHE_TTL_SECONDS
                last_jwks_refresh = refreshed_at
                key = keys.get(kid)
    return key


async def authorized(token):
    if not token or not isinstance(token, str) or not OWNER or not AUD:
        logging.warning('Access rejected: reason=missing_token_or_config')
        return False
    try:
        header = jwt.get_unverified_header(token)
        kid = header.get('kid') if isinstance(header, dict) else None
        if not isinstance(kid, str) or not kid:
            logging.warning('Access rejected: reason=invalid_header error=MissingKid')
            return False
    except (JOSEError, ValueError, TypeError, KeyError, AttributeError) as error:
        logging.warning('Access rejected: reason=invalid_header error=%s', type(error).__name__)
        return False

    key = await _resolve_signing_key(kid)
    if key is None:
        logging.warning('Access rejected: reason=unknown_kid')
        return False

    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=['RS256'],
            issuer=ISSUER,
            audience=AUD,
            options={
                'require_exp': True,
                'require_aud': True,
                'require_iss': True,
                'verify_exp': True,
                'verify_nbf': True,
                'leeway': JWT_LEEWAY_SECONDS,
            },
        )
    except (JOSEError, ValueError, TypeError, KeyError, AttributeError) as error:
        logging.warning('Access rejected: reason=jwt_invalid error=%s', type(error).__name__)
        return False

    email = claims.get('email')
    if claims.get('type') != 'app' or not isinstance(email, str) or normalize_email(email) != OWNER:
        logging.warning('Access rejected: reason=claim_mismatch')
        return False
    return True


@app.middleware('http')
async def private_only(request: Request, call_next):
    try:
        is_authorized = await authorized(request.headers.get('cf-access-jwt-assertion'))
    except AccessVerificationUnavailable:
        return JSONResponse(
            {'detail': 'Access verification temporarily unavailable'},
            status_code=503,
            headers={'Cache-Control': 'private, no-store'},
        )
    if not is_authorized:
        return JSONResponse({'detail': 'Access required'}, status_code=403)
    if request.method not in ('GET', 'HEAD') and not _is_allowed_origin(request.headers.get('origin')):
        return JSONResponse({'detail': 'Invalid origin'}, status_code=403)
    if request.url.path.rstrip('/') in ('/api/auth/register', '/api/auth/login', '/api/auth/change-password'):
        return JSONResponse({'detail': 'Access login only'}, status_code=403)
    path = request.url.path.rstrip('/')
    if path.startswith('/api/admin/') and not (path == '/api/admin/jobs' or path.startswith('/api/admin/jobs/')):
        return JSONResponse({'detail': 'Use personal administration'}, status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@app.post('/api/auth/access-session', include_in_schema=False)
def start_session(request: Request):
    with SessionLocal() as db:
        owner = db.query(User).filter_by(email_normalized=OWNER).one_or_none()
        if not owner or not owner.is_active or owner.role != 'admin' or owner.status != 'ACTIVE':
            raise HTTPException(403, 'Inactive journal owner')
        token = create_authenticated_session(db, owner, request.headers.get('user-agent'))
        return {'access_token': token}


@app.get('/api/personal/capabilities', include_in_schema=False)
def personal_capabilities(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if (
        current_user.email_normalized != OWNER
        or not current_user.is_active
        or current_user.role != 'admin'
        or current_user.status != 'ACTIVE'
    ):
        raise HTTPException(403, 'Inactive journal owner')
    return {
        capability.value: is_effective_capability_enabled(
            db,
            capability,
            actor_key=current_user.public_id,
        )
        for capability in RuntimeCapability
    }


def _ensure_decision_price_capability_flag(db: Session, owner: User) -> bool:
    if RuntimeCapability.DECISION_PRICE_EVIDENCE not in get_deployment_capability_allowlist():
        return False
    flag_key = capability_rollout_flag_key(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    flag = db.query(FeatureFlag).filter_by(key=flag_key).one_or_none()
    if (
        flag is not None
        and flag.enabled is True
        and flag.expires_at is None
        and flag.rollout_percentage is None
        and flag.actor_targets == []
    ):
        return False
    if flag is None:
        flag = FeatureFlag(
            key=flag_key,
            enabled=True,
            expires_at=None,
            rollout_percentage=None,
            actor_targets=[],
            description='Auto-enabled for personal deployment within allowlist',
        )
        db.add(flag)
    else:
        flag.enabled = True
        flag.expires_at = None
        flag.rollout_percentage = None
        flag.actor_targets = []
    add_security_audit_event(
        db,
        event_type='PERSONAL_CAPABILITY_FLAG_ENABLED',
        outcome='SUCCESS',
        actor_user_id=owner.id,
        subject_type='feature_flag',
        subject_public_id=flag_key,
        metadata={'capability': RuntimeCapability.DECISION_PRICE_EVIDENCE.value},
    )
    return True


def _personal_finnhub_key_provider(db: Session | None) -> str | None:
    if db is None:
        return None
    row = personal_admin.record(db, 'market')
    if row is None or not row.is_active:
        return None
    try:
        data = personal_admin.read(row)
    except Exception as error:
        logging.warning('Personal market credential unavailable: %s', type(error).__name__)
        return None
    if not isinstance(data, dict) or data.get('source') != 'finnhub':
        return None
    key = data.get('key')
    if not isinstance(key, str):
        return None
    cleaned = key.strip()
    return cleaned or None


def prepare():
    subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], check=True)
    with SessionLocal() as db:
        owner = db.query(User).one_or_none()
        if owner is None:
            owner = create_user(db, OWNER, secrets.token_urlsafe(42), timezone_name='Asia/Shanghai', commit=False)
            db.add(UserSettings(user_id=owner.id))
            add_security_audit_event(db, event_type='PERSONAL_OWNER_CREATED', outcome='SUCCESS', actor_user_id=owner.id)
        elif owner.email_normalized != OWNER:
            raise RuntimeError('Wrong journal database')
        if owner.role != 'admin':
            owner.role = 'admin'
            add_security_audit_event(db, event_type='PERSONAL_OWNER_PROMOTED', outcome='SUCCESS', actor_user_id=owner.id)
        _ensure_decision_price_capability_flag(db, owner)
        db.commit()


def _refresh_decision_price_once(now=None) -> int:
    if RuntimeCapability.DECISION_PRICE_EVIDENCE not in get_deployment_capability_allowlist():
        return 0
    with SessionLocal() as db:
        if not is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE):
            return 0
        from services.decision_price.credentials import set_finnhub_key_provider
        from services.decision_price.jobs import DECISION_PRICE_QUEUE, maybe_enqueue_daily_backfill

        set_finnhub_key_provider(_personal_finnhub_key_provider)
        enqueued = maybe_enqueue_daily_backfill(db, now)
        if enqueued is not None:
            db.commit()
    return run_worker_batch(
        session_factory=SessionLocal,
        queue_name=DECISION_PRICE_QUEUE,
        limit=1,
        now=now,
    )


def refresh_once(now=None):
    relay_once(session_factory=SessionLocal)
    run_worker_batch(session_factory=SessionLocal, queue_name='derived', limit=12, recover_stale=True, now=now)
    try:
        _refresh_decision_price_once(now=now)
    except Exception as error:
        logging.error('Decision price refresh failed: %s', type(error).__name__)


def refresh():
    while True:
        try:
            refresh_once()
        except Exception as error:
            logging.error('Timeline refresh failed: %s', type(error).__name__)
        time.sleep(4)


if __name__ == '__main__':
    prepare()
    threading.Thread(target=refresh, daemon=True).start()
    uvicorn.run(app, host='0.0.0.0', port=8000, access_log=False, proxy_headers=False)
