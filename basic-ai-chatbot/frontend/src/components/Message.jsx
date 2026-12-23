import { useState } from 'react';

import { getSourcePreviewUrl } from '../services/chatService.js';
import InlineSourcePreview from './InlineSourcePreview.jsx';
import SourcePreviewModal, {
  formatPreviewLabel,
  previewKey,
} from './SourcePreviewModal.jsx';

function Message({ message }) {
  const [activePreviewIndex, setActivePreviewIndex] = useState(null);
  const isUser = message.sender === 'user';
  const rowClass = isUser ? 'message-row--user' : 'message-row--assistant';
  const bubbleClass = isUser ? 'message-bubble--user' : 'message-bubble--assistant';
  const errorClass = message.isError ? ' message-bubble--error' : '';
  const showSources =
    !isUser && !message.isError && Array.isArray(message.sources);
  const sources = showSources ? message.sources : [];
  const sourcePreviews =
    showSources && Array.isArray(message.sourcePreviews)
      ? message.sourcePreviews
      : [];

  const openSourcePreview = (sourceFilename) => {
    const index = sourcePreviews.findIndex(
      (preview) => preview.filename === sourceFilename,
    );
    if (index !== -1) {
      setActivePreviewIndex(index);
    }
  };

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

  const sourceLabel = sources.length === 1 ? 'Source' : 'Sources';

  return (
    <div className={`message-row ${rowClass}`}>
      <div className="message-stack">
        {sources.length === 0 ? (
          <p className="message-source">Source: General response (no document source)</p>
        ) : (
          <p className="message-source">
            <span>
              {sourceLabel}:{' '}
            </span>
            {sources.map((source, index) => {
              const canPreview = sourcePreviews.some(
                (preview) => preview.filename === source,
              );
              return (
                <span key={source}>
                  {index > 0 ? ', ' : ''}
                  {canPreview ? (
                    <button
                      type="button"
                      className="source-link"
                      onClick={() => openSourcePreview(source)}
                      title={`Open source preview for ${source}`}
                    >
                      {source}
                    </button>
                  ) : (
                    source
                  )}
                </span>
              );
            })}
          </p>
        )}

        {bubble}

        {message.showInlineSource && sourcePreviews.length > 0 ? (
          <InlineSourcePreview previews={sourcePreviews} />
        ) : (
          sourcePreviews.length > 0 && (
            <div className="source-preview-grid" aria-label="Source previews">
              {sourcePreviews.map((preview, index) => (
                <button
                  key={previewKey(preview)}
                  type="button"
                  className="source-preview-card"
                  onClick={() => setActivePreviewIndex(index)}
                  aria-label={`Open maximized preview of ${formatPreviewLabel(preview)}`}
                  title="Click to maximize preview"
                >
                  <span className="source-preview-thumb-wrap">
                    <img
                      className="source-preview-thumb"
                      src={getSourcePreviewUrl(preview)}
                      alt={`Preview of ${formatPreviewLabel(preview)}`}
                      loading="lazy"
                      draggable="false"
                    />
                  </span>
                  <span className="source-preview-caption">
                    {preview.kind === 'pdf' && preview.page
                      ? `${preview.filename} · Page ${preview.page}`
                      : preview.filename}
                  </span>
                </button>
              ))}
            </div>
          )
        )}
      </div>

      {activePreviewIndex !== null && sourcePreviews[activePreviewIndex] && (
        <SourcePreviewModal
          previews={sourcePreviews}
          activeIndex={activePreviewIndex}
          onClose={() => setActivePreviewIndex(null)}
          onSelect={setActivePreviewIndex}
        />
      )}
    </div>
  );
}

export default Message;
