import { useEffect, useState } from 'react';

import {
  getSourcePreviewUrl,
  listLibraryDocuments,
} from '../services/chatService.js';
import LibraryDocumentModal from './LibraryDocumentModal.jsx';

function formatFileSize(bytes) {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function isPreviewable(doc) {
  return doc.kind === 'image' || (doc.kind === 'pdf' && Boolean(doc.pageCount));
}

function getDocumentThumbnailUrl(doc) {
  if (doc.kind === 'pdf') {
    return getSourcePreviewUrl({ filename: doc.filename, kind: 'pdf', page: 1 });
  }
  return getSourcePreviewUrl({ filename: doc.filename, kind: 'image', page: null });
}

function getDocumentMeta(doc) {
  const typeLabel =
    doc.kind === 'pdf'
      ? doc.pageCount
        ? `PDF · ${doc.pageCount} ${doc.pageCount === 1 ? 'page' : 'pages'}`
        : 'PDF · unreadable'
      : doc.kind === 'image'
        ? 'Image'
        : 'File';
  return `${typeLabel} · ${formatFileSize(doc.sizeBytes)}`;
}

function LibraryView() {
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [activeDocument, setActiveDocument] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const loadDocuments = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const loadedDocuments = await listLibraryDocuments();
        if (!cancelled) {
          setDocuments(loadedDocuments);
        }
      } catch (loadError) {
        if (!cancelled) {
          setDocuments([]);
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Could not load the document library. Please try again.',
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    loadDocuments();
    return () => {
      cancelled = true;
    };
  }, [refreshToken]);

  return (
    <main className="library-view" aria-label="Document library">
      <div className="library-header">
        <div>
          <h2>Library</h2>
          <p>All uploaded documents. Click a preview to view the full document.</p>
        </div>
        <div className="library-header-actions">
          <span className="library-count">
            {documents.length} {documents.length === 1 ? 'document' : 'documents'}
          </span>
          <button
            type="button"
            className="button button--secondary"
            onClick={() => setRefreshToken((token) => token + 1)}
            disabled={isLoading}
          >
            {isLoading ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>
      </div>

      {isLoading ? (
        <p className="library-status" role="status">
          Loading documents...
        </p>
      ) : error ? (
        <div className="library-error" role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="button button--secondary"
            onClick={() => setRefreshToken((token) => token + 1)}
          >
            Try again
          </button>
        </div>
      ) : documents.length === 0 ? (
        <div className="library-empty">
          <span className="library-empty-icon" aria-hidden="true">
            📂
          </span>
          <h3>No documents yet</h3>
          <p>Upload a PDF or image in the Chat tab and it will appear here.</p>
        </div>
      ) : (
        <div className="library-grid">
          {documents.map((doc) => {
            const canPreview = isPreviewable(doc);

            return (
              <button
                key={doc.filename}
                type="button"
                className="library-card"
                onClick={() => setActiveDocument(doc)}
                disabled={!canPreview}
                aria-label={
                  canPreview
                    ? `View full document: ${doc.filename}`
                    : `${doc.filename} preview unavailable`
                }
                title={canPreview ? 'Click to view full document' : 'Preview unavailable'}
              >
                <span className="library-card-thumb">
                  {canPreview ? (
                    <img
                      src={getDocumentThumbnailUrl(doc)}
                      alt=""
                      loading="lazy"
                      draggable="false"
                    />
                  ) : (
                    <span className="library-card-file-icon" aria-hidden="true">
                      📄
                    </span>
                  )}
                </span>
                <span className="library-card-info">
                  <span className="library-card-name">{doc.filename}</span>
                  <span className="library-card-meta">
                    {canPreview ? getDocumentMeta(doc) : 'No preview available'}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      )}

      {activeDocument && (
        <LibraryDocumentModal
          file={activeDocument}
          onClose={() => setActiveDocument(null)}
        />
      )}
    </main>
  );
}

export default LibraryView;
