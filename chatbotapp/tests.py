"""Chatbot tests using the local mock, without an external LLM or Redis."""
import asyncio
import json
import os
import subprocess
import sys
from uuid import UUID, uuid4

import httpx
import pytest
from django.test import Client
from django.urls import reverse
from django.templatetags.static import static

from chatbotapp import views
from sample.mock_server import app

pytestmark = pytest.mark.django_db


def expect(label, actual, expected):
    """Print the expected and actual values before asserting equality."""
    print(f"\n  {label}\n    Expected: {expected!r}\n    Result:   {actual!r}")
    assert actual == expected, label


def mock_post(payload):
    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url='http://mock',
        ) as mock:
            return await mock.post('/chat', json=payload)

    return asyncio.run(request())


@pytest.fixture
def backend(monkeypatch, settings):
    """Route Django's HTTP calls to the stateless FastAPI mock in process."""
    calls = []
    settings.CHAT_BACKEND_URL = 'http://127.0.0.1:8001/chat'
    settings.CHAT_BACKEND_TIMEOUT = 25.0
    settings.CHAT_BACKEND_API_TOKEN = 'test-only-token'
    settings.CF_ACCESS_CLIENT_ID = ''
    settings.CF_ACCESS_CLIENT_SECRET = ''

    def post(url, *, json, headers, timeout):
        assert url == settings.CHAT_BACKEND_URL
        assert timeout == settings.CHAT_BACKEND_TIMEOUT
        assert headers == {'Authorization': 'Bearer test-only-token'}
        calls.append(json)
        return mock_post(json)

    monkeypatch.setattr(views.httpx, 'post', post)
    return calls


def send(client, message, conversation_id=''):
    return client.post(reverse('bot_response'), {
        'input_text': message,
        'conversation_id': conversation_id,
    })


def test_home(client):
    expect('Homepage HTTP status', client.get(reverse('home')).status_code, 200)


def test_first_message_and_follow_up(client, backend):
    first = send(client, 'Hello')
    expect('First message HTTP status', first.status_code, 200)
    conversation_id = first['X-Conversation-ID']
    expect('Generated ID UUID version', UUID(conversation_id).version, 4)
    expect('First reply', first.content.decode(), 'BOT: Mock response: Hello')
    expect('Saved conversation ID', client.session['chat_conversation_ids'], [conversation_id])

    second = send(client, 'Follow-up', conversation_id)
    expect('Follow-up HTTP status', second.status_code, 200)
    expect('Reused conversation ID', second['X-Conversation-ID'], conversation_id)
    expect('Follow-up reply', second.content.decode(), 'BOT: Mock response: Follow-up')
    expect('Backend request payloads', backend, [
        {'session_id': conversation_id, 'message': 'Hello', 'new_chat': True},
        {'session_id': conversation_id, 'message': 'Follow-up', 'new_chat': False},
    ])


def test_expired_context_and_restart(client, backend):
    old_id = send(client, 'Hello')['X-Conversation-ID']
    expired = send(client, 'expire', old_id)
    expect('Expired session HTTP status', expired.status_code, 410)
    expect('Expired response includes conversation ID', 'X-Conversation-ID' in expired, False)

    restarted = send(client, 'New chat')
    expect('Restart HTTP status', restarted.status_code, 200)
    expect('Restart uses a different ID', restarted['X-Conversation-ID'] != old_id, True)


def test_unknown_conversation_does_not_call_backend(client, backend):
    expect('Unknown session HTTP status', send(client, 'Hello', str(uuid4())).status_code, 410)
    expect('Backend requests', backend, [])


def test_conversation_is_not_shared_between_browser_sessions(client, backend):
    conversation_id = send(client, 'Hello')['X-Conversation-ID']
    expect('Other browser HTTP status', send(Client(), 'Hello', conversation_id).status_code, 410)
    expect('Backend request count', len(backend), 1)


@pytest.mark.parametrize('message', ['', '   '], ids=['empty', 'whitespace'])
def test_empty_message(client, backend, message):
    expect('Blank message HTTP status', send(client, message).status_code, 400)
    expect('Backend requests', backend, [])


def test_response_is_plain_text(client, backend):
    response = send(client, '<script>alert(1)</script>')
    expect('HTTP status', response.status_code, 200)
    expect('Content type', response['Content-Type'].split(';')[0], 'text/plain')
    expect('Literal reply text', response.content.decode(), 'BOT: Mock response: <script>alert(1)</script>')


def test_get_not_allowed(client, backend):
    expect('GET request HTTP status', client.get(reverse('bot_response')).status_code, 405)
    expect('Backend requests', backend, [])


def test_csrf_required(backend):
    expect('Missing CSRF token HTTP status', send(Client(enforce_csrf_checks=True), 'Hello').status_code, 403)
    expect('Backend requests', backend, [])


@pytest.mark.parametrize('status, payload', [
    (500, {'detail': 'Backend error'}),
    (200, {}),
    (200, {'answer': 123}),
], ids=['upstream-500', 'missing-answer', 'non-string-answer'])
def test_backend_error_or_invalid_payload(client, monkeypatch, status, payload):
    def post(url, **kwargs):
        return httpx.Response(status, json=payload, request=httpx.Request('POST', url))

    monkeypatch.setattr(views.httpx, 'post', post)
    response = send(client, 'Hello')
    expect('Backend failure HTTP status', response.status_code, 502)
    expect('Failure response includes conversation ID', 'X-Conversation-ID' in response, False)
    expect('Saved conversation IDs on failure', client.session.get('chat_conversation_ids', []), [])


def test_backend_timeout(client, monkeypatch):
    def post(url, **kwargs):
        raise httpx.ReadTimeout('test timeout', request=httpx.Request('POST', url))

    monkeypatch.setattr(views.httpx, 'post', post)
    expect('Timeout HTTP status', send(client, 'Hello').status_code, 502)


def test_mock_requires_session_id():
    expect('Missing mock session ID HTTP status', mock_post({'message': 'Hello', 'new_chat': True}).status_code, 422)


@pytest.mark.parametrize('token, cf_id, cf_secret, expected_headers', [
    ('', '', '', {}),
    ('test-token', '', '', {'Authorization': 'Bearer test-token'}),
    ('', 'test-id', 'test-secret', {
        'CF-Access-Client-Id': 'test-id', 'CF-Access-Client-Secret': 'test-secret',
    }),
    ('test-token', 'test-id', 'test-secret', {
        'Authorization': 'Bearer test-token',
        'CF-Access-Client-Id': 'test-id', 'CF-Access-Client-Secret': 'test-secret',
    }),
], ids=['no-auth', 'bearer', 'cloudflare-access', 'both'])
def test_backend_request_configuration(monkeypatch, settings, token, cf_id, cf_secret, expected_headers):
    settings.CHAT_BACKEND_URL = 'https://example.invalid/chat'
    settings.CHAT_BACKEND_TIMEOUT = 17.5
    settings.CHAT_BACKEND_API_TOKEN = token
    settings.CF_ACCESS_CLIENT_ID = cf_id
    settings.CF_ACCESS_CLIENT_SECRET = cf_secret

    def post(url, *, json, headers, timeout):
        expect('Configured backend URL', url, 'https://example.invalid/chat')
        expect('Configured timeout', timeout, 17.5)
        expect('Authentication headers (test values)', headers, expected_headers)
        expect('Chat payload', json, {'session_id': 'test-session', 'message': 'Hello', 'new_chat': True})
        return httpx.Response(200, json={'answer': 'Hello'}, request=httpx.Request('POST', url))

    monkeypatch.setattr(views.httpx, 'post', post)
    expect('Backend reply', views.reply('test-session', 'Hello', new_chat=True), 'Hello')


def test_environment_settings():
    # Import settings in a new process with synthetic values, without connecting to a database.
    env = dict(os.environ, DJANGO_SECRET_KEY='test-only-secret', DJANGO_DEBUG='True',
               DJANGO_ALLOWED_HOSTS='test.example, localhost', CHAT_BACKEND_TIMEOUT='18.5',
               CHAT_BACKEND_URL='https://example.invalid/chat', CHAT_BACKEND_API_TOKEN='test-token',
               CF_ACCESS_CLIENT_ID='test-id', CF_ACCESS_CLIENT_SECRET='test-secret',
               DATABASE_URL='postgresql://test:test@localhost/testdb?sslmode=require')
    code = """
import json
from chatbot import settings as s
print(json.dumps({
    'debug': s.DEBUG,
    'hosts': s.ALLOWED_HOSTS,
    'timeout': s.CHAT_BACKEND_TIMEOUT,
    'url': s.CHAT_BACKEND_URL,
    'token_configured': bool(s.CHAT_BACKEND_API_TOKEN),
    'cloudflare_configured': bool(s.CF_ACCESS_CLIENT_ID and s.CF_ACCESS_CLIENT_SECRET),
    'db_engine': s.DATABASES['default']['ENGINE'],
    'db_name': s.DATABASES['default']['NAME'],
    'session_engine': s.SESSION_ENGINE,
}))
"""
    result = json.loads(subprocess.check_output([sys.executable, '-c', code], env=env, text=True))
    expect('Environment configuration', result, {
        'debug': True, 'hosts': ['test.example', 'localhost'], 'timeout': 18.5,
        'url': 'https://example.invalid/chat', 'token_configured': True,
        'cloudflare_configured': True, 'db_engine': 'django.db.backends.postgresql',
        'db_name': 'testdb',
        'session_engine': 'django.contrib.sessions.backends.db',
    })


@pytest.mark.parametrize('overrides', [
    {'DJANGO_DEBUG': 'oops'},
    {'CHAT_BACKEND_TIMEOUT': '0'},
    {'CF_ACCESS_CLIENT_ID': 'test-id', 'CF_ACCESS_CLIENT_SECRET': ''},
    {'CHAT_BACKEND_URL': 'http://example.invalid/chat', 'CHAT_BACKEND_API_TOKEN': 'test-token'},
], ids=['invalid-debug', 'invalid-timeout', 'partial-cloudflare', 'insecure-remote-auth'])
def test_invalid_environment_configuration(overrides):
    env = dict(os.environ, DJANGO_SECRET_KEY='test-only-secret', DJANGO_DEBUG='False',
               DJANGO_ALLOWED_HOSTS='localhost', CHAT_BACKEND_TIMEOUT='25',
               CHAT_BACKEND_URL='http://127.0.0.1:8001/chat', CHAT_BACKEND_API_TOKEN='',
               CF_ACCESS_CLIENT_ID='', CF_ACCESS_CLIENT_SECRET='', DATABASE_URL='')
    env.update(overrides)
    result = subprocess.run([sys.executable, '-c', 'import chatbot.settings'],
                            env=env, capture_output=True, text=True)
    expect('Invalid configuration is rejected', result.returncode != 0, True)
    expect('Configuration error reported', 'ImproperlyConfigured' in result.stderr, True)


@pytest.mark.parametrize('optional_flag', [{}, {'new_chat': None}], ids=['omitted', 'null'])
def test_mock_accepts_optional_new_chat(optional_flag):
    expect('Optional new_chat HTTP status', mock_post({'session_id': 'test-session', 'message': 'Hello', **optional_flag}).status_code, 200)


def test_browser_cannot_override_new_chat(client, backend):
    conversation_id = send(client, 'Hello')['X-Conversation-ID']
    response = client.post(reverse('bot_response'), {
        'input_text': 'Follow-up', 'conversation_id': conversation_id, 'new_chat': 'true',
    })
    expect('Follow-up status', response.status_code, 200)
    expect('Django decides new_chat independently', backend[-1]['new_chat'], False)


def test_static_frontend_assets(client):
    home = client.get(reverse('home'))
    for name, snippet in [('chat.js', b'function loadChat()'), ('chat.css', b'.log-window')]:
        url = static('chatbotapp/' + name)
        expect(f'{name} referenced by template', url.encode() in home.content, True)
        response = client.get(url)
        expect(f'{name} HTTP status', response.status_code, 200)
        body = b''.join(response.streaming_content) if response.streaming else response.content
        expect(f'{name} contains expected code', snippet in body, True)


@pytest.mark.django_db
def test_chat_without_migrated_database():
    # A fresh SQLite database has no django_session table, as on a Heroku web dyno.
    env = dict(os.environ, DJANGO_SETTINGS_MODULE='chatbot.settings',
               DJANGO_SECRET_KEY='test-only-secret', DJANGO_DEBUG='False',
               DJANGO_ALLOWED_HOSTS='testserver',
               CHAT_BACKEND_URL='http://127.0.0.1:8001/chat',
               CHAT_BACKEND_API_TOKEN='', CF_ACCESS_CLIENT_ID='',
               CF_ACCESS_CLIENT_SECRET='', DATABASE_URL='sqlite:///:memory:')
    code = """
import django
django.setup()
import json
from django.conf import settings
from django.db import connection
from django.test import Client
from unittest.mock import patch
with patch('chatbotapp.views.reply', return_value='OK') as backend:
    client = Client()
    first = client.post('/bot_response/', {'input_text': 'Hello'})
    conversation_id = first['X-Conversation-ID']
    followup = client.post('/bot_response/', {
        'input_text': 'Next', 'conversation_id': conversation_id,
    })
    client.cookies[settings.SESSION_COOKIE_NAME] = 'tampered'
    tampered = client.post('/bot_response/', {
        'input_text': 'Next', 'conversation_id': conversation_id,
    })
    print(json.dumps({
        'session_engine': settings.SESSION_ENGINE,
        'database_tables': connection.introspection.table_names(),
        'first': first.status_code,
        'followup': followup.status_code,
        'tampered': tampered.status_code,
        'backend_calls': backend.call_count,
    }))
"""
    result = json.loads(subprocess.check_output([sys.executable, '-c', code], env=env, text=True))
    expect('Heroku chat without migrated DB', result, {
        'session_engine': 'django.contrib.sessions.backends.signed_cookies',
        'database_tables': [], 'first': 200, 'followup': 200,
        'tampered': 410, 'backend_calls': 2,
    })
