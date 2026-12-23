function formatSources(sources) {
  if (sources.length === 0) {
    return 'Source: General response (no document source)';
  }
  const label = sources.length === 1 ? 'Source' : 'Sources';
  return `${label}: ${sources.join(', ')}`;
}

function Message({ message }) {
  const isUser = message.sender === 'user';
  const rowClass = isUser ? 'message-row--user' : 'message-row--assistant';
  const bubbleClass = isUser ? 'message-bubble--user' : 'message-bubble--assistant';
  const errorClass = message.isError ? ' message-bubble--error' : '';
  const showSources =
    !isUser && !message.isError && Array.isArray(message.sources);

  const bubble = (
    <div
      className={`message-bubble ${bubbleClass}${errorClass}`}
      role={message.isError ? 'alert' : undefined}
    >
      {message.text}
    </div>
  );

  return (
    <div className={`message-row ${rowClass}`}>
      {showSources ? (
        <div className="message-stack">
          <p className="message-source">{formatSources(message.sources)}</p>
          {bubble}
        </div>
      ) : (
        bubble
      )}
    </div>
  );
}

export default Message;
