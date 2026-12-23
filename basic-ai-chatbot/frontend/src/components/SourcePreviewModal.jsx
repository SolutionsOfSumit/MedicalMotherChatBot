import { useEffect } from 'react';
import { createPortal } from 'react-dom';

import { getSourcePreviewUrl } from '../services/chatService.js';

export function formatPreviewLabel(preview) {
  if (preview.kind === 'pdf' && preview.page) {
    return `${preview.filename} · Page ${preview.page}`;
  }
  return preview.filename;
}

export function previewKey(preview) {
  return `${preview.kind}:${preview.filename}:${preview.page ?? 'image'}`;
}

function SourcePreviewModal({ previews, activeIndex, onClose, onSelect }) {
  const activePreview = previews[activeIndex];
  const hasMultiple = previews.length > 1;

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose();
      } else if (event.key === 'ArrowRight' && hasMultiple) {
        onSelect((activeIndex + 1) % previews.length);
      } else if (event.key === 'ArrowLeft' && hasMultiple) {
        onSelect((activeIndex - 1 + previews.length) % previews.length);
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [activeIndex, hasMultiple, onClose, onSelect, previews.length]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  if (!activePreview) {
    return null;
  }

  const showPrevious = () => {
    onSelect((activeIndex - 1 + previews.length) % previews.length);
  };

  const showNext = () => {
    onSelect((activeIndex + 1) % previews.length);
  };

  return createPortal(
    <div
      className="source-modal"
      role="dialog"
      aria-modal="true"
      aria-label={`Source preview: ${formatPreviewLabel(activePreview)}`}
      onClick={onClose}
    >
      <div className="source-modal-content" onClick={(event) => event.stopPropagation()}>
        <header className="source-modal-header">
          <div className="source-modal-heading">
            <p className="source-modal-title">{formatPreviewLabel(activePreview)}</p>
            {hasMultiple && (
              <p className="source-modal-count">
                {activeIndex + 1} of {previews.length}
              </p>
            )}
          </div>
          <button
            type="button"
            className="source-modal-close"
            onClick={onClose}
            aria-label="Close preview"
            title="Close preview"
          >
            ×
          </button>
        </header>

        <div className="source-modal-stage">
          {hasMultiple && (
            <button
              type="button"
              className="source-modal-arrow source-modal-arrow--left"
              onClick={showPrevious}
              aria-label="Previous source"
              title="Previous source"
            >
              ‹
            </button>
          )}
          <img
            className="source-modal-image"
            src={getSourcePreviewUrl(activePreview)}
            alt={`Preview of ${formatPreviewLabel(activePreview)}`}
            draggable="false"
          />
          {hasMultiple && (
            <button
              type="button"
              className="source-modal-arrow source-modal-arrow--right"
              onClick={showNext}
              aria-label="Next source"
              title="Next source"
            >
              ›
            </button>
          )}
        </div>

        {hasMultiple && (
          <div className="source-modal-thumbnails" role="tablist" aria-label="Source previews">
            {previews.map((preview, index) => (
              <button
                key={previewKey(preview)}
                type="button"
                role="tab"
                aria-selected={index === activeIndex}
                className={`source-modal-thumb${index === activeIndex ? ' is-active' : ''}`}
                onClick={() => onSelect(index)}
                aria-label={`Show ${formatPreviewLabel(preview)}`}
                title={formatPreviewLabel(preview)}
              >
                <img
                  src={getSourcePreviewUrl(preview)}
                  alt=""
                  loading="lazy"
                  draggable="false"
                />
                <span>
                  {preview.kind === 'pdf' && preview.page
                    ? `Page ${preview.page}`
                    : preview.filename}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}

export default SourcePreviewModal;
