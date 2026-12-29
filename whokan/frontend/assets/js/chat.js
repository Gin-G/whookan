// assets/js/chat.js

const params = new URLSearchParams(window.location.search);
const SKILL_ID = params.get('skill_id');
const SKILL_NAME = params.get('skill_name') || 'Skill Chat';

const HISTORY_PAGE = 50;
let ws = null;
let historyReceived = 0;
let allHistoryLoaded = false;

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

document.addEventListener('DOMContentLoaded', () => {
    if (!requireAuth()) return;

    if (!SKILL_ID) {
        showConnectionStatus('disconnected', 'No skill specified.');
        return;
    }

    document.getElementById('chat-skill-name').textContent = SKILL_NAME + ' Chat';
    document.title = 'WhoKan – ' + SKILL_NAME + ' Chat';

    const forumUrl = `/forum.html?skill_id=${encodeURIComponent(SKILL_ID)}&skill_name=${encodeURIComponent(SKILL_NAME)}`;
    document.getElementById('forum-link').href = forumUrl;

    document.getElementById('chat-form').addEventListener('submit', handleSend);

    // Load earlier messages button
    const loadEarlierBtn = document.getElementById('load-earlier-btn');
    if (loadEarlierBtn) {
        loadEarlierBtn.addEventListener('click', loadEarlierMessages);
    }

    // Who may edit what must be known before messages are drawn
    if (getCurrentUser()) connect();
    else document.addEventListener('userLoaded', connect, { once: true });
});

// ---------------------------------------------------------------------------
// WebSocket connection
// ---------------------------------------------------------------------------

function connect() {
    const token = localStorage.getItem('token');
    if (!token) {
        window.location.href = '/login.html';
        return;
    }

    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const apiBase = api.baseUrl.startsWith('http')
        ? api.baseUrl.replace(/^https?/, proto)
        : `${proto}://${window.location.host}${api.baseUrl}`;
    const wsUrl = `${apiBase}/skills/${SKILL_ID}/chat/ws?token=${encodeURIComponent(token)}`;

    showConnectionStatus('connecting', 'Connecting…');

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        showConnectionStatus('connected', 'Connected');
        document.getElementById('send-btn').disabled = false;
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        const shown = document.getElementById(`message-${data.id}`);
        if (data.type === 'deleted') {
            if (shown) shown.remove();
        } else if (data.type === 'edited') {
            if (shown) shown.replaceWith(_createMessageDiv(data));
        } else if (data.type === 'error') {
            showError(data.detail);
        } else if (!shown) {
            appendMessage(data);
            // A full page of history means there may be more
            if (data.type === 'history' && ++historyReceived === HISTORY_PAGE) {
                document.getElementById('load-earlier-btn').classList.remove('hidden');
            }
        }
    };

    ws.onclose = () => {
        showConnectionStatus('disconnected', 'Disconnected — reload to reconnect');
        document.getElementById('send-btn').disabled = true;
    };

    ws.onerror = () => {
        showConnectionStatus('disconnected', 'Connection error');
        document.getElementById('send-btn').disabled = true;
    };
}

// ---------------------------------------------------------------------------
// Send message
// ---------------------------------------------------------------------------

function handleSend(event) {
    event.preventDefault();
    const input = document.getElementById('chat-input');
    const text = input.value.trim();
    if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(text);
    input.value = '';
}

// ---------------------------------------------------------------------------
// Load earlier messages (history pagination)
// ---------------------------------------------------------------------------

async function loadEarlierMessages() {
    if (allHistoryLoaded) return;
    try {
        const data = await api.getChatHistory(SKILL_ID, document.querySelectorAll('[id^="message-"]').length);
        const msgs = data.messages || [];
        if (msgs.length < HISTORY_PAGE) {
            allHistoryLoaded = true;
            const btn = document.getElementById('load-earlier-btn');
            if (btn) btn.classList.add('hidden');
        }
        const container = document.getElementById('messages-container');
        const firstChild = container.firstChild;
        msgs.filter(msg => !document.getElementById(`message-${msg.id}`)).forEach(msg => {
            const div = _createMessageDiv({ ...msg, type: 'history' });
            container.insertBefore(div, firstChild);
        });
    } catch (err) {
        console.error('Error loading earlier messages:', err);
    }
}

// ---------------------------------------------------------------------------
// Render messages
// ---------------------------------------------------------------------------

function _createMessageDiv(data) {
    const div = document.createElement('div');
    div.className = data.type === 'history'
        ? 'flex flex-col opacity-70'
        : 'flex flex-col';
    div.id = `message-${data.id}`;
    div.innerHTML = `
        <div class="flex items-baseline gap-2">
            <span class="text-xs font-semibold text-indigo-700">${escapeHtml(data.author_name)}</span>
            <span class="text-xs text-gray-400">${formatDate(data.created_at)}${editedMark(data)}</span>
            ${ownerButtons(data)}
        </div>
        <p class="text-sm text-gray-800 mt-0.5 break-words">${escapeHtml(data.content)}</p>
    `;
    div.addEventListener('click', event => handleMessageAction(event, div, data));
    return div;
}

// The room is told of the change, which updates this page too
async function handleMessageAction(event, div, data) {
    const action = event.target.dataset.action;
    if (action === 'edit') {
        editInPlace(div.querySelector('p'), data.content, 1000,
            text => api.editChatMessage(SKILL_ID, data.id, text));
    }
    if (action !== 'delete' || !confirm('Delete this message?')) return;
    try {
        await api.deleteChatMessage(SKILL_ID, data.id);
    } catch (err) {
        showError(err.message || 'Failed to delete the message.');
    }
}

function appendMessage(data) {
    const container = document.getElementById('messages-container');
    const placeholder = document.getElementById('messages-placeholder');
    if (placeholder) placeholder.remove();

    container.appendChild(_createMessageDiv(data));
    container.scrollTop = container.scrollHeight;
}

// ---------------------------------------------------------------------------
// Connection status indicator
// ---------------------------------------------------------------------------

function showConnectionStatus(state, text) {
    const dot = document.getElementById('status-dot');
    const label = document.getElementById('status-text');
    label.textContent = text;
    dot.className = 'inline-block w-2 h-2 rounded-full ' + {
        connecting: 'bg-yellow-400',
        connected: 'bg-green-400',
        disconnected: 'bg-red-400',
    }[state];
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
