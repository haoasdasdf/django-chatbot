from uuid import uuid4

import httpx
from django.conf import settings
from django.shortcuts import render
from django.http import HttpResponse
from django.views.decorators.http import require_POST

def home(request):
    return render(request, 'home.html')


def reply(session_id, question, new_chat):
    headers = {}
    if settings.CHAT_BACKEND_API_TOKEN:
        headers['Authorization'] = f'Bearer {settings.CHAT_BACKEND_API_TOKEN}'
    if settings.CF_ACCESS_CLIENT_ID and settings.CF_ACCESS_CLIENT_SECRET:
        headers['CF-Access-Client-Id'] = settings.CF_ACCESS_CLIENT_ID
        headers['CF-Access-Client-Secret'] = settings.CF_ACCESS_CLIENT_SECRET

    response = httpx.post(
        settings.CHAT_BACKEND_URL,
        json={
            'session_id': session_id,
            'message': question,
            'new_chat': new_chat,
        },
        headers=headers,
        timeout=settings.CHAT_BACKEND_TIMEOUT,
    )
    response.raise_for_status()
    answer = response.json()['answer']
    if not isinstance(answer, str):
        raise ValueError('Invalid chat response')
    return answer


@require_POST
def bot_response(request):
    question = request.POST.get('input_text', '').strip()
    if not question:
        return HttpResponse('メッセージを入力してください。', status=400)

    conversation_id = request.POST.get('conversation_id') or None
    conversation_ids = request.session.get('chat_conversation_ids', [])

    # Django issues IDs; the browser cannot mark an arbitrary existing ID as new.
    is_new_conversation = conversation_id is None
    if is_new_conversation:
        conversation_id = str(uuid4())
    elif conversation_id not in conversation_ids:
        return HttpResponse('会話の有効期限が切れました。', status=410)

    try:
        answer = reply(conversation_id, question, new_chat=is_new_conversation)
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 410:
            return HttpResponse('会話の有効期限が切れました。', status=410)
        return HttpResponse('AIサーバーに接続できません。', status=502)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return HttpResponse('AIサーバーに接続できません。', status=502)

    if is_new_conversation:
        request.session['chat_conversation_ids'] = [*conversation_ids, conversation_id]

    response = HttpResponse(f'BOT: {answer}', content_type='text/plain')
    response['X-Conversation-ID'] = conversation_id
    return response
