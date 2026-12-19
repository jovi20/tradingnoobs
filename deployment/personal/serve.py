"""Personal deployment only. Both Cloudflare Access and the app session must pass."""
import logging
import os
import secrets
import subprocess
import sys
import threading
import time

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
keys = {}
expires = 0


async def authorized(token):
    global keys, expires
    if not token or not OWNER or not AUD:
        return False
    try:
        if time.monotonic() >= expires:
            async with httpx.AsyncClient(timeout=6) as client:
                result = await client.get(ISSUER + '/cdn-cgi/access/certs')
                result.raise_for_status()
                keys = {k['kid']: k for k in result.json()['keys'] if k['kty'] == 'RSA'}
                expires = time.monotonic() + 600
        key = keys[jwt.get_unverified_header(token)['kid']]
        claims = jwt.decode(token, key, algorithms=['RS256'], issuer=ISSUER, audience=AUD,
                            options={'require_exp': True, 'require_aud': True, 'require_iss': True})
        return claims.get('type') == 'app' and normalize_email(claims.get('email', '')) == OWNER
    except (JOSEError, ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        return False


@app.middleware('http')
async def private_only(request: Request, call_next):
    if not await authorized(request.headers.get('cf-access-jwt-assertion')):
        return JSONResponse({'detail': 'Access required'}, status_code=403)
    if request.method not in ('GET', 'HEAD') and request.headers.get('origin') != os.environ['CORS_ORIGINS']:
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
