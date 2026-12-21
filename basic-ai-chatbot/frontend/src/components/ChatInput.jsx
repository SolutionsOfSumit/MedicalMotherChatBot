import { useRef, useState } from 'react';

const MAX_MESSAGE_LENGTH = 4000;
const MAX_TEXTAREA_HEIGHT = 140;

function ChatInput({ onSend, isLoading }) {
  const [text, setText] = useState('');
  const textareaRef = useRef(null);

  const resizeTextarea = (element) => {
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`;
  };

  const handleChange = (event) => {
    setText(event.target.value);
    resizeTextarea(event.target);
  };

  const handleSubmit = (event) => {
    event.preventDefault();

    const message = text.trim();
    if (!message || isLoading) {
      return;
    }

    onSend(message);
    setText('');

    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.focus();
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      handleSubmit(event);
    }
  };

  const canSend = text.trim().length > 0 && !isLoading;

  return (
    <form className="chat-input" onSubmit={handleSubmit}>
      <div className="chat-input-row">
        <textarea
          ref={textareaRef}
          className="chat-textarea"
          value={text}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          placeholder="Ask me anything..."
          rows={1}
          maxLength={MAX_MESSAGE_LENGTH}
          aria-label="Message"
          autoFocus
        />
        <button type="submit" className="send-button" disabled={!canSend}>
          Send
        </button>
      </div>
      <p className="chat-input-hint">Press Enter to send &middot; Shift + Enter for a new line</p>
    </form>
  );
}

export default ChatInput;
