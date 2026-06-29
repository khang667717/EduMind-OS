// static/js/app.js — EduMind OS Global Logic

const state = {
  currentTab: 'dashboard',
  documents: [],
  quizSession: {
    questions: [],
    currentIndex: 0,
    conceptId: null
  },
  activeUploadTask: null,
  uploadPollingInterval: null
};

// ── UI Helpers ────────────────────────────────────────────────────────────
let lastToastMessage = null;
let toastTimeout = null;

function showToast(message, type = 'info') {
  if (message === lastToastMessage) return; // Tránh toast trùng lặp

  lastToastMessage = message;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => { lastToastMessage = null; }, 3000);

  const container = document.getElementById('toast-container');
  if (!container) return;
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  
  let icon = 'info';
  if (type === 'success') icon = 'check-circle';
  if (type === 'error') icon = 'alert-circle';

  toast.innerHTML = `
    <div class="flex items-center gap-3">
      <i data-lucide="${icon}" class="w-5 h-5"></i>
      <span class="text-sm font-medium">${message}</span>
    </div>
  `;
  container.appendChild(toast);
  lucide.createIcons({ root: toast });

  setTimeout(() => toast.classList.add('show'), 10);
  setTimeout(() => {
    toast.classList.remove('show');
    setTimeout(() => toast.remove(), 300);
  }, 3000);
}

function switchTab(tabId) {
  state.currentTab = tabId;
  
  document.querySelectorAll('.nav-btn').forEach(btn => {
    if (btn.dataset.tab === tabId) {
      btn.classList.add('text-blue-600', 'border-blue-600');
      btn.classList.remove('text-gray-500', 'border-transparent');
    } else {
      btn.classList.remove('text-blue-600', 'border-blue-600');
      btn.classList.add('text-gray-500', 'border-transparent');
    }
  });

  document.querySelectorAll('.tab-content').forEach(content => {
    if (content.id === `tab-${tabId}`) {
      content.classList.add('active');
    } else {
      content.classList.remove('active');
    }
  });

  // Call page-specific load functions
  if (tabId === 'dashboard' && window.loadDashboard) window.loadDashboard();
  if (tabId === 'upload' && window.loadDocuments) window.loadDocuments();
  if (tabId === 'quiz' && window.loadQuizConcepts) window.loadQuizConcepts();
}

// ── Dark Mode ─────────────────────────────────────────────────────────────
const themeToggleBtn = document.getElementById('theme-toggle');
const htmlEl = document.documentElement;

function initTheme() {
  const savedTheme = localStorage.getItem('theme');
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  
  if (savedTheme === 'dark' || (!savedTheme && prefersDark)) {
    htmlEl.classList.add('dark');
  } else {
    htmlEl.classList.remove('dark');
  }
}

if (themeToggleBtn) {
  themeToggleBtn.addEventListener('click', () => {
    htmlEl.classList.toggle('dark');
    const isDark = htmlEl.classList.contains('dark');
    localStorage.setItem('theme', isDark ? 'dark' : 'light');
    if (window.updateChartTheme) window.updateChartTheme();
  });
}

// ── API Helpers ───────────────────────────────────────────────────────────
window.api = {
  async get(url) {
    try {
      const res = await fetch(url);
      if (!res.ok) {
        let msg = `Lỗi hệ thống: ${res.status}`;
        try {
          const errData = await res.json();
          if (Array.isArray(errData.detail)) {
            msg = errData.detail.map(e => e.msg).join(', ');
          } else {
            msg = errData.detail || msg;
          }
        } catch(e) {}
        throw new Error(msg);
      }
      return await res.json();
    } catch (e) {
      showToast(e.message, 'error');
      throw e;
    }
  },
  async post(url, data) {
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
      });
      if (!res.ok) {
        let msg = `Lỗi hệ thống: ${res.status}`;
        try {
          const errData = await res.json();
          if (Array.isArray(errData.detail)) {
            msg = errData.detail.map(e => e.msg).join(', ');
          } else {
            msg = errData.detail || msg;
          }
        } catch(e) {}
        throw new Error(msg);
      }
      return await res.json();
    } catch (e) {
      showToast(e.message, 'error');
      throw e;
    }
  },
  async delete(url) {
    try {
      const res = await fetch(url, { method: 'DELETE' });
      if (!res.ok) {
        let msg = `Lỗi hệ thống: ${res.status}`;
        try {
          const errData = await res.json();
          msg = errData.detail || msg;
        } catch(e) {}
        throw new Error(msg);
      }
      return await res.json();
    } catch (e) {
      showToast(e.message, 'error');
      throw e;
    }
  }
};

// ── Init ──────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  
  document.querySelectorAll('.nav-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      const tab = e.currentTarget.dataset.tab;
      switchTab(tab);
    });
  });

  // Start with Dashboard
  switchTab('dashboard');
});
