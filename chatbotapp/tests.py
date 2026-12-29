"""Chatbot tests using the local mock, without an external LLM or Redis."""
import asyncio
from uuid import UUID, uuid4

import httpx
import pytest
from django.test import Client
from django.urls import reverse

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
def backend(monkeypatch):
    """Route Django's HTTP calls to the stateless FastAPI mock in process."""
    calls = []

    def post(url, *, json, timeout):
        assert url == views.CHAT_BACKEND_URL
        assert timeout == 10.0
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
        {'session_id': conversation_id, 'message': 'Hello'},
        {'session_id': conversation_id, 'message': 'Follow-up'},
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
    expect('Missing mock session ID HTTP status', mock_post({'message': 'Hello'}).status_code, 422)
