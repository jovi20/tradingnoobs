"""Single-owner integrations. Mounted only by the private deployment."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import socket
import ssl
import time
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import IntegrationCredential, JobRun, SecurityAuditEvent, User
from routers.admin import get_current_admin
from services.auth_service import normalize_email
from services.security_audit_service import add_security_audit_event

router = APIRouter(prefix='/api/personal', include_in_schema=False)
VAULT = Path('/run/tn-personal/vault')
PROVIDERS = {'ai', 'market', 'ibkr', 'binance', 'kraken'}
AI_USAGE_EVENT = 'PERSONAL_AI_CALL'
AI_PROFILE_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,39}$')
MAX_AI_PROFILES = 20
DISPLAY_TZ = ZoneInfo('Asia/Shanghai')


def owner(user: User = Depends(get_current_admin)):
    if user.email_normalized != normalize_email(os.environ['OWNER_EMAIL']) or user.status != 'ACTIVE':
        raise HTTPException(403, '仅限日志所有者')
    return user


def audit(db, user, action, provider):
    add_security_audit_event(db, event_type='PERSONAL_' + action, outcome='SUCCESS',
                             actor_user_id=user.id, subject_type='integration', subject_public_id=provider)
    db.commit()


def vault():
    try:
        return Fernet(VAULT.read_bytes().strip())
    except (OSError, ValueError):
        raise HTTPException(503, '加密服务不可用') from None


def validate_profile_id(profile_id: str) -> str:
    cleaned = profile_id.strip().lower()
    if not AI_PROFILE_ID_RE.fullmatch(cleaned):
        raise HTTPException(422, '配置标识仅支持小写字母、数字、连字符和下划线（最多 40 字符）')
    return cleaned


def record(db, provider, lock=False, credential_key='bundle'):
    if provider not in PROVIDERS:
        raise HTTPException(404, '未知服务')
    query = db.query(IntegrationCredential).filter_by(
        provider_key='personal_' + provider,
        credential_key=credential_key,
    )
    return (query.with_for_update() if lock else query).one_or_none()


def ai_rows(db):
    rows = db.query(IntegrationCredential).filter_by(provider_key='personal_ai').all()
    return sorted(rows, key=lambda r: (0 if r.credential_key == 'bundle' else 1, r.credential_key))


def read(row):
    try:
        data = json.loads(vault().decrypt(row.secret_ciphertext.encode()))
        if 'personal_' + data['provider'] != row.provider_key:
            raise InvalidToken
        return data
    except (InvalidToken, ValueError, KeyError):
        raise HTTPException(503, '无法解密配置，请检查恢复密钥') from None


Protocol = Literal['chat', 'responses', 'gemini']
Effort = Literal['default', 'low', 'medium', 'high', 'xhigh', 'max']
GEMINI_EFFORT_LEVELS = {'low': 'low', 'medium': 'medium', 'high': 'high', 'xhigh': 'high', 'max': 'high'}
VERTEX_GEMINI_MODELS = (
    'gemini-4-carbon',
    'gemini-4-neon',
    'gemini-4-hydrogen',
    'gemini-3.1-pro-preview',
    'gemini-3.8-flash',
    'gemini-3.5-flash',
    'gemini-3.5-flash-lite',
    'gemini-3-flash-preview',
)
AI_READ_TIMEOUT = 100


def default_profile_label(profile_id: str, protocol: str) -> str:
    if profile_id == 'bundle':
        return '默认 AI'
    if protocol == 'gemini':
        return f'Gemini ({profile_id})' if profile_id != 'gemini' else 'Gemini'
    return profile_id


def public_ai_profile(row):
    data = read(row)
    protocol = data.get('protocol', 'chat')
    profile_id = row.credential_key
    label = (data.get('label') or '').strip() or default_profile_label(profile_id, protocol)
    return dict(
        id=profile_id,
        label=label,
        configured=True,
        enabled=row.is_active,
        endpoint=data['endpoint'],
        model=data['model'],
        source=data.get('source', ''),
        protocol=protocol,
        effort=data.get('effort', 'default'),
    )


def public(row):
    if not row:
        return {'configured': False, 'enabled': False}
    data = read(row)
    if data['provider'] == 'ai':
        return public_ai_profile(row)
    return dict(configured=True, enabled=row.is_active, endpoint=data['endpoint'],
                model=data['model'], source=data['source'])


class Config(BaseModel):
    model_config = ConfigDict(extra='forbid')
    key: SecretStr
    secret: SecretStr = SecretStr('')
    endpoint: str = Field(default='', max_length=300)
    model: str = Field(default='', max_length=128)
    source: str = ''
    label: str = Field(default='', max_length=40)
    protocol: Protocol = 'chat'
    effort: Effort = 'default'


def ai_url(value):
    if not re.fullmatch(r'https://[a-zA-Z0-9.-]+(?::443)?(?:/[a-zA-Z0-9._~-]+)*/?', value):
        raise HTTPException(422, '请填写 HTTPS 接口根地址，不含密钥和查询参数')
    parsed = urlsplit(value)
    if not parsed.hostname or '.' not in parsed.hostname or '..' in value:
        raise HTTPException(422, '接口地址无效')
    return value.rstrip('/')


@router.get('/services')
def services(user=Depends(owner), db: Session = Depends(get_db)):
    result = {p: public(record(db, p)) for p in sorted(PROVIDERS) if p != 'ai'}
    profiles = [public_ai_profile(row) for row in ai_rows(db)]
    primary = next((item for item in profiles if item['id'] == 'bundle'), profiles[0] if profiles else None)
    if primary:
        summary = dict(primary)
        summary['enabled'] = any(item['enabled'] for item in profiles)
        summary['profile_count'] = len(profiles)
        summary['enabled_count'] = sum(1 for item in profiles if item['enabled'])
        result['ai'] = summary
    else:
        result['ai'] = {'configured': False, 'enabled': False, 'profile_count': 0, 'enabled_count': 0}
    result['ai_profiles'] = profiles
    return result


def _save_provider(provider: str, body: Config, user, db: Session, credential_key: str = 'bundle'):
    row = record(db, provider, True, credential_key=credential_key)
    key, secret = body.key.get_secret_value().strip(), body.secret.get_secret_value().strip()
    if not re.fullmatch(r'[!-~]{1,4096}', key):
        raise HTTPException(422, '请填写有效密钥')
    if provider in ('ibkr', 'binance', 'kraken') and not re.fullmatch(r'[!-~]{1,4096}', secret):
        raise HTTPException(422, '请填写完整的凭据')
    if provider == 'ibkr' and not secret.isdigit():
        raise HTTPException(422, 'Flex Query ID 应为数字')
    if provider == 'market' and body.source not in ('finnhub', 'twelve'):
        raise HTTPException(422, '请选择行情源')
    if provider == 'ai' and not body.model.strip():
        raise HTTPException(422, '请填写模型名称')
    if provider == 'ai' and row is None and len(ai_rows(db)) >= MAX_AI_PROFILES:
        raise HTTPException(422, f'最多保存 {MAX_AI_PROFILES} 个 AI 配置')
    data = dict(provider=provider, key=key, secret=secret,
                endpoint=ai_url(body.endpoint.strip()) if provider == 'ai' else '',
                model=body.model.strip() if provider == 'ai' else '',
                source=body.source if provider == 'market' else '')
    if provider == 'ai':
        label = body.label.strip() or default_profile_label(credential_key, body.protocol)
        data.update(protocol=body.protocol, effort=body.effort, label=label, profile_id=credential_key)
    if row is None:
        row = IntegrationCredential(provider_key='personal_' + provider, credential_key=credential_key)
        db.add(row)
    row.secret_ciphertext = vault().encrypt(json.dumps(data).encode()).decode()
    row.is_active = False
    audit_target = f'ai:{credential_key}' if provider == 'ai' and credential_key != 'bundle' else provider
    audit(db, user, 'CONFIG_SAVED', audit_target)
    return public(row)


@router.put('/services/{provider}')
def save(provider: str, body: Config, user=Depends(owner), db: Session = Depends(get_db)):
    return _save_provider(provider, body, user, db, credential_key='bundle')


@router.delete('/services/{provider}')
def remove(provider: str, user=Depends(owner), db: Session = Depends(get_db)):
    row = record(db, provider, True)
    if row:
        db.delete(row)
        audit(db, user, 'CONFIG_REMOVED', provider)
    return public(None)


class Switch(BaseModel):
    protocol: Protocol | None = None
    effort: Effort | None = None
    enabled: bool | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)
    label: str | None = Field(default=None, min_length=1, max_length=40)


def _switch_provider(provider: str, body: Switch, user, db: Session, credential_key: str = 'bundle'):
    row = record(db, provider, True, credential_key=credential_key)
    if not row:
        raise HTTPException(409, '请先配置')
    data = read(row)
    changes = body.model_dump(exclude_none=True, exclude={'enabled'})
    audit_target = f'ai:{credential_key}' if provider == 'ai' and credential_key != 'bundle' else provider
    if changes:
        if (
            provider != 'ai'
            or body.enabled is not None
            or (body.model is not None and not body.model.strip())
            or (body.label is not None and not body.label.strip())
        ):
            raise HTTPException(422, '无效的模型设置')
        if body.model is not None:
            changes['model'] = body.model.strip()
        if body.label is not None:
            changes['label'] = body.label.strip()
        data.update(changes)
        row.secret_ciphertext = vault().encrypt(json.dumps(data).encode()).decode()
        audit(db, user, 'MODEL_CHANGED', audit_target)
    elif body.enabled is not None:
        row.is_active = body.enabled
        audit(db, user, 'SERVICE_ENABLED' if body.enabled else 'SERVICE_DISABLED', audit_target)
    else:
        raise HTTPException(422, '无效设置')
    return public(row)


@router.patch('/services/{provider}')
def switch(provider: str, body: Switch, user=Depends(owner), db: Session = Depends(get_db)):
    return _switch_provider(provider, body, user, db, credential_key='bundle')


@router.get('/ai/profiles')
def list_ai_profiles(user=Depends(owner), db: Session = Depends(get_db)):
    return [public_ai_profile(row) for row in ai_rows(db)]


@router.put('/ai/profiles/{profile_id}')
def save_ai_profile(profile_id: str, body: Config, user=Depends(owner), db: Session = Depends(get_db)):
    pid = validate_profile_id(profile_id)
    return _save_provider('ai', body, user, db, credential_key=pid)


@router.patch('/ai/profiles/{profile_id}')
def switch_ai_profile(profile_id: str, body: Switch, user=Depends(owner), db: Session = Depends(get_db)):
    pid = validate_profile_id(profile_id)
    return _switch_provider('ai', body, user, db, credential_key=pid)


@router.delete('/ai/profiles/{profile_id}')
def delete_ai_profile(profile_id: str, user=Depends(owner), db: Session = Depends(get_db)):
    pid = validate_profile_id(profile_id)
    row = record(db, 'ai', True, credential_key=pid)
    if row:
        db.delete(row)
        audit(db, user, 'CONFIG_REMOVED', f'ai:{pid}')
    return {'id': pid, 'configured': False, 'enabled': False}


def request_json(url, headers, payload=None, *, read_timeout=10):
    # Pin the validated address while keeping TLS hostname verification. Never follow redirects.
    target = urlsplit(url)
    host = target.hostname
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(a[4][0]) for a in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast or ip.version == 6 and
                      (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in ipaddress.ip_network('64:ff9b::/96'))
                      for ip in ips):
        raise HTTPException(422, '只允许公网 HTTPS 服务')
    ip = min(ips, key=lambda item: item.version)
    context = ssl.create_default_context()
    conn = http.client.HTTPSConnection(host, timeout=8, context=context)
    try:
        with socket.create_connection((str(ip), 443), timeout=8) as raw:
            conn.sock = context.wrap_socket(raw, server_hostname=host)
            conn.sock.settimeout(read_timeout)
            path = target.path + ('?' + target.query if target.query else '')
            body = json.dumps(payload).encode() if payload else None
            conn.request('POST' if body else 'GET', path, body, {'Content-Type': 'application/json', **headers})
            result = conn.getresponse()
            if result.status != 200:
                raise HTTPException(502, f'服务返回 HTTP {result.status}，请检查权限、地址和额度')
            response = json.loads(result.read(1048576))
            if any(value.split(' ')[-1] in json.dumps(response) for value in headers.values()):
                raise ValueError
            return response
    finally:
        conn.close()


def gemini_model_id(value: str) -> str:
    model_id = value.strip().removeprefix('models/')
    if not re.fullmatch(r'[A-Za-z0-9._-]+', model_id) or '..' in model_id:
        raise HTTPException(422, '模型名称无效')
    return model_id


def ai_headers(data):
    if data.get('protocol', 'chat') == 'gemini':
        return {'x-goog-api-key': data['key']}
    return {'Authorization': 'Bearer ' + data['key']}


def parse_ai_models(data, result):
    if data.get('protocol', 'chat') == 'gemini':
        raw_items = result.get('models') if isinstance(result.get('models'), list) else result.get('data')
        if not isinstance(raw_items, list):
            raise ValueError
        models = []
        seen = set()
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            methods = item.get('supportedGenerationMethods')
            if isinstance(methods, list) and 'generateContent' not in methods:
                continue
            raw_name = item.get('name') if isinstance(item.get('name'), str) else item.get('id')
            if not isinstance(raw_name, str):
                continue
            name = raw_name.strip().removeprefix('models/')
            if name and name not in seen:
                seen.add(name)
                models.append(name)
        return models
    return [m['id'] for m in result['data'] if isinstance(m.get('id'), str)]


def _non_neg_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _non_neg_float(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value) and value >= 0:
        return round(float(value), 8)
    return None


def extract_ai_usage(protocol: str, result: dict) -> dict:
    """Extract provider-reported token usage and optional exact cost without fabricating estimates."""
    empty = dict(
        usage_reported=False,
        input_tokens=None,
        output_tokens=None,
        reasoning_tokens=None,
        cached_input_tokens=None,
        total_tokens=None,
        provider_cost_usd=None,
        billing_basis='unknown',
    )
    if not isinstance(result, dict):
        return empty
    if protocol == 'gemini':
        meta = result.get('usageMetadata')
        if not isinstance(meta, dict):
            return empty
        inp = _non_neg_int(meta.get('promptTokenCount'))
        out = _non_neg_int(meta.get('candidatesTokenCount'))
        reasoning = _non_neg_int(meta.get('thoughtsTokenCount'))
        cached = _non_neg_int(meta.get('cachedContentTokenCount'))
        total = _non_neg_int(meta.get('totalTokenCount'))
        cost = _non_neg_float(meta.get('cost'))
    else:
        usage = result.get('usage')
        if not isinstance(usage, dict):
            return empty
        if protocol == 'responses':
            inp = _non_neg_int(usage.get('input_tokens'))
            out = _non_neg_int(usage.get('output_tokens'))
            in_details = usage.get('input_tokens_details') if isinstance(usage.get('input_tokens_details'), dict) else {}
            out_details = usage.get('output_tokens_details') if isinstance(usage.get('output_tokens_details'), dict) else {}
        else:
            inp = _non_neg_int(usage.get('prompt_tokens'))
            out = _non_neg_int(usage.get('completion_tokens'))
            in_details = usage.get('prompt_tokens_details') if isinstance(usage.get('prompt_tokens_details'), dict) else {}
            out_details = usage.get('completion_tokens_details') if isinstance(usage.get('completion_tokens_details'), dict) else {}
        cached = _non_neg_int(in_details.get('cached_tokens'))
        reasoning = _non_neg_int(out_details.get('reasoning_tokens'))
        total = _non_neg_int(usage.get('total_tokens'))
        cost = _non_neg_float(usage.get('cost'))

    if total is None and inp is not None and out is not None:
        total = inp + out + (reasoning or 0)
    reported = any(v is not None for v in (inp, out, reasoning, cached, total))
    if not reported and cost is None:
        return empty
    basis = 'provider_reported_cost' if cost is not None else 'provider_tokens_only'
    return dict(
        usage_reported=reported,
        input_tokens=inp,
        output_tokens=out,
        reasoning_tokens=reasoning,
        cached_input_tokens=cached,
        total_tokens=total,
        provider_cost_usd=cost,
        billing_basis=basis,
    )


def ask_ai_with_usage(data, headers, text):
    protocol = data.get('protocol', 'chat')
    effort = data.get('effort', 'default')
    if protocol == 'gemini':
        model_id = gemini_model_id(data['model'])
        payload = {'contents': [{'role': 'user', 'parts': [{'text': text}]}]}
        if effort != 'default':
            payload['generationConfig'] = {'thinkingConfig': {'thinkingLevel': GEMINI_EFFORT_LEVELS[effort]}}
        path = f'/models/{model_id}:generateContent'
    elif protocol == 'responses':
        payload = {'model': data['model'], 'input': text, 'store': False}
        if effort != 'default':
            payload['reasoning'] = {'effort': effort}
        path = '/responses'
    else:
        payload = {'model': data['model'], 'messages': [{'role': 'user', 'content': text}]}
        if effort != 'default':
            payload['reasoning_effort'] = effort
        path = '/chat/completions'

    try:
        result = request_json(data['endpoint'] + path, headers, payload, read_timeout=AI_READ_TIMEOUT)
    except TimeoutError:
        raise HTTPException(504, '等待模型响应超时。可降低推理强度后再试，本次未自动重发。') from None

    usage = extract_ai_usage(protocol, result)

    if protocol == 'gemini':
        if result.get('error'):
            raise HTTPException(502, '模型未完成回答，请检查服务限制或降低推理强度')
        candidates = result.get('candidates')
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise HTTPException(502, '模型未完成回答，请检查服务限制或降低推理强度')
        candidate = candidates[0]
        parts = [part['text'] for part in candidate.get('content', {}).get('parts', [])
                 if isinstance(part, dict) and not part.get('thought') and isinstance(part.get('text'), str)]
        answer = '\n'.join(parts)
        if not answer.strip() and candidate.get('finishReason') not in (None, 'STOP', 'MAX_TOKENS'):
            raise HTTPException(502, '模型未完成回答，请检查服务限制或降低推理强度')
    elif protocol == 'responses':
        if result.get('error') or result.get('status', 'completed') != 'completed':
            raise HTTPException(502, '模型未完成回答，请检查服务限制或降低推理强度')
        parts = [part['text'] for item in result['output']
                 if item.get('type') == 'message' and item.get('role', 'assistant') == 'assistant'
                 for part in item['content'] if part.get('type') == 'output_text']
        answer = '\n'.join(parts)
    else:
        answer = result['choices'][0]['message']['content']
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(502, '模型没有返回可显示的文本，请检查接口协议和模型设置')
    return answer, usage


def ask_ai(data, headers, text):
    answer, _ = ask_ai_with_usage(data, headers, text)
    return answer


def record_ai_usage(
    db: Session,
    user: User,
    *,
    profile_id: str,
    data: dict,
    mode: str,
    outcome: str,
    duration_ms: int,
    usage: dict | None = None,
    http_status: int = 200,
    error_kind: str | None = None,
):
    protocol = data.get('protocol', 'chat')
    label = (data.get('label') or '').strip() or default_profile_label(profile_id, protocol)
    u = usage or extract_ai_usage(protocol, {})
    add_security_audit_event(
        db,
        event_type=AI_USAGE_EVENT,
        outcome=outcome,
        actor_user_id=user.id,
        subject_type='ai_profile',
        subject_public_id=profile_id,
        metadata={
            'profile_id': profile_id,
            'label': label,
            'protocol': protocol,
            'model': data.get('model', ''),
            'effort': data.get('effort', 'default'),
            'mode': mode,
            'duration_ms': max(int(duration_ms), 0),
            'http_status': http_status,
            'error_kind': error_kind,
            'usage_reported': bool(u.get('usage_reported', False)),
            'input_units': u.get('input_tokens'),
            'output_units': u.get('output_tokens'),
            'reasoning_units': u.get('reasoning_tokens'),
            'cached_input_units': u.get('cached_input_tokens'),
            'total_units': u.get('total_tokens'),
            'provider_cost_usd': u.get('provider_cost_usd'),
            'billing_basis': u.get('billing_basis', 'unknown'),
        },
    )
    db.commit()


class Run(BaseModel):
    text: str = Field(default='', max_length=8000)


class CompareRun(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile_ids: list[str] = Field(min_length=2, max_length=5)
    text: str = Field(min_length=1, max_length=8000)


def _execute_ai_profile(profile_id: str, action: str, text: str, user: User, db: Session, *, include_usage: bool = False):
    row = record(db, 'ai', credential_key=profile_id)
    if not row or action not in ('test', 'run'):
        raise HTTPException(409, '此服务未配置或不支持调用')
    if not row.is_active and action != 'test':
        raise HTTPException(409, '请先启用服务')
    data = read(row)
    db.rollback()
    headers = ai_headers(data)
    if action == 'test':
        try:
            if data.get('protocol') == 'gemini' and '/publishers/' in data['endpoint']:
                model_id = gemini_model_id(data['model'])
                counted = request_json(
                    f"{data['endpoint']}/models/{model_id}:countTokens",
                    headers,
                    {'contents': [{'role': 'user', 'parts': [{'text': 'ping'}]}]},
                )
                if _non_neg_int(counted.get('totalTokens')) is None:
                    raise ValueError
                models = list(dict.fromkeys([model_id, *VERTEX_GEMINI_MODELS]))
                return {'models': models, 'message': '连接成功，模型可用（Vertex AI 校验通过）'}
            try:
                result = request_json(data['endpoint'] + '/models', headers)
                models = parse_ai_models(data, result)
            except HTTPException:
                if data.get('protocol') != 'gemini':
                    raise
                model_id = gemini_model_id(data['model'])
                counted = request_json(
                    f"{data['endpoint']}/models/{model_id}:countTokens",
                    headers,
                    {'contents': [{'role': 'user', 'parts': [{'text': 'ping'}]}]},
                )
                if _non_neg_int(counted.get('totalTokens')) is None:
                    raise ValueError
                models = list(dict.fromkeys([model_id, *VERTEX_GEMINI_MODELS]))
                return {'models': models, 'message': '连接成功，模型可用（countTokens 校验通过）'}
            if not models:
                raise ValueError
            current_model = data['model'].removeprefix('models/') if data.get('protocol') == 'gemini' else data['model']
            return {'models': models[:500], 'message': '连接成功，模型可用' if current_model in models else '连接成功，请从列表选择可用模型'}
        except HTTPException:
            raise
        except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, IndexError, KeyError):
            raise HTTPException(502, '未获得有效响应，请检查服务地址、密钥和数据权限') from None

    if not text.strip():
        raise HTTPException(422, '请输入问题')
    started = time.monotonic()
    try:
        answer, usage = ask_ai_with_usage(data, headers, text)
    except HTTPException as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        outcome = 'TIMEOUT' if exc.status_code == 504 else 'FAILED'
        if exc.status_code != 422:
            record_ai_usage(
                db, user, profile_id=profile_id, data=data, mode='single',
                outcome=outcome, duration_ms=elapsed_ms, http_status=exc.status_code,
                error_kind='timeout' if exc.status_code == 504 else 'http_error',
            )
        raise
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, IndexError, KeyError):
        elapsed_ms = int((time.monotonic() - started) * 1000)
        record_ai_usage(
            db, user, profile_id=profile_id, data=data, mode='single',
            outcome='FAILED', duration_ms=elapsed_ms, http_status=502, error_kind='invalid_response',
        )
        raise HTTPException(502, '未获得有效响应，请检查服务地址、密钥和数据权限') from None

    elapsed_ms = int((time.monotonic() - started) * 1000)
    record_ai_usage(
        db, user, profile_id=profile_id, data=data, mode='single',
        outcome='SUCCESS', duration_ms=elapsed_ms, usage=usage, http_status=200,
    )
    response = {'message': answer[:12000]}
    if include_usage:
        response['usage'] = usage
        response['duration_ms'] = elapsed_ms
    return response


@router.post('/ai/profiles/{profile_id}/{action}')
def run_ai_profile(profile_id: str, action: str, body: Run, user=Depends(owner), db: Session = Depends(get_db)):
    pid = validate_profile_id(profile_id)
    return _execute_ai_profile(pid, action, body.text, user, db, include_usage=True)


@router.post('/ai/compare')
def compare_ai_profiles(body: CompareRun, user=Depends(owner), db: Session = Depends(get_db)):
    if not body.text.strip():
        raise HTTPException(422, '请输入问题')
    profile_ids = []
    seen = set()
    for raw_id in body.profile_ids:
        pid = validate_profile_id(raw_id)
        if pid in seen:
            raise HTTPException(422, '交叉评估不能重复选择同一个配置')
        seen.add(pid)
        profile_ids.append(pid)

    targets = []
    for pid in profile_ids:
        row = record(db, 'ai', credential_key=pid)
        if not row:
            raise HTTPException(409, f'AI 配置 {pid} 不存在')
        if not row.is_active:
            raise HTTPException(409, f'请先启用 AI 配置 {pid}')
        targets.append((pid, read(row)))
    db.rollback()

    def invoke_one(item):
        pid, data = item
        protocol = data.get('protocol', 'chat')
        label = (data.get('label') or '').strip() or default_profile_label(pid, protocol)
        headers = ai_headers(data)
        started = time.monotonic()
        try:
            answer, usage = ask_ai_with_usage(data, headers, body.text)
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return {
                'profile_id': pid,
                'label': label,
                'model': data['model'],
                'protocol': protocol,
                'effort': data.get('effort', 'default'),
                'ok': True,
                'outcome': 'SUCCESS',
                'http_status': 200,
                'error_kind': None,
                'message': answer[:12000],
                'error': None,
                'duration_ms': elapsed_ms,
                'usage': usage,
                '_data': data,
            }
        except HTTPException as exc:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return {
                'profile_id': pid,
                'label': label,
                'model': data['model'],
                'protocol': protocol,
                'effort': data.get('effort', 'default'),
                'ok': False,
                'outcome': 'TIMEOUT' if exc.status_code == 504 else 'FAILED',
                'http_status': exc.status_code,
                'error_kind': 'timeout' if exc.status_code == 504 else 'http_error',
                'message': None,
                'error': str(exc.detail),
                'duration_ms': elapsed_ms,
                'usage': extract_ai_usage(protocol, {}),
                '_data': data,
            }
        except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, IndexError, KeyError):
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return {
                'profile_id': pid,
                'label': label,
                'model': data['model'],
                'protocol': protocol,
                'effort': data.get('effort', 'default'),
                'ok': False,
                'outcome': 'FAILED',
                'http_status': 502,
                'error_kind': 'invalid_response',
                'message': None,
                'error': '未获得有效响应，请检查服务地址、密钥和数据权限',
                'duration_ms': elapsed_ms,
                'usage': extract_ai_usage(protocol, {}),
                '_data': data,
            }

    with ThreadPoolExecutor(max_workers=min(len(targets), 4)) as pool:
        raw_results = list(pool.map(invoke_one, targets))

    public_results = []
    for item in raw_results:
        data = item.pop('_data')
        record_ai_usage(
            db, user,
            profile_id=item['profile_id'],
            data=data,
            mode='compare',
            outcome=item['outcome'],
            duration_ms=item['duration_ms'],
            usage=item['usage'],
            http_status=item['http_status'],
            error_kind=item['error_kind'],
        )
        public_results.append({
            k: item[k] for k in ('profile_id', 'label', 'model', 'protocol', 'effort', 'ok', 'message', 'error', 'duration_ms', 'usage')
        })
    return {'results': public_results}


@router.get('/ai/usage')
def ai_usage_summary(
    days: int = Query(default=30, ge=1, le=365),
    user=Depends(owner),
    db: Session = Depends(get_db),
):
    now_utc = datetime.now(timezone.utc)
    since_utc = now_utc - timedelta(days=days)
    rows = (
        db.query(SecurityAuditEvent)
        .filter(
            SecurityAuditEvent.event_type == AI_USAGE_EVENT,
            SecurityAuditEvent.actor_user_id == user.id,
            SecurityAuditEvent.created_at >= since_utc,
        )
        .order_by(SecurityAuditEvent.created_at.desc(), SecurityAuditEvent.id.desc())
        .limit(2000)
        .all()
    )

    summary = {
        'total_calls': 0,
        'success_calls': 0,
        'failed_calls': 0,
        'timeout_calls': 0,
        'usage_reported_calls': 0,
        'missing_usage_calls': 0,
        'input_tokens': 0,
        'output_tokens': 0,
        'reasoning_tokens': 0,
        'cached_input_tokens': 0,
        'total_tokens': 0,
        'reported_cost_usd': None,
        'cost_known_calls': 0,
        'cost_unknown_calls': 0,
    }
    cost_acc = 0.0
    by_profile: dict[tuple[str, str, str], dict] = {}
    daily: dict[str, dict] = {}
    recent = []

    for row in rows:
        meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        profile_id = str(meta.get('profile_id') or row.subject_public_id or 'bundle')
        protocol = str(meta.get('protocol') or 'chat')
        model = str(meta.get('model') or '')
        label = str(meta.get('label') or default_profile_label(profile_id, protocol))
        outcome = str(row.outcome or 'FAILED')
        duration_ms = _non_neg_int(meta.get('duration_ms')) or 0
        inp = _non_neg_int(meta.get('input_units'))
        out = _non_neg_int(meta.get('output_units'))
        reasoning = _non_neg_int(meta.get('reasoning_units'))
        cached = _non_neg_int(meta.get('cached_input_units'))
        total = _non_neg_int(meta.get('total_units'))
        usage_reported = bool(meta.get('usage_reported'))
        cost = _non_neg_float(meta.get('provider_cost_usd'))

        summary['total_calls'] += 1
        if outcome == 'SUCCESS':
            summary['success_calls'] += 1
            if usage_reported:
                summary['usage_reported_calls'] += 1
            else:
                summary['missing_usage_calls'] += 1
        elif outcome == 'TIMEOUT':
            summary['timeout_calls'] += 1
            summary['failed_calls'] += 1
        else:
            summary['failed_calls'] += 1

        summary['input_tokens'] += inp or 0
        summary['output_tokens'] += out or 0
        summary['reasoning_tokens'] += reasoning or 0
        summary['cached_input_tokens'] += cached or 0
        summary['total_tokens'] += total or 0

        if cost is not None:
            cost_acc += cost
            summary['cost_known_calls'] += 1
        elif outcome == 'SUCCESS':
            summary['cost_unknown_calls'] += 1

        pkey = (profile_id, protocol, model)
        bucket = by_profile.setdefault(pkey, {
            'profile_id': profile_id,
            'label': label,
            'protocol': protocol,
            'model': model,
            'calls': 0,
            'success_calls': 0,
            'failed_calls': 0,
            'input_tokens': 0,
            'output_tokens': 0,
            'reasoning_tokens': 0,
            'total_tokens': 0,
            '_duration_sum': 0,
            '_cost_sum': 0.0,
            'cost_known_calls': 0,
        })
        bucket['calls'] += 1
        if outcome == 'SUCCESS':
            bucket['success_calls'] += 1
        else:
            bucket['failed_calls'] += 1
        bucket['input_tokens'] += inp or 0
        bucket['output_tokens'] += out or 0
        bucket['reasoning_tokens'] += reasoning or 0
        bucket['total_tokens'] += total or 0
        bucket['_duration_sum'] += duration_ms
        if cost is not None:
            bucket['_cost_sum'] += cost
            bucket['cost_known_calls'] += 1

        created = row.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        local_day = created.astimezone(DISPLAY_TZ).date().isoformat()
        day_bucket = daily.setdefault(local_day, {
            'date': local_day,
            'calls': 0,
            'failed_calls': 0,
            'total_tokens': 0,
        })
        day_bucket['calls'] += 1
        if outcome != 'SUCCESS':
            day_bucket['failed_calls'] += 1
        day_bucket['total_tokens'] += total or 0

        if len(recent) < 30:
            recent.append({
                'created_at': created.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'),
                'profile_id': profile_id,
                'label': label,
                'protocol': protocol,
                'model': model,
                'effort': str(meta.get('effort') or 'default'),
                'mode': str(meta.get('mode') or 'single'),
                'outcome': outcome,
                'duration_ms': duration_ms,
                'usage_reported': usage_reported,
                'input_tokens': inp,
                'output_tokens': out,
                'reasoning_tokens': reasoning,
                'total_tokens': total,
                'provider_cost_usd': cost,
                'error_kind': meta.get('error_kind'),
            })

    if summary['cost_known_calls'] > 0:
        summary['reported_cost_usd'] = round(cost_acc, 6)

    profile_list = []
    for item in by_profile.values():
        avg_ms = int(round(item['_duration_sum'] / item['calls'])) if item['calls'] else 0
        profile_list.append({
            'profile_id': item['profile_id'],
            'label': item['label'],
            'protocol': item['protocol'],
            'model': item['model'],
            'calls': item['calls'],
            'success_calls': item['success_calls'],
            'failed_calls': item['failed_calls'],
            'input_tokens': item['input_tokens'],
            'output_tokens': item['output_tokens'],
            'reasoning_tokens': item['reasoning_tokens'],
            'total_tokens': item['total_tokens'],
            'avg_duration_ms': avg_ms,
            'reported_cost_usd': round(item['_cost_sum'], 6) if item['cost_known_calls'] > 0 else None,
        })
    profile_list.sort(key=lambda item: (-item['calls'], -item['total_tokens'], item['profile_id']))
    daily_list = sorted(daily.values(), key=lambda item: item['date'], reverse=True)

    return {
        'window_days': days,
        'timezone': 'Asia/Shanghai',
        'generated_at': now_utc.isoformat().replace('+00:00', 'Z'),
        'summary': summary,
        'by_profile': profile_list,
        'daily': daily_list,
        'recent': recent,
    }


@router.post('/services/{provider}/{action}')
def run(provider: str, action: str, body: Run, user=Depends(owner), db: Session = Depends(get_db)):
    if provider == 'ai':
        return _execute_ai_profile('bundle', action, body.text, user, db, include_usage=False)
    row = record(db, provider)
    if not row or provider != 'market' or action not in ('test', 'run'):
        raise HTTPException(409, '此服务未配置或不支持调用')
    if not row.is_active and action != 'test':
        raise HTTPException(409, '请先启用服务')
    data = read(row)
    db.rollback()
    try:
        symbol = 'AAPL' if action == 'test' else body.text.strip().upper()
        if not re.fullmatch(r'[A-Z0-9.-]{1,20}', symbol):
            raise HTTPException(422, '请输入证券代码')
        if data['source'] == 'finnhub':
            price = request_json('https://finnhub.io/api/v1/quote?symbol=' + symbol,
                                 {'X-Finnhub-Token': data['key']})['c']
        else:
            price = request_json('https://api.twelvedata.com/price?symbol=' + symbol,
                                 {'Authorization': 'apikey ' + data['key']})['price']
        if not 0 < float(price) < float('inf'):
            raise ValueError
        return {'message': f'{symbol} · {price}'}
    except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, IndexError, KeyError):
        raise HTTPException(502, '未获得有效响应，请检查服务地址、密钥和数据权限') from None


def backups(trigger=False):
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(45 if trigger else 3)
            client.connect('/run/tn-personal/control')
            client.sendall(b'!' if trigger else b'?')
            with client.makefile('rb') as stream:
                result = json.loads(stream.readline(8192))
            if result.get('cooldown'):
                raise HTTPException(429, '刚刚已备份，请间隔一分钟再试')
            return result
    except (OSError, ValueError):
        raise HTTPException(503, '备份服务暂时不可用') from None


@router.get('/status')
def status(user=Depends(owner), db: Session = Depends(get_db)):
    counts = db.query(JobRun.status, func.count(JobRun.id)).group_by(JobRun.status).all()
    return {'jobs': dict(counts), 'backup': backups(), 'database': db.get_bind().dialect.name}


@router.post('/backup')
def backup(user=Depends(owner), db: Session = Depends(get_db)):
    result = backups(True)
    audit(db, user, 'BACKUP', 'database')
    return result
