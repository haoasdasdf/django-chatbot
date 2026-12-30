const $input = $('.input_text');
const $chatlog = $('.chat-log');
const $form = $('form');
const $submit = $form.find('button[type="submit"]');
const $start = $('#start-chat');
const HISTORY_KEY = 'django_chatbot_history';

// ユーザーとボットのメッセージをHTMLではなくテキストとして表示する
function createRow_user(text) {
    const $row = $('<p class="chat-text-color1">');
    $row.append($('<span>').text(text));
    $chatlog.append($row);
}

function createRow_bot(text) {
    const $row = $('<p class="chat-text-color2">');
    $row.append($('<span>').text(text));
    $chatlog.append($row);
}

function renderMessage(role, text) {
    if (role === 'user') {
        createRow_user('あなた : ' + text);
    } else {
        createRow_bot(text);
    }
}

function loadChat() {
    const empty = { conversationId: null, expired: false, messages: [] };
    try {
        const saved = JSON.parse(sessionStorage.getItem(HISTORY_KEY) || 'null');
        if (!saved) return empty;

        // Migrate old, display-only history without treating it as active.
        const messages = Array.isArray(saved) ? saved : saved.messages;
        const validMessages = Array.isArray(messages) ? messages.filter(message =>
            message && ['user', 'assistant'].includes(message.role)
            && typeof message.text === 'string'
        ) : [];
        const conversationId = typeof saved.conversationId === 'string'
            && saved.conversationId ? saved.conversationId : null;
        return {
            conversationId,
            expired: saved.expired === true || (!conversationId && validMessages.length > 0),
            messages: validMessages,
        };
    } catch (error) {
        console.warn('Could not load chat history:', error);
        return empty;
    }
}

let chat = loadChat();
let busy = false;

function saveChat() {
    try {
        sessionStorage.setItem(HISTORY_KEY, JSON.stringify(chat));
    } catch (error) {
        console.warn('Could not save chat history:', error);
    }
}

function updateControls() {
    $input.prop('disabled', busy || chat.expired);
    $submit.prop('disabled', busy || chat.expired);
    $('#expired-notice').prop('hidden', !chat.expired);
    $start.prop('disabled', busy);
}

function addMessage(role, text) {
    chat.messages.push({ role, text });
    renderMessage(role, text);
}

function scrollToBottom() {
    $chatlog[0].scrollTop = $chatlog[0].scrollHeight;
}

function markExpired() {
    chat.expired = true;
    saveChat();
    updateControls();
}

function startNewChat() {
    // Reset only the frontend. The next message creates backend context.
    chat = { conversationId: null, expired: false, messages: [] };
    saveChat();
    $chatlog.empty();
    $input.val('');
    updateControls();
    $input.focus();
}

// ページ更新時にタブ内のチャット履歴を復元する
chat.messages.forEach(({ role, text }) => renderMessage(role, text));
scrollToBottom();
updateControls();

$start.on('click', function () {
    if (!busy) startNewChat();
});

$form.submit(async function (event) {
    event.preventDefault();
    if (busy || chat.expired) return;
    const question = $input.val().trim();
    if (!question) return;

    busy = true;
    updateControls();
    try {
        // A fresh tab sends an empty conversation ID on its first message.
        const request = $.ajax({
            url: $form.prop('action'),
            type: 'POST',
            data: {
                csrfmiddlewaretoken: $form.find('[name="csrfmiddlewaretoken"]').val(),
                conversation_id: chat.conversationId || '',
                input_text: question,
            },
            dataType: 'text',
        });
        const answer = await request;
        const conversationId = request.getResponseHeader('X-Conversation-ID');
        if (!conversationId) throw new Error('Missing conversation ID');
        chat.conversationId = conversationId;
        addMessage('user', question);
        addMessage('assistant', answer);
        saveChat();
        $input.val('');
        scrollToBottom();
    } catch (error) {
        if (error.status === 410) {
            markExpired();
        } else {
            window.alert('もう一度やり直してください');
        }
    } finally {
        busy = false;
        updateControls();
        if (!chat.expired) $input.focus();
    }
});
