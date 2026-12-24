import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';

import { getSourceFileUrl, getSourcePreviewUrl } from '../services/chatService.js';

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDocumentMeta(file) {
  const typeLabel =
    file.kind === 'pdf'
      ? file.pageCount
        ? `PDF · ${file.pageCount} ${file.pageCount === 1 ? 'page' : 'pages'}`
        : 'PDF · unreadable'
      : file.kind === 'image'
        ? 'Image'
        : 'File';
  return `${typeLabel} · ${formatFileSize(file.sizeBytes)}`;
}

function getOpenUrl(file) {
  if (file.kind === 'pdf') {
    return getSourceFileUrl({ filename: file.filename, kind: 'pdf', page: 1 });
  }
  return getSourcePreviewUrl({
    filename: file.filename,
    kind: 'image',
    page: null,
  });
}

function LibraryDocumentModal({ file, onClose }) {
  const closeButtonRef = useRef(null);

  useEffect(() => {
    closeButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  return createPortal(
    <div
      className="library-document-modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby="library-document-title"
      onClick={onClose}
    >
      <div
        className="library-document-content"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="library-document-header">
          <div className="library-document-heading">
            <h2 id="library-document-title" className="library-document-title">
              {file.filename}
            </h2>
            <p className="library-document-meta">{formatDocumentMeta(file)}</p>
          </div>
          <div className="library-document-actions">
            <a
              className="library-document-open"
              href={getOpenUrl(file)}
              target="_blank"
              rel="noreferrer"
            >
              {file.kind === 'pdf' ? 'Open PDF in new tab' : 'Open image in new tab'}
            </a>
            <button
              ref={closeButtonRef}
              type="button"
              className="library-document-close"
              onClick={onClose}
              aria-label="Close document"
              title="Close document"
            >
              ×
            </button>
          </div>
        </header>

        <div className="library-document-stage">
          {file.kind === 'pdf' ? (
            <iframe
              className="library-document-pdf"
              src={getSourceFileUrl({
                filename: file.filename,
                kind: 'pdf',
                page: 1,
              })}
              title={`Full document: ${file.filename}`}
            />
          ) : (
            <img
              className="library-document-image"
              src={getSourcePreviewUrl({
                filename: file.filename,
                kind: 'image',
                page: null,
              })}
              alt={`Full document: ${file.filename}`}
              draggable="false"
            />
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default LibraryDocumentModal;
