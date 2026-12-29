import { useState } from 'react';

import LibraryDocumentModal from './LibraryDocumentModal.jsx';

function buildSourceItems(sources, sourcePreviews) {
  const items = [];
  const seen = new Set();

  const addItem = (item) => {
    if (!item || typeof item !== 'object') {
      return;
    }
    const filename =
      typeof item.filename === 'string' ? item.filename.trim() : '';
    if (!filename) {
      return;
    }
    const kind =
      item.kind === 'image'
        ? 'image'
        : item.kind === 'pdf'
          ? 'pdf'
          : 'file';
    let page = null;
    if (kind === 'pdf') {
      const parsedPage = Number(item.page);
      page = Number.isInteger(parsedPage) && parsedPage > 0 ? parsedPage : 1;
    }
    const key = `${kind}:${filename}:${page ?? ''}`;
    if (seen.has(key)) {
      return;
    }
    seen.add(key);
    items.push({ filename, kind, page });
  };

  if (Array.isArray(sourcePreviews)) {
    for (const preview of sourcePreviews) {
      addItem(preview);
    }
  }

  const previewedFilenames = new Set(items.map((item) => item.filename));
  for (const source of sources) {
    if (typeof source !== 'string') {
      continue;
    }
    const filename = source.trim();
    if (!filename || previewedFilenames.has(filename)) {
      continue;
    }
    addItem({ filename, kind: 'file', page: null });
  }

  return items;
}

function Message({ message }) {
  const [activeSource, setActiveSource] = useState(null);
  const isUser = message.sender === 'user';
  const rowClass = isUser ? 'message-row--user' : 'message-row--assistant';
  const bubbleClass = isUser ? 'message-bubble--user' : 'message-bubble--assistant';
  const errorClass = message.isError ? ' message-bubble--error' : '';
  const showSources =
    !isUser && !message.isError && Array.isArray(message.sources);
  const sourceItems = showSources
    ? buildSourceItems(message.sources, message.sourcePreviews)
    : [];
  const warnings =
    !isUser && !message.isError && Array.isArray(message.warnings)
      ? message.warnings.filter(
          (warning) => typeof warning === 'string' && warning.trim(),
        )
      : [];

  const bubble = (
    <div
      className={`message-bubble ${bubbleClass}${errorClass}`}
      role={message.isError ? 'alert' : undefined}
    >
      {message.text}
    </div>
  );

  if (!showSources) {
    return <div className={`message-row ${rowClass}`}>{bubble}</div>;
  }

  return (
    <div className={`message-row ${rowClass}`}>
      <div className="message-stack">
        {bubble}

        {sourceItems.length === 0 ? (
          <p className="message-source">
            Source: General response (no document source)
          </p>
        ) : (
          <div
            className="message-sources"
            aria-label={sourceItems.length === 1 ? 'Source' : 'Sources'}
          >
            <p className="message-sources-label">
              {sourceItems.length === 1 ? 'Source' : 'Sources'}
            </p>
            <ul className="message-source-list">
              {sourceItems.map((item) => {
                const canOpen = item.kind === 'pdf' || item.kind === 'image';
                const pageLabel =
                  item.kind === 'pdf' && item.page ? `Page ${item.page}` : null;
                const key = `${item.kind}:${item.filename}:${item.page ?? ''}`;

                return (
                  <li className="message-source-list-item" key={key}>
                    {canOpen ? (
                      <button
                        type="button"
                        className="message-source-button"
                        onClick={() => setActiveSource(item)}
                        title={`Open ${item.filename}${
                          pageLabel ? ` at ${pageLabel.toLowerCase()}` : ''
                        }`}
                      >
                        <span className="message-source-name">
                          {item.filename}
                        </span>
                        {pageLabel && (
                          <span className="message-source-page">
                            {pageLabel}
                          </span>
                        )}
                        <span
                          className="message-source-chevron"
                          aria-hidden="true"
                        >
                          ›
                        </span>
                      </button>
                    ) : (
                      <span className="message-source-fallback">
                        <span className="message-source-name">
                          {item.filename}
                        </span>
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {warnings.length > 0 && (
          <div
            className="message-warnings"
            role="alert"
            aria-label="Unverified extraction warnings"
          >
            <p className="message-warnings-label">
              Verify before relying on this answer
            </p>
            <ul className="message-warnings-list">
              {warnings.map((warning, index) => (
                <li key={`${index}-${warning}`}>{warning}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {activeSource && (
        <LibraryDocumentModal
          file={activeSource}
          onClose={() => setActiveSource(null)}
        />
      )}
    </div>
  );
}

export default Message;
