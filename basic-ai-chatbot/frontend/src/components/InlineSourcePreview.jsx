import { useState } from 'react';

import { getSourceFileUrl, getSourcePreviewUrl } from '../services/chatService.js';
import SourcePreviewModal, {
  formatPreviewLabel,
  previewKey,
} from './SourcePreviewModal.jsx';

function InlineSourcePreview({ previews }) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [isModalOpen, setIsModalOpen] = useState(false);

  if (!Array.isArray(previews) || previews.length === 0) {
    return null;
  }

  const safeIndex = Math.min(activeIndex, previews.length - 1);
  const activePreview = previews[safeIndex];
  const hasMultiple = previews.length > 1;

  const showPrevious = () => {
    setActiveIndex((safeIndex - 1 + previews.length) % previews.length);
  };

  const showNext = () => {
    setActiveIndex((safeIndex + 1) % previews.length);
  };

  return (
    <section className="inline-source" aria-label="Source preview">
      <header className="inline-source-header">
        <div className="inline-source-heading">
          <p className="inline-source-title">{formatPreviewLabel(activePreview)}</p>
          {hasMultiple && (
            <p className="inline-source-count">
              {safeIndex + 1} of {previews.length}
            </p>
          )}
        </div>
        <div className="inline-source-actions">
          <a
            className="inline-source-link"
            href={
              activePreview.kind === 'pdf'
                ? getSourceFileUrl(activePreview)
                : getSourcePreviewUrl(activePreview)
            }
            target="_blank"
            rel="noreferrer"
          >
            {activePreview.kind === 'pdf' ? 'Open PDF' : 'Open image'}
          </a>
          <button
            type="button"
            className="inline-source-maximize"
            onClick={() => setIsModalOpen(true)}
            aria-label={`Maximize preview of ${formatPreviewLabel(activePreview)}`}
            title="Maximize preview"
          >
            Maximize
          </button>
        </div>
      </header>

      <div className="inline-source-stage">
        {hasMultiple && (
          <button
            type="button"
            className="inline-source-arrow inline-source-arrow--left"
            onClick={showPrevious}
            aria-label="Previous source"
            title="Previous source"
          >
            ‹
          </button>
        )}

        {activePreview.kind === 'pdf' ? (
          <iframe
            key={previewKey(activePreview)}
            className="inline-source-pdf"
            src={getSourceFileUrl(activePreview)}
            title={`PDF source: ${formatPreviewLabel(activePreview)}`}
          />
        ) : (
          <button
            type="button"
            className="inline-source-image-button"
            onClick={() => setIsModalOpen(true)}
            aria-label={`Maximize preview of ${formatPreviewLabel(activePreview)}`}
            title="Click to maximize"
          >
            <img
              className="inline-source-image"
              src={getSourcePreviewUrl(activePreview)}
              alt={`Source image: ${formatPreviewLabel(activePreview)}`}
              draggable="false"
            />
          </button>
        )}

        {hasMultiple && (
          <button
            type="button"
            className="inline-source-arrow inline-source-arrow--right"
            onClick={showNext}
            aria-label="Next source"
            title="Next source"
          >
            ›
          </button>
        )}
      </div>

      {hasMultiple && (
        <div
          className="inline-source-thumbnails"
          role="tablist"
          aria-label="Source previews"
        >
          {previews.map((preview, index) => (
            <button
              key={previewKey(preview)}
              type="button"
              role="tab"
              aria-selected={index === safeIndex}
              className={`inline-source-thumb${index === safeIndex ? ' is-active' : ''}`}
              onClick={() => setActiveIndex(index)}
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

      {isModalOpen && (
        <SourcePreviewModal
          previews={previews}
          activeIndex={safeIndex}
          onClose={() => setIsModalOpen(false)}
          onSelect={setActiveIndex}
        />
      )}
    </section>
  );
}

export default InlineSourcePreview;
