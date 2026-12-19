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
