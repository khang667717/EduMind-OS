// static/js/dashboard.js — EduMind OS Dashboard & Upload Logic

let scoreChartInstance = null;

window.loadDashboard = async function() {
  try {
    const stats = await window.api.get('/dashboard/stats');
    renderStatsGrid(stats);
    renderChart(stats.chart_labels, stats.chart_data);

    const reviews = await window.api.get('/review/today');
    renderReviewList(reviews.concepts);
  } catch (err) {
    console.error(err);
    if(window.showToast) showToast('Failed to load dashboard', 'error');
  }
};

function renderStatsGrid(stats) {
  const grid = document.getElementById('stats-grid');
  if(!grid) return;
  grid.innerHTML = `
    <div class="glass-panel p-5 rounded-3xl flex flex-col items-center justify-center text-center relative overflow-hidden group">
      <div class="absolute inset-0 bg-gradient-to-br from-orange-500/10 to-red-500/10 opacity-0 group-hover:opacity-100 transition-all duration-300"></div>
      <div class="p-3 bg-orange-100 dark:bg-orange-900/40 rounded-xl mb-3 relative z-10">
        <i data-lucide="flame" class="w-7 h-7 text-orange-500"></i>
      </div>
      <span class="text-3xl font-bold font-display relative z-10">${stats.streak_days}</span>
      <span class="text-xs font-semibold text-gray-500 uppercase tracking-widest mt-1 relative z-10">Day Streak</span>
    </div>
    <div class="glass-panel p-5 rounded-3xl flex flex-col items-center justify-center text-center relative overflow-hidden group">
      <div class="absolute inset-0 bg-gradient-to-br from-blue-500/10 to-indigo-500/10 opacity-0 group-hover:opacity-100 transition-all duration-300"></div>
      <div class="p-3 bg-blue-100 dark:bg-blue-900/40 rounded-xl mb-3 relative z-10">
        <i data-lucide="library" class="w-7 h-7 text-blue-500"></i>
      </div>
      <span class="text-3xl font-bold font-display relative z-10">${stats.total_documents}</span>
      <span class="text-xs font-semibold text-gray-500 uppercase tracking-widest mt-1 relative z-10">Documents</span>
    </div>
    <div class="glass-panel p-5 rounded-3xl flex flex-col items-center justify-center text-center relative overflow-hidden group">
      <div class="absolute inset-0 bg-gradient-to-br from-purple-500/10 to-fuchsia-500/10 opacity-0 group-hover:opacity-100 transition-all duration-300"></div>
      <div class="p-3 bg-purple-100 dark:bg-purple-900/40 rounded-xl mb-3 relative z-10">
        <i data-lucide="brain-circuit" class="w-7 h-7 text-purple-500"></i>
      </div>
      <span class="text-3xl font-bold font-display relative z-10">${stats.total_quizzes}</span>
      <span class="text-xs font-semibold text-gray-500 uppercase tracking-widest mt-1 relative z-10">Quizzes Done</span>
    </div>
    <div class="glass-panel p-5 rounded-3xl flex flex-col items-center justify-center text-center relative overflow-hidden group">
      <div class="absolute inset-0 bg-gradient-to-br from-green-500/10 to-emerald-500/10 opacity-0 group-hover:opacity-100 transition-all duration-300"></div>
      <div class="p-3 bg-green-100 dark:bg-green-900/40 rounded-xl mb-3 relative z-10">
        <i data-lucide="target" class="w-7 h-7 text-green-500"></i>
      </div>
      <span class="text-3xl font-bold font-display relative z-10">${stats.avg_score_7_days}%</span>
      <span class="text-xs font-semibold text-gray-500 uppercase tracking-widest mt-1 relative z-10">7d Accuracy</span>
    </div>
  `;
  lucide.createIcons({ root: grid });
}

function renderChart(labels, data) {
  const canvas = document.getElementById('scoreChart');
  if(!canvas) return;
  const ctx = canvas.getContext('2d');
  const isDark = document.documentElement.classList.contains('dark');
  
  if (scoreChartInstance) {
    scoreChartInstance.destroy();
  }

  // Create gradient fill
  const gradient = ctx.createLinearGradient(0, 0, 0, 400);
  gradient.addColorStop(0, 'rgba(99, 102, 241, 0.4)'); // indigo-500
  gradient.addColorStop(1, 'rgba(99, 102, 241, 0.0)');

  scoreChartInstance = new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels,
      datasets: [{
        label: 'Accuracy (%)',
        data: data,
        borderColor: '#6366f1',
        backgroundColor: gradient,
        borderWidth: 3,
        pointBackgroundColor: '#fff',
        pointBorderColor: '#6366f1',
        pointBorderWidth: 2,
        pointRadius: 4,
        pointHoverRadius: 6,
        fill: true,
        tension: 0.4 // Smooth curves
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { 
        legend: { display: false },
        tooltip: {
          backgroundColor: 'rgba(17, 24, 39, 0.8)',
          titleFont: { family: 'Outfit', size: 14 },
          bodyFont: { family: 'Inter', size: 13 },
          padding: 12,
          cornerRadius: 8,
          displayColors: false
        }
      },
      scales: {
        y: { 
          beginAtZero: true, 
          max: 100,
          border: { display: false },
          grid: { color: isDark ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.05)' },
          ticks: { color: isDark ? '#9ca3af' : '#6b7280', font: { family: 'Outfit' } }
        },
        x: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: isDark ? '#9ca3af' : '#6b7280', font: { family: 'Outfit' } }
        }
      }
    }
  });
}

window.updateChartTheme = function() {
  if (scoreChartInstance) {
    const isDark = document.documentElement.classList.contains('dark');
    scoreChartInstance.options.scales.y.grid.color = isDark ? 'rgba(255,255,255,0.05)' : 'rgba(0,0,0,0.05)';
    scoreChartInstance.options.scales.y.ticks.color = isDark ? '#9ca3af' : '#6b7280';
    scoreChartInstance.options.scales.x.ticks.color = isDark ? '#9ca3af' : '#6b7280';
    scoreChartInstance.update();
  }
};

function renderReviewList(concepts) {
  const list = document.getElementById('review-list');
  const badge = document.getElementById('review-badge');
  if(!list || !badge) return;
  
  badge.textContent = concepts.length;
  
  if (concepts.length === 0) {
    list.innerHTML = `
      <div class="flex flex-col items-center justify-center py-6 text-gray-500">
        <i data-lucide="check-circle" class="w-10 h-10 mb-2 text-green-500"></i>
        <p class="text-sm">All caught up for today!</p>
      </div>
    `;
    lucide.createIcons({ root: list });
    document.getElementById('btn-start-review').disabled = true;
    return;
  }

  document.getElementById('btn-start-review').disabled = false;
  
  list.innerHTML = concepts.map(c => `
    <div class="p-4 bg-white/60 dark:bg-gray-800/60 rounded-2xl flex justify-between items-center border border-gray-200/50 dark:border-gray-700/50 shadow-sm hover:shadow-md transition-shadow group">
      <div>
        <p class="font-bold text-sm truncate w-40 sm:w-48 group-hover:text-indigo-600 dark:group-hover:text-indigo-400 transition-colors">${c.name}</p>
        <p class="text-xs text-gray-500 mt-1 font-medium">Memory Strength: ${(c.easiness).toFixed(1)}</p>
      </div>
      <div class="bg-gradient-to-r from-red-500 to-orange-500 text-white px-3 py-1 rounded-full text-[10px] font-black uppercase tracking-wider shadow-sm">
        Review
      </div>
    </div>
  `).join('');
}

const btnStartReview = document.getElementById('btn-start-review');
if(btnStartReview) {
  btnStartReview.addEventListener('click', () => {
    if(window.switchTab) switchTab('quiz');
  });
}

// ── Upload Feature ────────────────────────────────────────────────────────
const dropZone = document.getElementById('drop-zone');
const fileInput = document.getElementById('file-input');

if(dropZone && fileInput) {
  dropZone.addEventListener('click', () => fileInput.click());
  dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.classList.add('dragover'); });
  dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
  dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
    if (e.dataTransfer.files.length) handleFileUpload(e.dataTransfer.files[0]);
  });
  fileInput.addEventListener('change', (e) => {
    if (e.target.files.length) handleFileUpload(e.target.files[0]);
  });
}

async function handleFileUpload(file) {
  if (!file.name.endsWith('.pdf') && !file.name.endsWith('.txt')) {
    if(window.showToast) showToast('Only PDF and TXT allowed', 'error');
    return;
  }

  const formData = new FormData();
  formData.append('file', file);

  try {
    const statusBox = document.getElementById('upload-status');
    statusBox.classList.remove('hidden');
    document.getElementById('upload-filename').textContent = file.name;
    document.getElementById('upload-pct').textContent = '0%';
    document.getElementById('upload-progress-bar').style.width = '0%';
    document.getElementById('upload-msg').textContent = 'Uploading...';
    document.getElementById('btn-cancel-upload').classList.remove('hidden');

    const res = await fetch('/documents/upload', {
      method: 'POST',
      body: formData
    });
    
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Upload failed');

    if (data.async === false) {
      // Synchronous processing (small files)
      document.getElementById('upload-pct').textContent = '100%';
      document.getElementById('upload-progress-bar').style.width = '100%';
      document.getElementById('upload-msg').textContent = 'Processing completed!';
      document.getElementById('btn-cancel-upload').classList.add('hidden');
      if(window.showToast) showToast('Document ready!', 'success');
      setTimeout(() => {
        document.getElementById('upload-status').classList.add('hidden');
      }, 3000);
      if(window.loadDocuments) window.loadDocuments();
    } else {
      // Asynchronous processing (large files)
      pollUploadTask(data.task_id);
    }

  } catch (err) {
    if(window.showToast) showToast(err.message, 'error');
    document.getElementById('upload-status').classList.add('hidden');
  }
}

function pollUploadTask(taskId) {
  state.activeUploadTask = taskId;
  
  if (state.uploadPollingInterval) clearInterval(state.uploadPollingInterval);
  
  state.uploadPollingInterval = setInterval(async () => {
    try {
      const res = await window.api.get(`/tasks/${taskId}`);
      const task = res.task;
      
      const pct = Math.round(task.progress);
      document.getElementById('upload-pct').textContent = `${pct}%`;
      document.getElementById('upload-progress-bar').style.width = `${pct}%`;
      
      if (task.status === 'completed') {
        clearInterval(state.uploadPollingInterval);
        document.getElementById('upload-msg').textContent = 'Processing completed!';
        document.getElementById('btn-cancel-upload').classList.add('hidden');
        if(window.showToast) showToast('Document ready!', 'success');
        setTimeout(() => {
          document.getElementById('upload-status').classList.add('hidden');
        }, 3000);
        if(window.loadDocuments) window.loadDocuments();
      } else if (task.status === 'failed' || task.status === 'cancelled') {
        clearInterval(state.uploadPollingInterval);
        document.getElementById('upload-msg').textContent = task.error_message || 'Task failed/cancelled';
        document.getElementById('upload-progress-bar').classList.replace('bg-blue-600', 'bg-red-500');
        document.getElementById('btn-cancel-upload').classList.add('hidden');
      } else {
        document.getElementById('upload-msg').textContent = `Processing (${task.status})...`;
      }
    } catch (err) {
      console.error('Polling error', err);
    }
  }, 1000);
}

const btnCancelUpload = document.getElementById('btn-cancel-upload');
if(btnCancelUpload) {
  btnCancelUpload.addEventListener('click', async () => {
    if (state.activeUploadTask) {
      try {
        await window.api.post(`/tasks/${state.activeUploadTask}/cancel`);
        if(window.showToast) showToast('Cancellation requested', 'info');
      } catch(err) {
        if(window.showToast) showToast('Could not cancel', 'error');
      }
    }
  });
}

window.loadDocuments = async function() {
  try {
    const docsData = await window.api.get('/documents');
    const items = docsData.items || [];
    const list = document.getElementById('doc-list');
    
    const badge = document.getElementById('doc-count-badge');
    if (badge) badge.textContent = items.length;
    
    if(!list) return;
    
    if (items.length === 0) {
      list.innerHTML = `
        <div class="text-center py-8 opacity-60">
          <i data-lucide="file-x" class="w-12 h-12 mx-auto mb-3 text-gray-400"></i>
          <p>No documents uploaded yet</p>
        </div>
      `;
    } else {
      list.innerHTML = items.map(d => `
        <div class="glass-panel p-5 rounded-2xl flex items-center justify-between group hover:shadow-[0_8px_30px_rgb(0,0,0,0.04)] dark:hover:shadow-[0_8px_30px_rgb(0,0,0,0.2)] transition-all">
          <div class="flex items-center gap-4 overflow-hidden">
            <div class="p-3 bg-indigo-50 dark:bg-indigo-900/30 rounded-xl group-hover:scale-110 transition-transform flex-shrink-0">
              <i data-lucide="${d.file_type === 'application/pdf' ? 'file-text' : 'file'}" class="w-7 h-7 text-indigo-500"></i>
            </div>
            <div class="truncate">
              <h4 class="font-bold text-base truncate mb-1 group-hover:text-indigo-600 dark:group-hover:text-indigo-400 transition-colors">${d.filename}</h4>
              <p class="text-xs font-semibold text-gray-500 uppercase tracking-wider">${(d.size_bytes/1024/1024).toFixed(2)} MB <span class="mx-1">•</span> <span class="${d.status === 'ready' ? 'text-green-500' : 'text-orange-500'}">${d.status}</span></p>
            </div>
          </div>
          <button onclick="deleteDocument('${d.id}')" class="p-2.5 text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30 rounded-xl transition-all opacity-0 group-hover:opacity-100">
            <i data-lucide="trash-2" class="w-5 h-5"></i>
          </button>
        </div>
      `).join('');
    }
    lucide.createIcons({ root: list });
  } catch (err) {
    console.error(err);
  }
};

window.deleteDocument = async function(id) {
  if (!confirm('Delete this document?')) return;
  try {
    await fetch(`/documents/${id}`, { method: 'DELETE' });
    if(window.showToast) showToast('Document deleted', 'success');
    if(window.loadDocuments) window.loadDocuments();
  } catch(err) {
    if(window.showToast) showToast('Delete failed', 'error');
  }
};
