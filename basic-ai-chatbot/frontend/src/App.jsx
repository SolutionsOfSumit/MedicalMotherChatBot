import { useEffect, useState } from 'react';

import ChatInput from './components/ChatInput.jsx';
import ChatWindow from './components/ChatWindow.jsx';
import { sendMessage } from './services/chatService.js';

import './App.css';

let nextMessageId = 0;

function getInitialTheme() {
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function createMessage(sender, text, isError = false) {
  nextMessageId += 1;
  return {
    id: nextMessageId,
    sender,
    text,
    isError,
  };
}

function App() {
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [inputKey, setInputKey] = useState(0);
  const [theme, setTheme] = useState(getInitialTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const handleToggleTheme = () => {
    setTheme((previousTheme) => (previousTheme === 'dark' ? 'light' : 'dark'));
  };

  const handleSendMessage = async (text) => {
    if (isLoading) {
      return;
    }

    setMessages((previousMessages) => [...previousMessages, createMessage('user', text)]);
    setIsLoading(true);

    try {
      const reply = await sendMessage(text);
      setMessages((previousMessages) => [...previousMessages, createMessage('assistant', reply)]);
    } catch (error) {
      const errorText =
        error instanceof Error
          ? error.message
          : 'Something went wrong while getting a response. Please try again.';
      setMessages((previousMessages) => [
        ...previousMessages,
        createMessage('assistant', errorText, true),
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleNewChat = () => {
    setMessages([]);
    setInputKey((previousKey) => previousKey + 1);
  };

  const handleClearConversation = () => {
    setMessages([]);
  };

  return (
    <div className="app">
      <div className="chat-shell">
        <header className="chat-header">
          <div className="chat-brand">
            <span className="brand-mark" aria-hidden="true">
              M
            </span>
            <div>
              <h1>MotherGPT</h1>
              <p>Basic AI Chatbot</p>
            </div>
          </div>

          <div className="chat-actions">
            <button
              type="button"
              className="button button--secondary theme-toggle"
              onClick={handleToggleTheme}
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              <span aria-hidden="true">{theme === 'dark' ? '☀️' : '🌙'}</span>
            </button>
            <button
              type="button"
              className="button button--primary"
              onClick={handleNewChat}
              disabled={isLoading}
            >
              New Chat
            </button>
            <button
              type="button"
              className="button button--secondary"
              onClick={handleClearConversation}
              disabled={isLoading || messages.length === 0}
            >
              Clear conversation
            </button>
          </div>
        </header>

        <ChatWindow messages={messages} isLoading={isLoading} />

        <footer className="chat-footer">
          <ChatInput key={inputKey} onSend={handleSendMessage} isLoading={isLoading} />
        </footer>
      </div>
    </div>
  );
}

export default App;
