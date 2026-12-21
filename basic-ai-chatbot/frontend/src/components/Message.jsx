function Message({ message }) {
  const isUser = message.sender === 'user';
  const rowClass = isUser ? 'message-row--user' : 'message-row--assistant';
  const bubbleClass = isUser ? 'message-bubble--user' : 'message-bubble--assistant';
  const errorClass = message.isError ? ' message-bubble--error' : '';

  return (
    <div className={`message-row ${rowClass}`}>
      <div
        className={`message-bubble ${bubbleClass}${errorClass}`}
        role={message.isError ? 'alert' : undefined}
      >
        {message.text}
      </div>
    </div>
  );
}

export default Message;
