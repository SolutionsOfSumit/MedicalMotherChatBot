import { useRef, useState } from 'react';

const MAX_MESSAGE_LENGTH = 4000;
const MAX_TEXTAREA_HEIGHT = 140;

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function ChatInput({ onSend, isLoading, isUploading }) {
  const [text, setText] = useState('');
  const [pendingFiles, setPendingFiles] = useState([]);
  const textareaRef = useRef(null);
  const fileInputRef = useRef(null);
  const isBusy = isLoading || isUploading;

  const resizeTextarea = (element) => {
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`;
  };

  const handleChange = (event) => {
    setText(event.target.value);
    resizeTextarea(event.target);
  };

  const handleFileChange = (event) => {
    const files = Array.from(event.target.files ?? []);
    event.target.value = '';

    if (files.length > 0) {
      setPendingFiles((previousFiles) => [...previousFiles, ...files]);
      textareaRef.current?.focus();
    }
  };

  const handleRemoveFile = (indexToRemove) => {
    setPendingFiles((previousFiles) =>
      previousFiles.filter((_, index) => index !== indexToRemove),
    );
  };

  const handleSubmit = (event) => {
    event.preventDefault();

    const message = text.trim();
    if ((!message && pendingFiles.length === 0) || isBusy) {
      return;
    }

    onSend(message, pendingFiles);
    setText('');
    setPendingFiles([]);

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

  const canSend = (text.trim().length > 0 || pendingFiles.length > 0) && !isBusy;

  return (
    <form className="chat-input" onSubmit={handleSubmit}>
      {pendingFiles.length > 0 && (
        <div className="attachment-list" role="list" aria-label="Attached files">
          {pendingFiles.map((file, index) => (
            <div
              className="attachment-chip"
              role="listitem"
              key={`${file.name}-${file.size}-${file.lastModified}-${index}`}
            >
              <span className="attachment-name" title={file.name}>
                <span aria-hidden="true">📎</span> {file.name}
              </span>
              <span className="attachment-size">{formatFileSize(file.size)}</span>
              <button
                type="button"
                className="attachment-remove"
                onClick={() => handleRemoveFile(index)}
                disabled={isBusy}
                aria-label={`Remove ${file.name}`}
                title="Remove file"
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="chat-input-row">
        <input
          ref={fileInputRef}
          type="file"
          className="attachment-input"
          multiple
          tabIndex={-1}
          aria-hidden="true"
          onChange={handleFileChange}
        />
        <button
          type="button"
          className="attach-button"
          onClick={() => fileInputRef.current?.click()}
          disabled={isBusy}
          aria-label={isUploading ? 'Uploading files' : 'Attach files'}
          aria-busy={isUploading}
          title={isUploading ? 'Uploading files...' : 'Attach files'}
        >
          <span aria-hidden="true">{isUploading ? '⏳' : '📎'}</span>
        </button>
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
          enterKeyHint="send"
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
