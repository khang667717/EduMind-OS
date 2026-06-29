// static/js/quiz.js — EduMind OS Quiz Logic

window.loadQuizConcepts = async function() {
  try {
    const res = await window.api.get('/concepts');
    const select = document.getElementById('quiz-target-select');
    if(!select) return;
    
    if (res.concepts.length === 0) {
      select.innerHTML = '<option value="">No concepts available</option>';
      return;
    }
    select.innerHTML = '';
    res.concepts.forEach(c => {
      select.innerHTML += `<option value="${c.id}">${c.name} (EF: ${c.easiness.toFixed(1)})</option>`;
    });
  } catch(err) {
    console.error(err);
  }
};

const btnGenQuiz = document.getElementById('btn-generate-quiz');
if(btnGenQuiz) {
  btnGenQuiz.addEventListener('click', async () => {
    btnGenQuiz.disabled = true;
    btnGenQuiz.innerHTML = '<i data-lucide="loader-2" class="w-5 h-5 animate-spin"></i> Generating...';
    lucide.createIcons({ root: btnGenQuiz });
    
    const target = document.getElementById('quiz-target-select').value;
    const count = parseInt(document.getElementById('quiz-num').value);
    
    const payload = { num_questions: count, concept_id: target, force_refresh: true };

    try {
      const res = await window.api.post('/quiz/generate', payload);
      state.quizSession.questions = res.questions;
      state.quizSession.currentIndex = 0;
      state.quizSession.conceptId = res.concept_id; 
      
      if (res.from_cache && window.showToast) showToast('Loaded from cache', 'info');
      
      document.getElementById('quiz-setup-view').classList.add('hidden');
      document.getElementById('quiz-active-view').classList.remove('hidden');
      document.getElementById('quiz-active-view').classList.add('flex');
      
      renderCurrentQuestion();
      
    } catch(err) {
      if(window.showToast) showToast(err.message, 'error');
    } finally {
      btnGenQuiz.disabled = false;
      btnGenQuiz.innerHTML = '<i data-lucide="zap" class="w-5 h-5"></i> Generate Questions';
      lucide.createIcons({ root: btnGenQuiz });
    }
  });
}

const btnQuitQuiz = document.getElementById('btn-quit-quiz');
if(btnQuitQuiz) {
  btnQuitQuiz.addEventListener('click', quitQuiz);
}

function quitQuiz() {
  document.getElementById('quiz-active-view').classList.add('hidden');
  document.getElementById('quiz-active-view').classList.remove('flex');
  document.getElementById('quiz-setup-view').classList.remove('hidden');
  if(window.loadDashboard) window.loadDashboard();
}

const btnNextQuiz = document.getElementById('btn-next-quiz');
if(btnNextQuiz) {
  btnNextQuiz.addEventListener('click', () => {
    state.quizSession.currentIndex++;
    if (state.quizSession.currentIndex >= state.quizSession.questions.length) {
      if(window.showToast) showToast('Quiz completed!', 'success');
      quitQuiz();
    } else {
      renderCurrentQuestion();
    }
  });
}

function renderCurrentQuestion() {
  const qIndex = state.quizSession.currentIndex;
  const total = state.quizSession.questions.length;
  const q = state.quizSession.questions[qIndex];
  
  document.getElementById('quiz-progress-text').textContent = `${qIndex + 1} / ${total}`;
  document.getElementById('quiz-progress-bar').style.width = `${((qIndex)/total)*100}%`;
  
  document.getElementById('quiz-question-text').textContent = q.question;
  document.getElementById('quiz-explanation-block').classList.add('hidden');
  document.getElementById('btn-next-quiz').classList.add('hidden');
  
  const container = document.getElementById('quiz-options-container');
  container.innerHTML = '';
  
  q.options.forEach(opt => {
    const btn = document.createElement('button');
    btn.className = 'w-full text-left p-5 rounded-2xl border-2 border-transparent bg-gray-50 dark:bg-gray-700/30 hover:bg-white dark:hover:bg-gray-700 hover:border-indigo-300 dark:hover:border-indigo-500/50 transition-all shadow-sm hover:shadow-md group text-[15px]';
    btn.innerHTML = `<span class="font-bold mr-3 text-indigo-400 group-hover:text-indigo-600 dark:group-hover:text-indigo-300">${opt.key}.</span> <span class="font-medium text-gray-800 dark:text-gray-200">${opt.text}</span>`;
    
    btn.addEventListener('click', () => handleQuizAnswer(btn, opt, q));
    container.appendChild(btn);
  });
}

async function handleQuizAnswer(btn, option, question) {
  const container = document.getElementById('quiz-options-container');
  Array.from(container.children).forEach(child => {
    child.disabled = true;
    child.classList.add('opacity-50');
  });
  
  btn.classList.remove('opacity-50');
  
  const isCorrect = option.correct;
  if (isCorrect) {
    btn.classList.add('border-green-500', 'bg-green-50', 'dark:bg-green-900/20', 'shadow-[0_0_15px_rgba(34,197,94,0.3)]');
    btn.classList.remove('border-transparent', 'bg-gray-50', 'dark:bg-gray-700/30');
  } else {
    btn.classList.add('border-red-500', 'bg-red-50', 'dark:bg-red-900/20', 'shadow-[0_0_15px_rgba(239,68,68,0.3)]');
    btn.classList.remove('border-transparent', 'bg-gray-50', 'dark:bg-gray-700/30');
    
    const correctIdx = question.options.findIndex(o => o.correct);
    if (correctIdx >= 0) {
      container.children[correctIdx].classList.remove('opacity-50');
      container.children[correctIdx].classList.add('border-green-500', 'dark:border-green-500', 'bg-green-50', 'dark:bg-green-900/20');
      container.children[correctIdx].classList.remove('border-transparent', 'bg-gray-50', 'dark:bg-gray-700/30');
    }
  }

  const expBlock = document.getElementById('quiz-explanation-block');
  expBlock.classList.remove('hidden');
  const title = document.getElementById('quiz-feedback-title');
  const iconBox = document.getElementById('quiz-feedback-icon');
  
  if (isCorrect) {
    title.textContent = 'Awesome! Correct Answer.';
    title.className = 'text-lg font-bold text-green-700 dark:text-green-400 font-display';
    iconBox.className = 'w-10 h-10 rounded-full flex items-center justify-center bg-green-100 dark:bg-green-900/50 text-green-600 dark:text-green-400';
    iconBox.innerHTML = '<i data-lucide="check" class="w-6 h-6"></i>';
    expBlock.className = 'mt-8 p-6 rounded-2xl bg-green-50/50 dark:bg-green-900/10 border border-green-200 dark:border-green-800/50 backdrop-blur-sm relative z-10 animate-fade-in';
  } else {
    title.textContent = 'Not quite right!';
    title.className = 'text-lg font-bold text-red-700 dark:text-red-400 font-display';
    iconBox.className = 'w-10 h-10 rounded-full flex items-center justify-center bg-red-100 dark:bg-red-900/50 text-red-600 dark:text-red-400';
    iconBox.innerHTML = '<i data-lucide="x" class="w-6 h-6"></i>';
    expBlock.className = 'mt-8 p-6 rounded-2xl bg-red-50/50 dark:bg-red-900/10 border border-red-200 dark:border-red-800/50 backdrop-blur-sm relative z-10 animate-fade-in';
  }
  
  lucide.createIcons({ root: iconBox });
  document.getElementById('quiz-explanation-text').innerHTML = question.explanation + (question.source_page ? ` <span class="text-indigo-600 dark:text-indigo-400 font-bold bg-indigo-50 dark:bg-indigo-900/30 px-2 py-0.5 rounded-lg border border-indigo-100 dark:border-indigo-800/50 mx-1 shadow-sm">[p. ${question.source_page}]</span>` : '');

  document.getElementById('btn-next-quiz').classList.remove('hidden');
  
  const c_id = question.concept_id || state.quizSession.conceptId;
  if (c_id) {
    try {
      await window.api.post('/quiz/answer', { concept_id: c_id, correct: isCorrect });
    } catch(e) {
      console.error('Failed to submit answer to SM2', e);
    }
  }
}
