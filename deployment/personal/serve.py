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
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from jose import jwt, JOSEError

os.environ['SECRET_KEY'] = secrets.token_urlsafe(48)
from main import app
from personal_admin import router as personal_router
from database import SessionLocal
from models import User, UserSettings
from services.auth_service import create_user, create_authenticated_session, normalize_email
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
        db.commit()


def refresh():
    while True:
        try:
            relay_once()
            run_worker_batch(queue_name='derived', limit=12, recover_stale=True)
        except Exception as error:
            logging.error('Timeline refresh failed: %s', type(error).__name__)
        time.sleep(4)


if __name__ == '__main__':
    prepare()
    threading.Thread(target=refresh, daemon=True).start()
    uvicorn.run(app, host='0.0.0.0', port=8000, access_log=False, proxy_headers=False)
