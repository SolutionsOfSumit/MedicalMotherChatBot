import { useEffect, useRef } from 'react';

import Message from './Message.jsx';

function ChatWindow({ messages, isLoading }) {
  const bottomRef = useRef(null);
  const hasMessages = messages.length > 0;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' });
  }, [messages, isLoading]);

  return (
    <main className="chat-window" aria-label="Conversation">
      {!hasMessages && !isLoading ? (
        <div className="empty-state">
          <span className="empty-state-icon" aria-hidden="true">
            💬
          </span>
          <h2>How can I help you today?</h2>
          <p>Ask a question below and I&apos;ll do my best to answer it.</p>
        </div>
      ) : (
        <div className="message-list" aria-live="polite">
          {messages.map((message) => (
            <Message key={message.id} message={message} />
          ))}

          {isLoading && (
            <div className="message-row message-row--assistant">
              <div
                className="message-bubble message-bubble--assistant typing-indicator"
                role="status"
                aria-label="AI is thinking"
              >
                <span className="typing-dot" />
                <span className="typing-dot" />
                <span className="typing-dot" />
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      )}
    </main>
  );
}

export default ChatWindow;
