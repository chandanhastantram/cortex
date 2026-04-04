/* ═══════════════════════════════════════════════════════════════
   Cortex — Dashboard JavaScript
   ═══════════════════════════════════════════════════════════════ */

// ── State ────────────────────────────────────────────────────────
let ws                  = null;
let currentConversationId = null;
let isStreaming          = false;
let reconnectAttempts    = 0;
const MAX_RECONNECT      = 10;

// ── DOM References ───────────────────────────────────────────────
const $  = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

const messagesEl          = $('#messages');
const messageInput        = $('#message-input');
const btnSend             = $('#btn-send');
const btnNewChat          = $('#btn-new-chat');
const convList            = $('#conversation-list');
const welcomeScreen       = $('#welcome-screen');
const messagesContainer   = $('#messages-container');
const typingIndicator     = $('#typing-indicator');
const modelBadge          = $('#model-badge');
const statusDot           = $('#status-dot');
const statusText          = $('#status-text');
const searchInput         = $('#search-input');
const btnPip              = $('#btn-pip');
const topbarTitle         = $('#topbar-title');

// ── Greeting ─────────────────────────────────────────────────────
(function setGreeting() {
  const h = new Date().getHours();
  const greeting = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
  if (topbarTitle) topbarTitle.textContent = greeting;
})();

// ── WebSocket ────────────────────────────────────────────────────
function connect() {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${protocol}//${location.host}/ws/chat`);

  ws.onopen = () => {
    reconnectAttempts = 0;
    statusDot.className = 'status-dot connected';
    statusText.textContent = 'Connected';
    loadConversations();
    loadHealth();
  };

  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    handleMessage(data);
  };

  ws.onclose = () => {
    statusDot.className = 'status-dot error';
    statusText.textContent = 'Disconnected';
    if (reconnectAttempts < MAX_RECONNECT) {
      reconnectAttempts++;
      const delay = Math.min(1000 * Math.pow(2, reconnectAttempts), 30000);
      statusText.textContent = `Reconnecting in ${Math.round(delay / 1000)}s…`;
      setTimeout(connect, delay);
    }
  };

  ws.onerror = () => {
    statusDot.className = 'status-dot error';
  };
}

function send(action, payload = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action, ...payload }));
  }
}

// ── Message Handling ─────────────────────────────────────────────
let streamBuffer    = '';
let streamMessageEl = null;

function handleMessage(data) {
  switch (data.type) {
    case 'token':          handleStreamToken(data); break;
    case 'done':           handleStreamDone(data);  break;
    case 'tool_use':       handleToolUse(data);     break;
    case 'conversations':  renderConversations(data.data); break;
    case 'messages':       renderMessages(data.data, data.conversation_id); break;
    case 'new_conversation':
      currentConversationId = data.conversation_id;
      showChatView();
      messagesEl.innerHTML = '';
      loadConversations();
      break;
    case 'conversation_deleted':
      if (currentConversationId === data.conversation_id) {
        currentConversationId = null;
        showWelcome();
      }
      loadConversations();
      break;
    case 'health':
      renderHealth(data.data);
      break;
  }
}

function handleStreamToken(data) {
  if (!isStreaming) {
    isStreaming     = true;
    streamBuffer    = '';
    streamMessageEl = appendMessage('assistant', '', false);
    typingIndicator.classList.remove('hidden');
    if (data.conversation_id && !currentConversationId) {
      currentConversationId = data.conversation_id;
    }
  }
  streamBuffer += data.content;
  updateMessageContent(streamMessageEl, streamBuffer);
  scrollToBottom();
}

function handleToolUse(data) {
  if (!isStreaming) {
    isStreaming     = true;
    streamBuffer    = '';
    streamMessageEl = appendMessage('assistant', '', false);
    typingIndicator.classList.remove('hidden');
    if (data.conversation_id && !currentConversationId) {
      currentConversationId = data.conversation_id;
    }
  }
  streamBuffer += `\n_⚡ Using tool: \`${data.name}\`_…\n`;
  updateMessageContent(streamMessageEl, streamBuffer);
  scrollToBottom();
}

function handleStreamDone(data) {
  isStreaming = false;
  typingIndicator.classList.add('hidden');
  btnSend.disabled       = false;
  messageInput.disabled  = false;
  messageInput.focus();

  if (streamMessageEl && data.content) {
    updateMessageContent(streamMessageEl, data.content);
  }

  if (data.model) {
    modelBadge.textContent = data.model;
    $('#stat-model').textContent = data.model;
  }

  if (data.latency_ms && streamMessageEl) {
    const metaEl = streamMessageEl.querySelector('.meta');
    if (metaEl) {
      metaEl.textContent = `${data.model || ''} · ${Math.round(data.latency_ms)}ms`;
    }
  }

  streamMessageEl = null;
  streamBuffer    = '';
  loadConversations();
  scrollToBottom();
}

// ── Render Functions ─────────────────────────────────────────────
function renderConversations(convs) {
  convList.innerHTML = '';

  if (!convs || convs.length === 0) {
    convList.innerHTML = `
      <div class="empty-state">
        <div class="emoji">💬</div>
        <p>No conversations yet.<br>Start a new chat!</p>
      </div>`;
    return;
  }

  convs.forEach(c => {
    const el = document.createElement('div');
    el.className = `conv-item${c.id === currentConversationId ? ' active' : ''}`;
    el.innerHTML = `
      <div class="conv-icon">💬</div>
      <div class="conv-info">
        <div class="conv-title">${escapeHtml(c.title || 'New Chat')}</div>
        <div class="conv-preview">${escapeHtml(c.preview || '')}</div>
      </div>
      <button class="conv-delete" title="Delete"
        onclick="event.stopPropagation(); deleteConversation('${c.id}')">✕</button>
    `;
    el.addEventListener('click', () => loadConversation(c.id));
    convList.appendChild(el);
  });
}

function renderMessages(msgs, convId) {
  currentConversationId = convId;
  showChatView();
  messagesEl.innerHTML = '';
  msgs.forEach(m => appendMessage(m.role, m.content, true));
  scrollToBottom();
  highlightActiveConv();
}

function appendMessage(role, content, skipAnim = false) {
  const el = document.createElement('div');
  el.className = `message ${role}`;
  if (skipAnim) el.style.animation = 'none';

  const avatarContent = role === 'user' ? '👤' : 'C';

  el.innerHTML = `
    <div class="avatar">${avatarContent}</div>
    <div>
      <div class="bubble">${formatMarkdown(content)}</div>
      <div class="meta"></div>
    </div>
  `;
  messagesEl.appendChild(el);
  return el;
}

function updateMessageContent(el, content) {
  if (!el) return;
  const bubble = el.querySelector('.bubble');
  if (bubble) bubble.innerHTML = formatMarkdown(content);
}

function renderHealth(data) {
  $('#stat-tokens').textContent = formatNumber(data.usage?.total_tokens || 0);
  $('#stat-cost').textContent   = '$' + (data.usage?.total_cost_usd || 0).toFixed(4);
  $('#stat-convs').textContent  = data.memory?.conversations || 0;
  $('#stat-msgs').textContent   = data.memory?.messages || 0;
  $('#stat-reqs').textContent   = data.usage?.total_requests || 0;
  $('#stat-model').textContent  = data.model || '—';
  modelBadge.textContent        = data.model || '—';
}

// ── Actions ──────────────────────────────────────────────────────
function sendMessage() {
  const text = messageInput.value.trim();
  if (!text || isStreaming) return;

  appendMessage('user', text);
  scrollToBottom();
  showChatView();

  // Update topbar title on first message
  if (!currentConversationId && topbarTitle) {
    topbarTitle.textContent = text.length > 42 ? text.slice(0, 42) + '…' : text;
  }

  send('chat', {
    message: text,
    conversation_id: currentConversationId,
  });

  messageInput.value        = '';
  messageInput.style.height = 'auto';
  btnSend.disabled          = true;
  messageInput.disabled     = true;
}

// Globally available for inline onclick chips
window.sendQuickMessage = function(text) {
  messageInput.value = text;
  sendMessage();
};

function loadConversations() { send('list_conversations'); }

function loadConversation(convId) {
  currentConversationId = convId;
  send('get_messages', { conversation_id: convId });
  highlightActiveConv();
}

function newChat() {
  currentConversationId = null;
  messagesEl.innerHTML  = '';
  showWelcome();
  highlightActiveConv();
  // Reset topbar title to greeting
  if (topbarTitle) {
    const h = new Date().getHours();
    topbarTitle.textContent = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
  }
}

function deleteConversation(convId) { send('delete_conversation', { conversation_id: convId }); }

function loadHealth() {
  send('health');
  setInterval(() => send('health'), 30000);
}

// ── UI Helpers ───────────────────────────────────────────────────
function showChatView() {
  welcomeScreen.classList.add('hidden');
  messagesContainer.classList.remove('hidden');
}

function showWelcome() {
  welcomeScreen.classList.remove('hidden');
  messagesContainer.classList.add('hidden');
}

function highlightActiveConv() {
  $$('.conv-item').forEach(el => el.classList.remove('active'));
  if (currentConversationId) {
    $$('.conv-item').forEach(el => {
      if (el.dataset.id === currentConversationId) el.classList.add('active');
    });
  }
}

function scrollToBottom() {
  requestAnimationFrame(() => {
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
  });
}

function formatNumber(n) {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000)     return (n / 1_000).toFixed(1) + 'K';
  return String(n);
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

// ── Markdown Formatter ───────────────────────────────────────────
function formatMarkdown(text) {
  if (!text) return '';
  let html = escapeHtml(text);

  // Fenced code blocks
  html = html.replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, code) =>
    `<pre><code class="language-${lang}">${code.trim()}</code></pre>`);

  // Inline code
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

  // Bold & italic
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/\*(.+?)\*/g, '<em>$1</em>');

  // Tool usage line (italics)
  html = html.replace(/_⚡ Using tool: `(.+?)`_/g,
    '<em style="font-size:12px;color:var(--ink-muted)">⚡ Using tool: <code>$1</code></em>');

  // Headers
  html = html.replace(/^### (.+)$/gm, '<h4>$1</h4>');
  html = html.replace(/^## (.+)$/gm,  '<h3>$1</h3>');
  html = html.replace(/^# (.+)$/gm,   '<h2>$1</h2>');

  // Unordered lists
  html = html.replace(/^- (.+)$/gm, '<li>$1</li>');
  html = html.replace(/(<li>[\s\S]*?<\/li>)/g, '<ul>$1</ul>');
  html = html.replace(/<\/ul>\s*<ul>/g, '');

  // Ordered lists
  html = html.replace(/^\d+\. (.+)$/gm, '<li>$1</li>');

  // Paragraphs
  html = html.replace(/\n\n/g, '</p><p>');
  html = html.replace(/\n/g, '<br>');

  if (!html.startsWith('<h') && !html.startsWith('<pre') && !html.startsWith('<ul')) {
    html = '<p>' + html + '</p>';
  }

  return html;
}

// ── Tab Navigation ───────────────────────────────────────────────
$$('.nav-tab').forEach(tab => {
  tab.addEventListener('click', () => {
    $$('.nav-tab').forEach(t => t.classList.remove('active'));
    tab.classList.add('active');

    const target = tab.dataset.tab;
    convList.classList.toggle('hidden', target !== 'chats');
    $('#task-panel').classList.toggle('hidden', target !== 'tasks');
    $('#analytics-panel').classList.toggle('hidden', target !== 'analytics');

    if (target === 'tasks')     loadTasks();
    if (target === 'analytics') send('health');
  });
});

// ── Task Management ──────────────────────────────────────────────
async function loadTasks() {
  try {
    const resp  = await fetch('/api/tasks');
    const tasks = await resp.json();
    renderTasks(tasks);
  } catch (e) {
    console.error('Failed to load tasks:', e);
  }
}

function renderTasks(tasks) {
  const list = $('#task-list');
  list.innerHTML = '';

  if (!tasks || tasks.length === 0) {
    list.innerHTML = `
      <div class="empty-state">
        <div class="emoji">✅</div>
        <p>No tasks yet. Add one above!</p>
      </div>`;
    return;
  }

  tasks.forEach(t => {
    const el = document.createElement('div');
    el.className = `task-item${t.status === 'done' ? ' done' : ''}`;
    el.innerHTML = `
      <div class="task-checkbox${t.status === 'done' ? ' done' : ''}"
        onclick="toggleTask('${t.id}', '${t.status}')"></div>
      <span class="task-title">${escapeHtml(t.title)}</span>
      <span class="task-priority ${t.priority}">${t.priority}</span>
      <button class="task-delete" onclick="removeTask('${t.id}')">✕</button>
    `;
    list.appendChild(el);
  });
}

async function addTask() {
  const input = $('#task-input');
  const title = input.value.trim();
  if (!title) return;

  try {
    await fetch('/api/tasks', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    });
    input.value = '';
    loadTasks();
  } catch (e) {
    console.error('Failed to add task:', e);
  }
}

async function toggleTask(id, currentStatus) {
  const newStatus = currentStatus === 'done' ? 'todo' : 'done';
  try {
    await fetch(`/api/tasks/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: newStatus }),
    });
    loadTasks();
  } catch (e) {
    console.error('Failed to update task:', e);
  }
}

async function removeTask(id) {
  try {
    await fetch(`/api/tasks/${id}`, { method: 'DELETE' });
    loadTasks();
  } catch (e) {
    console.error('Failed to delete task:', e);
  }
}

window.toggleTask = toggleTask;
window.removeTask = removeTask;
window.deleteConversation = deleteConversation;

// ── Topbar Buttons ───────────────────────────────────────────────
$('#btn-clear-chat')?.addEventListener('click', () => {
  if (!messagesEl.children.length) return;
  if (confirm('Clear this conversation?')) {
    currentConversationId = null;
    messagesEl.innerHTML  = '';
    showWelcome();
    const h = new Date().getHours();
    if (topbarTitle) topbarTitle.textContent = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
  }
});

$('#btn-export-chat')?.addEventListener('click', () => {
  const msgs = [...$$('.message')].map(el => {
    const role   = el.classList.contains('user') ? 'YOU' : 'CORTEX';
    const bubble = el.querySelector('.bubble');
    return `[${role}]\n${bubble ? bubble.innerText : ''}`;
  }).join('\n\n---\n\n');

  if (!msgs.trim()) { alert('Nothing to export.'); return; }

  const blob = new Blob([msgs], { type: 'text/plain' });
  const a    = Object.assign(document.createElement('a'), {
    href: URL.createObjectURL(blob),
    download: `cortex-chat-${Date.now()}.txt`,
  });
  a.click();
});

// ── Sidebar toggle (mobile) ──────────────────────────────────────
$('#btn-sidebar-toggle')?.addEventListener('click', () => {
  $('#sidebar').classList.toggle('open');
});

// ── Event Listeners ──────────────────────────────────────────────
messageInput.addEventListener('input', () => {
  btnSend.disabled      = !messageInput.value.trim() || isStreaming;
  messageInput.style.height = 'auto';
  messageInput.style.height = Math.min(messageInput.scrollHeight, 200) + 'px';
});

messageInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

btnSend.addEventListener('click', sendMessage);
btnNewChat.addEventListener('click', newChat);

$('#btn-add-task')?.addEventListener('click', addTask);
$('#task-input')?.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') addTask();
});

searchInput.addEventListener('input', () => {
  const query = searchInput.value.toLowerCase();
  $$('.conv-item').forEach(el => {
    const title   = el.querySelector('.conv-title')?.textContent.toLowerCase()   || '';
    const preview = el.querySelector('.conv-preview')?.textContent.toLowerCase() || '';
    el.style.display = (title.includes(query) || preview.includes(query)) ? '' : 'none';
  });
});

// ── Picture-in-Picture ───────────────────────────────────────────
if (btnPip) {
  btnPip.addEventListener('click', async () => {
    if (!('documentPictureInPicture' in window)) {
      alert('Document PiP is not supported in this browser. Use a Chromium-based browser.');
      return;
    }

    if (window.documentPictureInPicture.window) {
      window.documentPictureInPicture.window.close();
      return;
    }

    try {
      const pipWindow = await window.documentPictureInPicture.requestWindow({
        width: 400, height: 600,
      });

      // Copy stylesheets
      [...document.styleSheets].forEach(sheet => {
        try {
          const css   = [...sheet.cssRules].map(r => r.cssText).join('');
          const style = document.createElement('style');
          style.textContent = css;
          pipWindow.document.head.appendChild(style);
        } catch {
          const link = document.createElement('link');
          Object.assign(link, { rel: 'stylesheet', type: sheet.type, media: sheet.media, href: sheet.href });
          pipWindow.document.head.appendChild(link);
        }
      });

      // Copy Google Fonts
      document.querySelectorAll('link[href*="fonts.googleapis.com"]').forEach(link => {
        pipWindow.document.head.appendChild(link.cloneNode(true));
      });

      const app = document.getElementById('app');
      const placeholder = document.createElement('div');
      placeholder.innerHTML = `
        <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;
          height:100vh;font-family:'DM Sans',sans-serif;background:var(--paper);color:var(--ink-muted);">
          <div style="font-size:36px;margin-bottom:16px;">✦</div>
          <p style="font-family:'Playfair Display',serif;font-size:18px;font-style:italic;">Cortex is in Picture-in-Picture</p>
          <p style="margin-top:8px;font-size:13px;">Close the floating window to restore.</p>
        </div>`;
      app.parentNode.insertBefore(placeholder, app);
      pipWindow.document.body.appendChild(app);

      pipWindow.addEventListener('pagehide', () => {
        placeholder.parentNode.insertBefore(app, placeholder);
        placeholder.remove();
      });

    } catch (e) {
      console.error('PiP failed:', e);
      alert('Failed to open Picture-in-Picture mode.');
    }
  });
}

// ── Init ─────────────────────────────────────────────────────────
connect();