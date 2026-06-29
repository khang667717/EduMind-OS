// static/js/qa.js — EduMind OS Q&A Logic

const qaInput = document.getElementById('qa-input');
const btnSendQa = document.getElementById('btn-send-qa');
const chatHistory = document.getElementById('chat-history');
const qaSessionsList = document.getElementById('qa-sessions-list');
const btnNewChat = document.getElementById('btn-new-chat');

let currentSessionId = null;

if(btnSendQa && qaInput) {
  btnSendQa.addEventListener('click', sendQuestion);
  qaInput.addEventListener('keydown', (e) => {
    // Prevent sending while IME (like Unikey/Evkey) is still composing text
    if (e.isComposing || e.keyCode === 229) return;
    
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendQuestion();
    }
  });

  qaInput.addEventListener('input', () => {
    qaInput.style.height = 'auto';
    qaInput.style.height = (qaInput.scrollHeight) + 'px';
  });
  
  if (btnNewChat) {
    btnNewChat.addEventListener('click', startNewChat);
  }
  
  // Load sessions on init
  loadSessions();
}

async function loadSessions() {
  if (!qaSessionsList) return;
  try {
    const res = await window.api.get('/qa/sessions');
    const sessions = res.items || [];
    renderSessions(sessions);
  } catch (err) {
    console.error("Failed to load QA sessions:", err);
  }
}

function renderSessions(sessions) {
  qaSessionsList.innerHTML = '';
  if (sessions.length === 0) {
    qaSessionsList.innerHTML = '<div class="text-xs text-gray-400 p-2 text-center">No chat history</div>';
    return;
  }
  
  sessions.forEach(session => {
    const btn = document.createElement('button');
    btn.className = `w-full text-left px-3 py-2.5 rounded-lg text-sm truncate transition-colors flex items-center justify-between group ${session.id === currentSessionId ? 'bg-indigo-50 dark:bg-indigo-900/40 text-indigo-700 dark:text-indigo-300 font-medium' : 'hover:bg-gray-100 dark:hover:bg-gray-800 text-gray-700 dark:text-gray-300'}`;
    
    const titleSpan = document.createElement('span');
    titleSpan.className = 'truncate pr-2';
    titleSpan.textContent = session.title || 'New Chat';
    
    // Delete button
    const delBtn = document.createElement('div');
    delBtn.className = 'opacity-0 group-hover:opacity-100 p-1 hover:text-red-500 rounded transition-opacity';
    delBtn.innerHTML = '<i data-lucide="trash-2" class="w-3.5 h-3.5"></i>';
    delBtn.onclick = async (e) => {
      e.stopPropagation();
      await deleteSession(session.id);
    };

    btn.appendChild(titleSpan);
    btn.appendChild(delBtn);

    btn.onclick = () => loadChat(session.id);
    qaSessionsList.appendChild(btn);
  });
  
  // Re-initialize lucide icons for dynamic content
  if (window.lucide) {
    window.lucide.createIcons();
  }
}

async function deleteSession(id) {
  if (!confirm("Are you sure you want to delete this chat?")) return;
  try {
    await window.api.delete(`/qa/sessions/${id}`);
    if (currentSessionId === id) {
      startNewChat();
    } else {
      loadSessions();
    }
  } catch(err) {
    console.error("Delete session failed:", err);
  }
}

function startNewChat() {
  currentSessionId = null;
  loadSessions(); // Re-render to clear selection
  showEmptyState();
}

function showEmptyState() {
  chatHistory.innerHTML = `
    <div class="h-full flex flex-col items-center pt-12 text-center opacity-60">
      <div class="w-24 h-24 bg-indigo-100 dark:bg-indigo-900/30 rounded-full flex items-center justify-center mb-6">
        <i data-lucide="messages-square" class="w-12 h-12 text-indigo-400"></i>
      </div>
      <h3 class="text-xl font-bold font-display mb-2">How can I help you today?</h3>
      <p class="text-gray-500 max-w-md">I can summarize concepts, find specific information, and explain details based on the documents you've uploaded.</p>
    </div>
  `;
  if (window.lucide) {
    window.lucide.createIcons();
  }
}

async function loadChat(sessionId) {
  currentSessionId = sessionId;
  loadSessions(); // Re-render to highlight active session
  
  chatHistory.innerHTML = '<div class="text-center text-sm text-gray-500 my-4">Loading messages...</div>';
  
  try {
    const messages = await window.api.get(`/qa/sessions/${sessionId}`);
    chatHistory.innerHTML = '';
    
    if (messages.length === 0) {
        showEmptyState();
        return;
    }

    messages.forEach(msg => {
      let content = msg.content.replace(/\n/g, '<br>');
      appendMessage(msg.role, content);
    });
    chatHistory.scrollTop = chatHistory.scrollHeight;
    
  } catch(err) {
    chatHistory.innerHTML = `<div class="text-center text-sm text-red-500 my-4">Error loading messages: ${err.message}</div>`;
  }
}

async function sendQuestion() {
  const q = qaInput.value.trim();
  if (!q) return;
  
  qaInput.value = '';
  qaInput.style.height = 'auto';
  
  if (chatHistory.querySelector('.opacity-60')) {
    chatHistory.innerHTML = '';
  }

  appendMessage('user', q);
  
  const loadingId = 'msg-' + Date.now();
  appendMessage('system', 'Thinking...', loadingId);
  chatHistory.scrollTop = chatHistory.scrollHeight;

  try {
    const payload = { question: q, top_k: 5 };
    if (currentSessionId) {
      payload.session_id = currentSessionId;
    }

    const res = await window.api.post('/qa', payload);
    
    // Update current session id if a new one was created
    if (!currentSessionId && res.session_id) {
      currentSessionId = res.session_id;
    }
    loadSessions(); // Refresh list to show new chat or bump active to top

    const loadingEl = document.getElementById(loadingId);
    if (loadingEl) loadingEl.remove();

    let ansHtml = res.answer.replace(/\n/g, '<br>');
    if (res.cached) {
      ansHtml += ` <span class="text-xs bg-gray-200 dark:bg-gray-700 text-gray-600 dark:text-gray-300 px-2 rounded-full ml-2">Cached</span>`;
    }

    appendMessage('assistant', ansHtml);
    chatHistory.scrollTop = chatHistory.scrollHeight;

  } catch(err) {
    const loadingEl = document.getElementById(loadingId);
    if (loadingEl) loadingEl.remove();
    appendMessage('system', `Error: ${err.message}`);
  }
}

function appendMessage(role, text, id = null) {
  if(!chatHistory) return;
  const div = document.createElement('div');
  if (id) div.id = id;
  
  if (role === 'user') {
    div.className = 'ml-auto max-w-[85%] bg-gradient-to-br from-indigo-600 to-purple-600 text-white p-4 rounded-3xl rounded-tr-sm shadow-[0_4px_15px_rgba(99,102,241,0.3)] animate-fade-in';
    div.innerHTML = `<p class="text-[15px] font-medium">${text}</p>`;
  } else if (role === 'assistant') {
    div.className = 'mr-auto max-w-[85%] glass-panel p-5 rounded-3xl rounded-tl-sm shadow-md animate-fade-in';
    const formattedText = text.replace(/\[p\.\s*(\d+)\]/g, '<span class="text-indigo-600 dark:text-indigo-400 font-bold bg-indigo-50 dark:bg-indigo-900/30 px-2 py-0.5 rounded-lg border border-indigo-100 dark:border-indigo-800/50 mx-1 shadow-sm">$&</span>');
    div.innerHTML = `<p class="text-[15px] leading-relaxed text-gray-800 dark:text-gray-200">${formattedText}</p>`;
  } else {
    div.className = 'mx-auto text-center text-xs font-semibold text-indigo-500/70 uppercase tracking-widest my-4 animate-fade-in';
    div.innerText = text;
  }
  
  chatHistory.appendChild(div);
}
