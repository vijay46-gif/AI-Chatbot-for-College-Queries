document.addEventListener('DOMContentLoaded', function() {
  const userInput = document.getElementById('user-input');
  const sendButton = document.getElementById('send-button');
  const messagesEl = document.getElementById('messages');
  const typingEl = document.getElementById('typing');
  const composerForm = document.getElementById('composer-form');
  const themeToggle = document.getElementById('theme-toggle');
  const newChatBtn = document.getElementById('new-chat');

  function formatTime() {
    const d = new Date();
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  function addMessage(messageHtmlOrText, { isUser = false, isHtml = false } = {}) {
    const row = document.createElement('div');
    row.className = `msg-row ${isUser ? 'user' : 'bot'}`;

    const bubble = document.createElement('div');
    bubble.className = 'msg-bubble';

    if (isHtml) {
      bubble.innerHTML = messageHtmlOrText;
    } else {
      bubble.textContent = messageHtmlOrText;
    }

    const meta = document.createElement('div');
    meta.className = 'msg-meta';
    meta.textContent = formatTime();

    bubble.appendChild(meta);
    row.appendChild(bubble);
    messagesEl.appendChild(row);

    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function setTyping(visible) {
    typingEl.style.display = visible ? 'block' : 'none';
  }

  async function sendMessage(message) {
    const text = (message || '').trim();
    if (!text) return;

    addMessage(text, { isUser: true });
    userInput.value = '';

    sendButton.disabled = true;
    setTyping(true);

    try {
      const response = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text })
      });

      const data = await response.json();

      // backend may return HTML (links). Preserve it.
      const safeHtml = (data.response || '').toString().replace(/\n/g, '<br>');
      addMessage(safeHtml, { isHtml: true });
    } catch (err) {
      console.error('Error:', err);
      addMessage('Sorry, there was an error processing your request.', { isUser: false });
    } finally {
      setTyping(false);
      sendButton.disabled = false;
    }
  }

  function showWelcomeOnce() {
    if (window.__welcomeShown) return;
    window.__welcomeShown = true;

    const welcome =
      "Welcome to Rao bahadur Y Mahabaleshwarappa Engineering College Ballari(RYMEC) on nextline we represents AI ChatBot for College related-Queries";

    addMessage(welcome.replace(/\n/g, '<br>'), { isHtml: true, isUser: false });
  }

  // Show welcome immediately when user lands on the website
  showWelcomeOnce();

  composerForm.addEventListener('submit', function(e) {
    e.preventDefault();
    sendMessage(userInput.value);
  });

  userInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage(userInput.value);
    }
  });



  if (themeToggle) {
    themeToggle.addEventListener('click', () => {
      document.body.classList.toggle('light');
    });
  }

  if (newChatBtn) {
    newChatBtn.addEventListener('click', () => {
      messagesEl.innerHTML = '';
      // Note: chat history sidebar is UI-only for now.
    });
  }
});

