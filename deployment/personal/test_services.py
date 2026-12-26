"""Run with PYTHONPATH=backend backend/venv/bin/python -m pytest deployment/personal/test_services.py"""
import os
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import personal_admin as admin
from database import Base, get_db
from services.auth_service import get_current_user


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(admin.router)
    user = SimpleNamespace(id=1, role='admin', status='ACTIVE', email_normalized='owner@example.invalid')
    monkeypatch.setenv('OWNER_EMAIL', user.email_normalized)
    monkeypatch.setattr(admin, 'VAULT', tmp_path / 'vault')
    admin.VAULT.write_bytes(Fernet.generate_key())
    def db():
        with session() as conn:
            yield conn
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = db
    with TestClient(app) as client:
        yield client, user, session
    engine.dispose()


def test_owner(api):
    client, user, _ = api
    user.role = 'user'
    assert client.get('/api/personal/services').status_code == 403
    user.role = 'admin'
    user.email_normalized = 'other@example.invalid'
    assert client.get('/api/personal/status').status_code == 403


@pytest.mark.parametrize('provider', sorted(admin.PROVIDERS))
def test_vault(api, provider):
    client, _, session = api
    url = '/api/personal/services/' + provider
    body = dict(key='fake-value-for-test', secret='12345678', endpoint='https://example.com/v1', model='one', source='finnhub')
    result = client.put(url, json=body)
    assert result.status_code == 200 and not result.json()['enabled']
    assert body['key'] not in result.text and body['secret'] not in result.text
    with session() as db:
        row = admin.record(db, provider)
        assert body['key'] not in row.secret_ciphertext
        assert admin.read(row)['key'] == body['key']
    assert client.post(url + '/run', json={'text':'AAPL'}).status_code == 409
    assert client.patch(url, json={'enabled':True}).json()['enabled']
    with patch.object(admin,'request_json') as send:
        if provider == 'ai':
            send.return_value = {'data':[{'id':'two'}]}
            assert client.post(url + '/test', json={}).json()['models'] == ['two']
            assert client.patch(url, json={'model':'two'}).json()['model'] == 'two'
            send.return_value = {'choices':[{'message':{'content':'ok'}}]}
            assert client.post(url + '/run', json={'text':'hello'}).json()['message'] == 'ok'
        elif provider == 'market':
            send.return_value = {'c':123}
            assert '123' in client.post(url + '/test', json={}).json()['message']
        else:
            assert client.post(url + '/test', json={}).status_code == 409
            send.assert_not_called()
    assert not client.patch(url, json={'enabled':False}).json()['enabled']
    assert not client.delete(url).json()['configured']


def test_private_addresses_denied():
    with pytest.raises(admin.HTTPException) as error:
        admin.request_json('https://127.0.0.1/models', {})
    assert error.value.status_code == 422


AI = '/api/personal/services/ai'
BASE = 'https://example.invalid/v1'


def configure(client, **options):
    result = client.put(AI, json=dict(key='fake-key', model='gpt-6.3-astra', endpoint=BASE, **options))
    assert result.status_code == 200
    assert client.patch(AI, json={'enabled': True}).json()['enabled']


@pytest.mark.parametrize('effort', ['default', 'low', 'medium', 'high', 'xhigh', 'max'])
@pytest.mark.parametrize('protocol', ['chat', 'responses', 'gemini'])
def test_generation(api, protocol, effort):
    client, _, _ = api
    model = 'gemini-2.5-flash' if protocol == 'gemini' else 'gpt-6.3-astra'
    result = client.put(AI, json=dict(key='fake-key', model=model, endpoint=BASE, protocol=protocol))
    assert result.status_code == 200
    assert client.patch(AI, json={'enabled': True}).json()['enabled']
    assert client.patch(AI, json={'effort': effort}).json()['protocol'] == protocol
    assert client.get('/api/personal/services').json()['ai']['effort'] == effort
    expected_headers = {'x-goog-api-key': 'fake-key'} if protocol == 'gemini' else {'Authorization': 'Bearer fake-key'}
    if protocol == 'gemini':
        path = '/models/gemini-2.5-flash:generateContent'
        expected = {'contents': [{'role': 'user', 'parts': [{'text': 'hello'}]}]}
        if effort != 'default':
            level = 'high' if effort in ('high', 'xhigh', 'max') else effort
            expected['generationConfig'] = {'thinkingConfig': {'thinkingLevel': level}}
        reply = {'candidates': [{'finishReason': 'STOP', 'content': {'role': 'model', 'parts': [
            {'thought': True, 'text': 'internal reasoning'},
            {'text': 'one'},
            {'text': 'two'},
        ]}}]}
    elif protocol == 'responses':
        path = '/responses'
        expected = {'model': model, 'input': 'hello', 'store': False}
        if effort != 'default':
            expected['reasoning'] = {'effort': effort}
        reply = {'status': 'completed', 'output': [
            {'type': 'reasoning', 'content': [{'type': 'output_text', 'text': 'skip'}]},
            {'type': 'message', 'role': 'assistant', 'content': [
                {'type': 'output_text', 'text': 'one'}, {'type': 'output_text', 'text': 'two'}]},
        ]}
    else:
        path = '/chat/completions'
        expected = {'model': model, 'messages': [{'role': 'user', 'content': 'hello'}]}
        if effort != 'default':
            expected['reasoning_effort'] = effort
        reply = {'choices': [{'message': {'content': 'one\ntwo'}}]}
    with patch.object(admin, 'request_json', return_value=reply) as send:
        assert client.post(AI + '/run', json={'text': 'hello'}).json() == {'message': 'one\ntwo'}
        send.assert_called_once_with(BASE + path, expected_headers, expected, read_timeout=100)


def test_gemini_models_and_error_guards(api):
    client, _, _ = api
    result = client.put(AI, json=dict(key='fake-key', model='models/gemini-2.5-pro', endpoint=BASE, protocol='gemini'))
    assert result.status_code == 200
    assert client.patch(AI, json={'enabled': True}).json()['enabled']
    models_reply = {'models': [
        {'name': 'models/embedding-001', 'supportedGenerationMethods': ['embedContent']},
        {'name': 'models/gemini-2.5-pro', 'supportedGenerationMethods': ['generateContent', 'countTokens']},
        {'name': 'models/gemini-2.5-flash', 'supportedGenerationMethods': ['generateContent']},
    ]}
    with patch.object(admin, 'request_json', return_value=models_reply) as send:
        tested = client.post(AI + '/test', json={})
        assert tested.status_code == 200
        assert tested.json() == {'models': ['gemini-2.5-pro', 'gemini-2.5-flash'], 'message': '连接成功，模型可用'}
        send.assert_called_once_with(BASE + '/models', {'x-goog-api-key': 'fake-key'})

    for bad_reply in [{'error': {'code': 429}}, {'candidates': []}, {'candidates': [{'finishReason': 'SAFETY', 'content': {'parts': []}}]}]:
        with patch.object(admin, 'request_json', return_value=bad_reply):
            assert client.post(AI + '/run', json={'text': 'hello'}).status_code == 502

    assert client.patch(AI, json={'model': '../evil'}).status_code == 200
    assert client.post(AI + '/run', json={'text': 'hello'}).status_code == 422


def test_vertex_ai_express_key_count_tokens_test(api):
    client, _, _ = api
    vertex_base = 'https://aiplatform.googleapis.com/v1/publishers/google'
    saved = client.put('/api/personal/ai/profiles/vertex', json={
        'label': 'Vertex Gemini',
        'key': 'AQ.Ab8RN6FakeVertexKey',
        'endpoint': vertex_base,
        'model': 'gemini-3.8-flash',
        'protocol': 'gemini',
        'effort': 'high',
    })
    assert saved.status_code == 200
    with patch.object(admin, 'request_json', return_value={'totalTokens': 2}) as send:
        tested = client.post('/api/personal/ai/profiles/vertex/test', json={})
        assert tested.status_code == 200
        assert 'gemini-3.8-flash' in tested.json()['models']
        assert 'gemini-4-carbon' in tested.json()['models']
        assert 'gemini-4-neon' in tested.json()['models']
        assert 'Vertex AI' in tested.json()['message']
        send.assert_called_once_with(
            f'{vertex_base}/models/gemini-3.8-flash:countTokens',
            {'x-goog-api-key': 'AQ.Ab8RN6FakeVertexKey'},
            {'contents': [{'role': 'user', 'parts': [{'text': 'ping'}]}]},
        )


def test_legacy_settings(api):
    client, _, session = api
    configure(client)
    with session() as db:
        row = admin.record(db, 'ai')
        data = admin.read(row)
        del data['protocol'], data['effort']
        row.secret_ciphertext = admin.vault().encrypt(admin.json.dumps(data).encode()).decode()
        db.commit()
    current = client.get('/api/personal/services').json()['ai']
    assert current['protocol'] == 'chat' and current['effort'] == 'default'
    for invalid in [{'protocol':'unknown'}, {'effort':'invalid'}, {'enabled':False, 'effort':'high'}]:
        assert client.patch(AI, json=invalid).status_code == 422
    assert client.get('/api/personal/services').json()['ai'] == current


def test_timeout_and_incomplete_no_retry(api):
    client, _, _ = api
    configure(client, protocol='responses', effort='max')
    with patch.object(admin, 'request_json', side_effect=TimeoutError) as send:
        assert client.post(AI + '/run', json={'text':'hello'}).status_code == 504
        send.assert_called_once()
    for response in [{'status':'incomplete'}, {'status':'failed'}, {'output':[]}]:
        with patch.object(admin, 'request_json', return_value=response):
            assert client.post(AI + '/run', json={'text':'hello'}).status_code == 502


def test_read_timeout_on_connected_socket():
    with patch.object(admin.socket, 'getaddrinfo', return_value=[(0, 0, 0, '', ('1.1.1.1', 443))]), \
         patch.object(admin.socket, 'create_connection') as connect, \
         patch.object(admin.ssl, 'create_default_context') as context, \
         patch.object(admin.http.client, 'HTTPSConnection') as conn:
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{}'
        admin.request_json(BASE + '/responses', {}, {'input': 'hello'}, read_timeout=100)
        connect.assert_called_once_with(('1.1.1.1', 443), timeout=8)
        context.return_value.wrap_socket.return_value.settimeout.assert_called_once_with(100)


def test_multi_profiles_compare_and_usage_tracking(api):
    client, _, session = api
    # Save GPT and Gemini simultaneously without overwriting each other
    r_gpt = client.put('/api/personal/ai/profiles/openai', json={
        'label': 'GPT 评审',
        'key': 'sk-gpt-secret',
        'endpoint': 'https://api.openai.com/v1',
        'model': 'gpt-5',
        'protocol': 'responses',
        'effort': 'high',
    })
    assert r_gpt.status_code == 200 and r_gpt.json()['id'] == 'openai' and not r_gpt.json()['enabled']
    r_gem = client.put('/api/personal/ai/profiles/gemini', json={
        'label': 'Gemini 评审',
        'key': 'gem-secret-key',
        'endpoint': 'https://generativelanguage.googleapis.com/v1beta',
        'model': 'gemini-2.5-pro',
        'protocol': 'gemini',
        'effort': 'medium',
    })
    assert r_gem.status_code == 200 and r_gem.json()['id'] == 'gemini' and not r_gem.json()['enabled']

    profiles = client.get('/api/personal/ai/profiles').json()
    assert [p['id'] for p in profiles] == ['gemini', 'openai']

    # Enable both profiles
    assert client.patch('/api/personal/ai/profiles/openai', json={'enabled': True}).json()['enabled']
    assert client.patch('/api/personal/ai/profiles/gemini', json={'enabled': True}).json()['enabled']

    services_payload = client.get('/api/personal/services').json()
    assert services_payload['ai']['profile_count'] == 2
    assert services_payload['ai']['enabled_count'] == 2
    assert len(services_payload['ai_profiles']) == 2

    # Run concurrent cross-evaluation across GPT + Gemini with real provider token payloads
    def fake_request(url, headers, payload=None, *, read_timeout=10):
        if '/responses' in url:
            return {
                'status': 'completed',
                'output': [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'GPT结论：遵守止损'}]}],
                'usage': {
                    'input_tokens': 100,
                    'output_tokens': 50,
                    'total_tokens': 150,
                    'input_tokens_details': {'cached_tokens': 20},
                    'output_tokens_details': {'reasoning_tokens': 15},
                },
            }
        if ':generateContent' in url:
            return {
                'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': 'Gemini结论：不追溢价'}]}}],
                'usageMetadata': {
                    'promptTokenCount': 120,
                    'candidatesTokenCount': 60,
                    'thoughtsTokenCount': 40,
                    'cachedContentTokenCount': 10,
                    'totalTokenCount': 220,
                },
            }
        raise AssertionError(f'Unexpected URL: {url}')

    with patch.object(admin, 'request_json', side_effect=fake_request):
        compared = client.post('/api/personal/ai/compare', json={
            'profile_ids': ['openai', 'gemini'],
            'text': '评估这笔加仓是否违背盘前纪律',
        })
    assert compared.status_code == 200
    results = compared.json()['results']
    assert len(results) == 2
    assert results[0]['profile_id'] == 'openai' and results[0]['ok'] is True
    assert results[0]['message'] == 'GPT结论：遵守止损'
    assert results[0]['usage']['total_tokens'] == 150
    assert results[0]['usage']['reasoning_tokens'] == 15
    assert results[1]['profile_id'] == 'gemini' and results[1]['ok'] is True
    assert results[1]['message'] == 'Gemini结论：不追溢价'
    assert results[1]['usage']['total_tokens'] == 220
    assert results[1]['usage']['reasoning_tokens'] == 40

    # Simulate one timeout in single run -> recorded as TIMEOUT failure without inflating tokens
    with patch.object(admin, 'request_json', side_effect=TimeoutError):
        failed = client.post('/api/personal/ai/profiles/gemini/run', json={'text': 'timeout test'})
    assert failed.status_code == 504

    usage = client.get('/api/personal/ai/usage?days=30').json()
    assert usage['summary']['total_calls'] == 3
    assert usage['summary']['success_calls'] == 2
    assert usage['summary']['failed_calls'] == 1
    assert usage['summary']['timeout_calls'] == 1
    assert usage['summary']['input_tokens'] == 220
    assert usage['summary']['output_tokens'] == 110
    assert usage['summary']['reasoning_tokens'] == 55
    assert usage['summary']['cached_input_tokens'] == 30
    assert usage['summary']['total_tokens'] == 370
    assert usage['summary']['reported_cost_usd'] is None
    assert usage['summary']['cost_unknown_calls'] == 2
    assert len(usage['by_profile']) == 2
    assert len(usage['recent']) == 3

    # Verify prompt text and API keys are never persisted in usage audit events
    with session() as db:
        events = db.query(admin.SecurityAuditEvent).filter_by(event_type=admin.AI_USAGE_EVENT).all()
        assert len(events) == 3
        serialized = admin.json.dumps([e.metadata_json for e in events], ensure_ascii=False)
        for sensitive in ('评估这笔加仓', 'sk-gpt-secret', 'gem-secret-key', 'GPT结论'):
            assert sensitive not in serialized

    # Delete one profile without affecting the other
    assert client.delete('/api/personal/ai/profiles/openai').status_code == 200
    remaining = client.get('/api/personal/ai/profiles').json()
    assert [p['id'] for p in remaining] == ['gemini']


def test_profile_id_validation_and_compare_guards(api):
    client, _, _ = api
    assert client.put('/api/personal/ai/profiles/Bad_ID!', json={
        'key': 'k', 'endpoint': BASE, 'model': 'm', 'protocol': 'chat',
    }).status_code == 422
    assert client.post('/api/personal/ai/compare', json={
        'profile_ids': ['openai', 'openai'], 'text': 'hi',
    }).status_code == 422
    assert client.post('/api/personal/ai/compare', json={
        'profile_ids': ['openai', 'gemini'], 'text': 'hi',
    }).status_code == 409


@pytest.fixture
def serve_env(tmp_path, monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path
    import release_profile

    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)

    fake_app = FastAPI()
    monkeypatch.setitem(sys.modules, 'main', SimpleNamespace(app=fake_app))
    monkeypatch.setenv('OWNER_EMAIL', 'owner@example.invalid')
    monkeypatch.setenv('ACCESS_ISSUER', 'https://access.example.invalid')
    monkeypatch.setenv('ACCESS_AUD', 'test-aud')
    monkeypatch.setenv('CORS_ORIGINS', 'https://tn.101465.xyz')
    monkeypatch.setenv('SECRET_KEY', 'test-secret-key-placeholder')
    monkeypatch.setattr(admin, 'VAULT', tmp_path / 'vault')
    admin.VAULT.write_bytes(Fernet.generate_key())

    serve_path = Path(__file__).resolve().with_name('serve.py')
    spec = importlib.util.spec_from_file_location('personal_serve_under_test', serve_path)
    serve_mod = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(serve_mod)

    monkeypatch.setattr(serve_mod, 'SessionLocal', session)
    monkeypatch.setattr(serve_mod.subprocess, 'run', lambda *args, **kwargs: SimpleNamespace(returncode=0))

    def set_allowlist(*capabilities):
        policy = release_profile.DeploymentCapabilityPolicy(
            allowed_capabilities=frozenset(capabilities),
        )
        monkeypatch.setattr(release_profile, 'STATIC_DEPLOYMENT_CAPABILITY_POLICY', policy)

    set_allowlist()
    try:
        yield serve_mod, session, set_allowlist
    finally:
        if 'services.decision_price.credentials' in sys.modules:
            sys.modules['services.decision_price.credentials'].reset_finnhub_key_provider()
        engine.dispose()


def test_prepare_enables_decision_price_flag_idempotently_when_allowlisted(serve_env):
    from models import FeatureFlag, SecurityAuditEvent, User
    from release_profile import RuntimeCapability
    from services.capability_service import (
        capability_rollout_flag_key,
        is_effective_capability_enabled,
    )

    serve_mod, session, set_allowlist = serve_env
    set_allowlist(RuntimeCapability.DECISION_PRICE_EVIDENCE)

    serve_mod.prepare()

    flag_key = capability_rollout_flag_key(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    with session() as db:
        owner = db.query(User).one()
        flag = db.query(FeatureFlag).filter_by(key=flag_key).one()
        assert flag.enabled is True
        assert flag.expires_at is None
        assert flag.rollout_percentage is None
        assert flag.actor_targets == []

        audits = (
            db.query(SecurityAuditEvent)
            .filter_by(event_type='PERSONAL_CAPABILITY_FLAG_ENABLED')
            .all()
        )
        assert len(audits) == 1
        assert audits[0].outcome == 'SUCCESS'
        assert audits[0].actor_user_id == owner.id
        assert audits[0].subject_public_id == flag_key

        # Must return True even when actor_key is None (background jobs).
        assert is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE) is True
        assert is_effective_capability_enabled(
            db, RuntimeCapability.DECISION_PRICE_EVIDENCE, actor_key=owner.public_id
        ) is True
        assert is_effective_capability_enabled(db, RuntimeCapability.MARKET) is False

    # Repeated startups must be a no-op with zero extra audit events.
    serve_mod.prepare()
    serve_mod.prepare()
    with session() as db:
        audits = (
            db.query(SecurityAuditEvent)
            .filter_by(event_type='PERSONAL_CAPABILITY_FLAG_ENABLED')
            .all()
        )
        assert len(audits) == 1
        assert is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE) is True


@pytest.mark.parametrize(
    'mutation',
    [
        {'enabled': False},
        {'rollout_percentage': 100},
        {'actor_targets': ['user-1']},
        {'actor_targets': None},
        {'expires_at': 'future'},
    ],
)
def test_prepare_normalizes_incomplete_or_scoped_decision_price_flag(serve_env, mutation):
    from datetime import datetime, timedelta, timezone
    from models import FeatureFlag, SecurityAuditEvent
    from release_profile import RuntimeCapability
    from services.capability_service import (
        capability_rollout_flag_key,
        is_effective_capability_enabled,
    )

    serve_mod, session, set_allowlist = serve_env
    set_allowlist(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    serve_mod.prepare()

    flag_key = capability_rollout_flag_key(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    with session() as db:
        flag = db.query(FeatureFlag).filter_by(key=flag_key).one()
        for field_name, value in mutation.items():
            if field_name == 'expires_at' and value == 'future':
                value = datetime.now(timezone.utc) + timedelta(days=7)
            setattr(flag, field_name, value)
        db.commit()

    serve_mod.prepare()

    with session() as db:
        flag = db.query(FeatureFlag).filter_by(key=flag_key).one()
        assert flag.enabled is True
        assert flag.expires_at is None
        assert flag.rollout_percentage is None
        assert flag.actor_targets == []
        assert is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE) is True

        audits = (
            db.query(SecurityAuditEvent)
            .filter_by(event_type='PERSONAL_CAPABILITY_FLAG_ENABLED')
            .all()
        )
        assert len(audits) == 2


def test_prepare_skips_flag_when_allowlist_excludes_decision_price_and_respects_ceiling(serve_env):
    from models import FeatureFlag, SecurityAuditEvent
    from release_profile import RuntimeCapability
    from services.capability_service import (
        capability_rollout_flag_key,
        is_effective_capability_enabled,
    )

    serve_mod, session, set_allowlist = serve_env
    set_allowlist()

    serve_mod.prepare()
    flag_key = capability_rollout_flag_key(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    with session() as db:
        assert db.query(FeatureFlag).filter_by(key=flag_key).one_or_none() is None
        assert (
            db.query(SecurityAuditEvent)
            .filter_by(event_type='PERSONAL_CAPABILITY_FLAG_ENABLED')
            .count()
            == 0
        )
        assert is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE) is False

    # Enable once under allowlist, then remove token from allowlist and restart.
    set_allowlist(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    serve_mod.prepare()
    set_allowlist()
    serve_mod.prepare()

    with session() as db:
        # Flag row remains as-is (startup does not turn it off), no extra audit event,
        # and capability is immediately closed by the allowlist ceiling.
        flag = db.query(FeatureFlag).filter_by(key=flag_key).one()
        assert flag.enabled is True
        assert (
            db.query(SecurityAuditEvent)
            .filter_by(event_type='PERSONAL_CAPABILITY_FLAG_ENABLED')
            .count()
            == 1
        )
        assert is_effective_capability_enabled(db, RuntimeCapability.DECISION_PRICE_EVIDENCE) is False


def test_personal_capabilities_endpoint_reflects_allowlist_and_flag(serve_env, monkeypatch):
    from models import User
    from release_profile import RuntimeCapability

    serve_mod, session, set_allowlist = serve_env
    set_allowlist(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    serve_mod.prepare()

    with session() as db:
        owner = db.query(User).one()
        owner_proxy = SimpleNamespace(
            id=owner.id,
            public_id=owner.public_id,
            email_normalized=owner.email_normalized,
            role=owner.role,
            status=owner.status,
            is_active=owner.is_active,
        )

    async def allow_access(_token):
        return True

    def override_db():
        with session() as db:
            yield db

    monkeypatch.setattr(serve_mod, 'authorized', allow_access)
    serve_mod.app.dependency_overrides[get_current_user] = lambda: owner_proxy
    serve_mod.app.dependency_overrides[get_db] = override_db

    with TestClient(serve_mod.app) as client:
        enabled_res = client.get('/api/personal/capabilities')
        assert enabled_res.status_code == 200
        enabled_payload = enabled_res.json()
        assert enabled_payload['DECISION_PRICE_EVIDENCE'] is True
        assert enabled_payload['MARKET'] is False
        assert enabled_payload['AI_INSIGHTS'] is False

        set_allowlist()
        disabled_res = client.get('/api/personal/capabilities')
        assert disabled_res.status_code == 200
        assert disabled_res.json()['DECISION_PRICE_EVIDENCE'] is False


def test_refresh_once_is_noop_when_decision_price_disabled(serve_env, monkeypatch):
    from datetime import datetime, timezone
    import sys
    from models import IdempotencyKey, JobDefinition, JobRun

    serve_mod, session, set_allowlist = serve_env
    set_allowlist()
    serve_mod.prepare()

    for mod_name in list(sys.modules):
        if mod_name == 'services.decision_price' or mod_name.startswith('services.decision_price.'):
            monkeypatch.delitem(sys.modules, mod_name, raising=False)

    after_cutoff = datetime(2026, 12, 19, 23, 45, tzinfo=timezone.utc)  # 18:45 America/New_York
    serve_mod.refresh_once(now=after_cutoff)

    assert 'services.decision_price.jobs' not in sys.modules
    with session() as db:
        assert db.query(JobDefinition).count() == 0
        assert db.query(JobRun).count() == 0
        assert db.query(IdempotencyKey).count() == 0


def test_refresh_once_enqueues_and_consumes_decision_price_queue_when_enabled(serve_env):
    from datetime import datetime, timezone
    from models import JobRun, JobRunStatus
    from release_profile import RuntimeCapability
    from services.decision_price.credentials import get_finnhub_key_provider

    serve_mod, session, set_allowlist = serve_env
    set_allowlist(RuntimeCapability.DECISION_PRICE_EVIDENCE)
    serve_mod.prepare()

    after_cutoff = datetime(2026, 12, 19, 23, 45, tzinfo=timezone.utc)  # 18:45 America/New_York
    serve_mod.refresh_once(now=after_cutoff)

    assert get_finnhub_key_provider() is serve_mod._personal_finnhub_key_provider
    with session() as db:
        runs = db.query(JobRun).filter_by(queue_name='decision_price').all()
        assert len(runs) == 1
        assert runs[0].status == JobRunStatus.SUCCEEDED

    # Second tick on the same NY trading date must not enqueue another job.
    serve_mod.refresh_once(now=datetime(2026, 12, 19, 23, 50, tzinfo=timezone.utc))
    with session() as db:
        runs = db.query(JobRun).filter_by(queue_name='decision_price').all()
        assert len(runs) == 1


def test_personal_finnhub_key_provider_and_exception_degradation(serve_env, caplog, monkeypatch):
    from models import IntegrationCredential
    from services.decision_price.credentials import (
        resolve_finnhub_api_key,
        set_finnhub_key_provider,
    )

    serve_mod, session, _ = serve_env
    secret_key_value = 'super-secret-finnhub-token-xyz987'

    # 1. Missing credential -> None
    with session() as db:
        assert serve_mod._personal_finnhub_key_provider(db) is None

    # 2. Inactive finnhub credential -> None
    with session() as db:
        ciphertext = admin.vault().encrypt(
            admin.json.dumps({
                'provider': 'market',
                'source': 'finnhub',
                'key': secret_key_value,
                'secret': '',
                'endpoint': '',
                'model': '',
            }).encode()
        ).decode()
        row = IntegrationCredential(
            provider_key='personal_market',
            credential_key='bundle',
            secret_ciphertext=ciphertext,
            is_active=False,
        )
        db.add(row)
        db.commit()
        assert serve_mod._personal_finnhub_key_provider(db) is None

        # 3. Active finnhub credential -> decrypted key
        row.is_active = True
        db.commit()
        assert serve_mod._personal_finnhub_key_provider(db) == secret_key_value

        # 4. Active twelve credential -> None (Finnhub only)
        row.secret_ciphertext = admin.vault().encrypt(
            admin.json.dumps({
                'provider': 'market',
                'source': 'twelve',
                'key': secret_key_value,
                'secret': '',
                'endpoint': '',
                'model': '',
            }).encode()
        ).decode()
        db.commit()
        assert serve_mod._personal_finnhub_key_provider(db) is None

        # 5. Decryption failure (e.g. personal_admin.read raises HTTPException(503)) -> None, no leak
        def failing_read(_row):
            raise admin.HTTPException(503, f'decrypt error near {secret_key_value}')

        monkeypatch.setattr(admin, 'read', failing_read)
        caplog.clear()
        with caplog.at_level('WARNING'):
            assert serve_mod._personal_finnhub_key_provider(db) is None
            set_finnhub_key_provider(serve_mod._personal_finnhub_key_provider)
            resolution = resolve_finnhub_api_key(db)
            assert resolution.api_key is None
        assert secret_key_value not in caplog.text


def test_personal_compose_and_mac_allowlist_boundaries():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    personal_compose = (repo_root / 'deployment' / 'personal' / 'compose.yaml').read_text(encoding='utf-8')
    mac_launcher = (repo_root / 'scripts' / 'personal_journal.py').read_text(encoding='utf-8')

    assert 'DEPLOYMENT_CAPABILITY_ALLOWLIST: "DECISION_PRICE_EVIDENCE"' in personal_compose
    assert 'MARKET' not in personal_compose
    assert 'DEPLOYMENT_CAPABILITY_ALLOWLIST=""' in mac_launcher


# --- Personal Access JWT / JWKS / CORS hardening tests ---

def _b64url_uint(value: int) -> str:
    import base64
    length = (value.bit_length() + 7) // 8 or 1
    return base64.urlsafe_b64encode(value.to_bytes(length, 'big')).rstrip(b'=').decode('ascii')


_TEST_RSA_KEYPAIRS: dict[str, tuple[str, dict]] = {}


def _get_test_rsa_keypair(kid: str) -> tuple[str, dict]:
    cached = _TEST_RSA_KEYPAIRS.get(kid)
    if cached is not None:
        return cached
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_numbers = private_key.public_key().public_numbers()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode('ascii')
    jwk = {
        'kty': 'RSA',
        'kid': kid,
        'use': 'sig',
        'alg': 'RS256',
        'n': _b64url_uint(pub_numbers.n),
        'e': _b64url_uint(pub_numbers.e),
    }
    pair = (private_pem, jwk)
    _TEST_RSA_KEYPAIRS[kid] = pair
    return pair


def _sign_access_jwt(
    kid: str,
    *,
    nbf_offset: int | None = 0,
    exp_offset: int = 300,
    issuer: str = 'https://access.example.invalid',
    audience: str = 'test-aud',
    email: str = 'owner@example.invalid',
    token_type: str = 'app',
) -> str:
    import time
    from jose import jwt

    private_pem, _ = _get_test_rsa_keypair(kid)
    now = int(time.time())
    claims: dict[str, object] = {
        'iss': issuer,
        'aud': audience,
        'email': email,
        'type': token_type,
        'iat': now,
        'exp': now + exp_offset,
    }
    if nbf_offset is not None:
        claims['nbf'] = now + nbf_offset
    return jwt.encode(claims, private_pem, algorithm='RS256', headers={'kid': kid})


def _install_mock_jwks(serve_mod, monkeypatch, handler):
    """Patch serve_mod.httpx.AsyncClient to delegate GET requests to an async/sync handler."""
    import inspect
    import httpx

    calls = []

    class FakeResponse:
        def __init__(self, payload, status_code=200):
            self._payload = payload
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                request = httpx.Request('GET', 'https://access.example.invalid/cdn-cgi/access/certs')
                response = httpx.Response(self.status_code, request=request)
                raise httpx.HTTPStatusError('upstream error', request=request, response=response)

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            self.timeout = kwargs.get('timeout')

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url):
            calls.append(url)
            outcome = handler(len(calls), url)
            if inspect.isawaitable(outcome):
                outcome = await outcome
            if isinstance(outcome, BaseException):
                raise outcome
            if isinstance(outcome, tuple):
                return FakeResponse(outcome[0], status_code=outcome[1])
            return FakeResponse(outcome)

    monkeypatch.setattr(serve_mod.httpx, 'AsyncClient', FakeAsyncClient)
    return calls


def _reset_jwks_state(serve_mod):
    serve_mod.keys = {}
    serve_mod.expires = 0.0
    serve_mod.last_jwks_refresh = None


def _attach_probe_routes(serve_mod):
    @serve_mod.app.get('/api/_test/access-probe')
    def _access_probe():
        return {'ok': True}

    @serve_mod.app.post('/api/_test/cors-probe')
    def _cors_probe():
        return {'ok': True}


def test_access_jwt_nbf_leeway_accepts_minor_clock_lag(serve_env, monkeypatch):
    serve_mod, _, _ = serve_env
    _attach_probe_routes(serve_mod)
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    _, jwk = _get_test_rsa_keypair('kid-leeway')
    calls = _install_mock_jwks(serve_mod, monkeypatch, lambda _n, _u: {'keys': [jwk]})
    token = _sign_access_jwt('kid-leeway', nbf_offset=15, exp_offset=300)

    with TestClient(serve_mod.app) as client:
        res = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': token})
    assert res.status_code == 200
    assert res.json() == {'ok': True}
    assert len(calls) == 1


def test_access_jwt_rejects_expired_future_nbf_and_invalid_claims(serve_env, monkeypatch, caplog):
    serve_mod, _, _ = serve_env
    _attach_probe_routes(serve_mod)
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    _, jwk = _get_test_rsa_keypair('kid-reject')
    _install_mock_jwks(serve_mod, monkeypatch, lambda _n, _u: {'keys': [jwk]})

    cases = [
        _sign_access_jwt('kid-reject', nbf_offset=120, exp_offset=600),
        _sign_access_jwt('kid-reject', nbf_offset=-300, exp_offset=-120),
        _sign_access_jwt('kid-reject', token_type='service'),
        _sign_access_jwt('kid-reject', email='intruder@example.invalid'),
        _sign_access_jwt('kid-reject', audience='wrong-aud'),
        _sign_access_jwt('kid-reject', issuer='https://wrong-issuer.example.invalid'),
        'not-a-jwt-token',
    ]

    caplog.clear()
    with caplog.at_level('WARNING'):
        with TestClient(serve_mod.app) as client:
            for bad_token in cases:
                res = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': bad_token})
                assert res.status_code == 403
                assert res.json() == {'detail': 'Access required'}
            missing = client.get('/api/_test/access-probe')
            assert missing.status_code == 403
            assert missing.json() == {'detail': 'Access required'}

    assert 'Access rejected:' in caplog.text
    for bad_token in cases:
        assert bad_token not in caplog.text
    assert 'owner@example.invalid' not in caplog.text
    assert 'intruder@example.invalid' not in caplog.text


def test_access_jwks_kid_rotation_refreshes_once_after_cooldown(serve_env, monkeypatch):
    serve_mod, _, _ = serve_env
    _attach_probe_routes(serve_mod)
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    clock = [1000.0]
    monkeypatch.setattr(serve_mod.time, 'monotonic', lambda: clock[0])

    _, jwk_old = _get_test_rsa_keypair('kid-rot-old')
    _, jwk_new = _get_test_rsa_keypair('kid-rot-new')
    upstream_keys = [[jwk_old]]

    calls = _install_mock_jwks(serve_mod, monkeypatch, lambda _n, _u: {'keys': list(upstream_keys[0])})

    old_token = _sign_access_jwt('kid-rot-old')
    new_token = _sign_access_jwt('kid-rot-new')

    with TestClient(serve_mod.app) as client:
        first = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': old_token})
        assert first.status_code == 200
        assert len(calls) == 1

        # Advance past 30s cooldown while remaining well inside 600s cache TTL.
        clock[0] = 1035.0
        upstream_keys[0] = [jwk_old, jwk_new]

        rotated = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': new_token})
        assert rotated.status_code == 200
        assert len(calls) == 2

        # Subsequent request with rotated kid is served from cache without refetching.
        cached = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': new_token})
        assert cached.status_code == 200
        assert len(calls) == 2


def test_access_jwks_unknown_kid_throttled_by_cooldown(serve_env, monkeypatch):
    serve_mod, _, _ = serve_env
    _attach_probe_routes(serve_mod)
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    clock = [2000.0]
    monkeypatch.setattr(serve_mod.time, 'monotonic', lambda: clock[0])

    _, jwk_old = _get_test_rsa_keypair('kid-valid-base')
    calls = _install_mock_jwks(serve_mod, monkeypatch, lambda _n, _u: {'keys': [jwk_old]})

    valid_token = _sign_access_jwt('kid-valid-base')
    forged_tokens = [_sign_access_jwt(f'kid-forged-{i}') for i in range(5)]

    with TestClient(serve_mod.app) as client:
        assert client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': valid_token}).status_code == 200
        assert len(calls) == 1

        # Inside cooldown window: unknown kid must not hit upstream JWKS.
        clock[0] = 2010.0
        res_in_cooldown = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': forged_tokens[0]})
        assert res_in_cooldown.status_code == 403
        assert len(calls) == 1

        # After cooldown window: a burst of forged kids may trigger at most 1 refresh.
        clock[0] = 2035.0
        for forged in forged_tokens[1:]:
            res = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': forged})
            assert res.status_code == 403
            assert res.json() == {'detail': 'Access required'}
        assert len(calls) == 2


def test_access_jwks_retry_and_503_unavailable_without_sensitive_leak(serve_env, monkeypatch, caplog):
    import httpx

    serve_mod, _, _ = serve_env
    _attach_probe_routes(serve_mod)
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    _, jwk = _get_test_rsa_keypair('kid-retry')
    token = _sign_access_jwt('kid-retry')

    # 1. First fetch fails with network timeout, retry succeeds -> 200.
    calls_retry = _install_mock_jwks(
        serve_mod,
        monkeypatch,
        lambda n, _u: httpx.ConnectTimeout('transient timeout') if n == 1 else {'keys': [jwk]},
    )
    with TestClient(serve_mod.app) as client:
        recovered = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': token})
    assert recovered.status_code == 200
    assert len(calls_retry) == 2

    # 2. Both attempts fail -> 503 with redacted warning logs (no token, email, or error message detail).
    _reset_jwks_state(serve_mod)
    sensitive_detail = 'upstream-leak-sentinel-xyz987'
    calls_down = _install_mock_jwks(
        serve_mod,
        monkeypatch,
        lambda _n, _u: httpx.ConnectError(f'connect failed {sensitive_detail} owner@example.invalid'),
    )
    caplog.clear()
    with caplog.at_level('WARNING'):
        with TestClient(serve_mod.app) as client:
            unavailable = client.get('/api/_test/access-probe', headers={'cf-access-jwt-assertion': token})
    assert unavailable.status_code == 503
    assert unavailable.json() == {'detail': 'Access verification temporarily unavailable'}
    assert len(calls_down) == 2
    assert 'Access JWKS unavailable' in caplog.text
    assert 'ConnectError' in caplog.text
    assert token not in caplog.text
    assert token.split('.')[2] not in caplog.text
    assert 'owner@example.invalid' not in caplog.text
    assert sensitive_detail not in caplog.text


def test_access_jwks_concurrent_expiry_uses_singleflight_lock_across_loops(serve_env, monkeypatch):
    import asyncio

    serve_mod, _, _ = serve_env
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    _, jwk = _get_test_rsa_keypair('kid-concurrent')
    token = _sign_access_jwt('kid-concurrent')

    async def slow_jwks(_n, _u):
        await asyncio.sleep(0.03)
        return {'keys': [jwk]}

    calls = _install_mock_jwks(serve_mod, monkeypatch, slow_jwks)

    async def run_burst(count: int):
        return await asyncio.gather(*(serve_mod.authorized(token) for _ in range(count)))

    first_results = asyncio.run(run_burst(8))
    assert first_results == [True] * 8
    assert len(calls) == 1

    # Force expiry and run another concurrent burst in a brand-new event loop.
    serve_mod.expires = 0.0
    second_results = asyncio.run(run_burst(4))
    assert second_results == [True] * 4
    assert len(calls) == 2


def test_private_only_cors_origins_multi_value_and_single_value(serve_env, monkeypatch):
    serve_mod, _, _ = serve_env
    _attach_probe_routes(serve_mod)
    _reset_jwks_state(serve_mod)
    monkeypatch.setattr(serve_mod, 'JWKS_RETRY_DELAY_SECONDS', 0)

    _, jwk = _get_test_rsa_keypair('kid-cors')
    _install_mock_jwks(serve_mod, monkeypatch, lambda _n, _u: {'keys': [jwk]})
    token = _sign_access_jwt('kid-cors')

    monkeypatch.setenv(
        'CORS_ORIGINS',
        ' https://tn.101465.xyz/ , https://journal-alt.example.invalid/ , ',
    )
    with TestClient(serve_mod.app) as client:
        for allowed in (
            'https://tn.101465.xyz',
            'https://tn.101465.xyz/',
            'https://journal-alt.example.invalid',
            ' https://journal-alt.example.invalid/ ',
        ):
            res = client.post(
                '/api/_test/cors-probe',
                headers={'cf-access-jwt-assertion': token, 'origin': allowed},
            )
            assert res.status_code == 200, f'expected allowed origin {allowed!r}'

        for denied in (
            'https://tn.101465.xyz.evil.invalid',
            'http://tn.101465.xyz',
            'https://evil.example.invalid',
            '',
        ):
            res = client.post(
                '/api/_test/cors-probe',
                headers={'cf-access-jwt-assertion': token, 'origin': denied},
            )
            assert res.status_code == 403, f'expected denied origin {denied!r}'
            assert res.json() == {'detail': 'Invalid origin'}

        missing_origin = client.post(
            '/api/_test/cors-probe',
            headers={'cf-access-jwt-assertion': token},
        )
        assert missing_origin.status_code == 403
        assert missing_origin.json() == {'detail': 'Invalid origin'}

        # Legacy single-value format remains compatible.
        monkeypatch.setenv('CORS_ORIGINS', 'https://tn.101465.xyz')
        ok_single = client.post(
            '/api/_test/cors-probe',
            headers={'cf-access-jwt-assertion': token, 'origin': 'https://tn.101465.xyz'},
        )
        assert ok_single.status_code == 200
        denied_single = client.post(
            '/api/_test/cors-probe',
            headers={'cf-access-jwt-assertion': token, 'origin': 'https://journal-alt.example.invalid'},
        )
        assert denied_single.status_code == 403
        assert denied_single.json() == {'detail': 'Invalid origin'}
