import { useEffect, useState } from 'react';

import {
  deleteLibraryDocument,
  listLibraryDocuments,
} from '../services/chatService.js';
import ExtractionReviewModal from './ExtractionReviewModal.jsx';
import LibraryDocumentModal from './LibraryDocumentModal.jsx';

const COLLAPSED_DOCUMENT_LIMIT = 2;

const EXTRACTION_STATUS_LABELS = {
  needs_review: 'Needs review',
  ready: 'Extracted',
  verified: 'Verified',
};

function getExtractionStatusLabel(status) {
  return EXTRACTION_STATUS_LABELS[status] || null;
}

function getUncertainPagesFromRecord(record) {
  if (!record || record.kind !== 'pdf') {
    return [];
  }
  return Array.from(
    new Set(
      record.pages
        .filter(
          (page) =>
            Number.isInteger(page.page) &&
            page.page > 0 &&
            !page.verified &&
            (page.needsReview ||
              (page.uncertainSegments &&
                page.uncertainSegments.length > 0)),
        )
        .map((page) => page.page),
    ),
  ).sort((first, second) => first - second);
}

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

function getDocumentIcon(doc) {
  if (doc.kind === 'pdf') {
    return '📄';
  }
  if (doc.kind === 'image') {
    return '🖼️';
  }
  return '📎';
}

function LibraryView() {
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [showAllDocuments, setShowAllDocuments] = useState(false);
  const [activeDocument, setActiveDocument] = useState(null);
  const [confirmingFilename, setConfirmingFilename] = useState(null);
  const [deletingFilename, setDeletingFilename] = useState(null);
  const [deleteError, setDeleteError] = useState(null);
  const [reviewDocument, setReviewDocument] = useState(null);

  useEffect(() => {
    let cancelled = false;

    const loadDocuments = async () => {
      setIsLoading(true);
      setError(null);
      setDeleteError(null);
      setConfirmingFilename(null);
      try {
        const loadedDocuments = await listLibraryDocuments();
        if (!cancelled) {
          setDocuments(loadedDocuments);
          setShowAllDocuments(false);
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

  const hiddenDocumentCount = Math.max(
    documents.length - COLLAPSED_DOCUMENT_LIMIT,
    0,
  );
  const visibleDocuments = showAllDocuments
    ? documents
    : documents.slice(0, COLLAPSED_DOCUMENT_LIMIT);

  const handleDeleteDocument = async (doc) => {
    if (deletingFilename) {
      return;
    }

    setDeletingFilename(doc.filename);
    setDeleteError(null);
    try {
      await deleteLibraryDocument(doc.filename);
      setDocuments((previousDocuments) =>
        previousDocuments.filter((item) => item.filename !== doc.filename),
      );
      setConfirmingFilename(null);
      if (activeDocument?.filename === doc.filename) {
        setActiveDocument(null);
      }
      if (reviewDocument?.filename === doc.filename) {
        setReviewDocument(null);
      }
    } catch (deleteFailure) {
      setDeleteError(
        deleteFailure instanceof Error
          ? deleteFailure.message
          : 'Could not delete the document. Please try again.',
      );
      setConfirmingFilename(null);
    } finally {
      setDeletingFilename(null);
    }
  };

  const handleExtractionUpdated = (record) => {
    setDocuments((previousDocuments) =>
      previousDocuments.map((item) =>
        item.filename === record.filename
          ? {
              ...item,
              extractionStatus: record.status,
              uncertainPages: getUncertainPagesFromRecord(record),
            }
          : item,
      ),
    );
  };

  return (
    <main className="library-view" aria-label="Document library">
      <div className="library-header">
        <div>
          <h2>Library</h2>
          <p>
            All uploaded documents. Click a document to open it, review or
            verify its extracted text, or delete it from the library and RAG
            index.
          </p>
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
        <div className="library-list-section">
          {deleteError && (
            <div className="library-error library-error--inline" role="alert">
              <p>{deleteError}</p>
              <button
                type="button"
                className="button button--secondary"
                onClick={() => setDeleteError(null)}
              >
                Dismiss
              </button>
            </div>
          )}

          <ul
            id="library-document-list"
            className="library-list"
            aria-label="Uploaded documents"
          >
            {visibleDocuments.map((doc) => {
              const canPreview = isPreviewable(doc);
              const isConfirming = confirmingFilename === doc.filename;
              const isDeleting = deletingFilename === doc.filename;
              const statusLabel = getExtractionStatusLabel(doc.extractionStatus);
              const hasUncertainPages = doc.uncertainPages.length > 0;

              return (
                <li className="library-list-item" key={doc.filename}>
                  <button
                    type="button"
                    className="library-list-button"
                    onClick={() => setActiveDocument(doc)}
                    disabled={!canPreview || isDeleting}
                    aria-label={
                      canPreview
                        ? `Open document: ${doc.filename}`
                        : `${doc.filename} cannot be opened`
                    }
                    title={canPreview ? 'Open document' : 'Document preview unavailable'}
                  >
                    <span className="library-list-icon" aria-hidden="true">
                      {getDocumentIcon(doc)}
                    </span>
                    <span className="library-list-info">
                      <span className="library-list-name">{doc.filename}</span>
                      <span className="library-list-meta">
                        {canPreview ? getDocumentMeta(doc) : 'No preview available'}
                      </span>
                      {(statusLabel || hasUncertainPages) && (
                        <span className="library-list-extraction">
                          {statusLabel && (
                            <span
                              className={`extraction-badge extraction-badge--status-${doc.extractionStatus}`}
                            >
                              {statusLabel}
                            </span>
                          )}
                          {hasUncertainPages && (
                            <span className="library-list-uncertain">
                              Check{' '}
                              {doc.uncertainPages.length === 1
                                ? 'page'
                                : 'pages'}{' '}
                              {doc.uncertainPages.join(', ')}
                            </span>
                          )}
                        </span>
                      )}
                    </span>
                    {canPreview && (
                      <span className="library-list-chevron" aria-hidden="true">
                        ›
                      </span>
                    )}
                  </button>

                  <div className="library-row-actions">
                    {canPreview && (
                      <button
                        type="button"
                        className="button button--secondary library-list-action"
                        onClick={() => setReviewDocument(doc)}
                        disabled={isDeleting}
                        aria-label={`Review extracted text: ${doc.filename}`}
                        title={`Review extracted text for ${doc.filename}`}
                      >
                        Review text
                      </button>
                    )}
                    <div className="library-delete-actions">
                      {isConfirming ? (
                        <>
                          <button
                            type="button"
                            className="button button--danger library-list-delete"
                            onClick={() => handleDeleteDocument(doc)}
                            disabled={deletingFilename !== null}
                            aria-label={`Confirm delete document: ${doc.filename}`}
                          >
                            {isDeleting ? 'Deleting...' : 'Confirm delete'}
                          </button>
                          <button
                            type="button"
                            className="button button--secondary library-list-delete"
                            onClick={() => setConfirmingFilename(null)}
                            disabled={deletingFilename !== null}
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="button button--danger library-list-delete"
                          onClick={() => {
                            setDeleteError(null);
                            setConfirmingFilename(doc.filename);
                          }}
                          disabled={deletingFilename !== null}
                          aria-label={`Delete document: ${doc.filename}`}
                          title={`Delete ${doc.filename}`}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>

          {hiddenDocumentCount > 0 && (
            <button
              type="button"
              className="button button--secondary library-toggle"
              onClick={() => setShowAllDocuments((shown) => !shown)}
              aria-expanded={showAllDocuments}
              aria-controls="library-document-list"
            >
              {showAllDocuments
                ? 'Show fewer documents'
                : `Show ${hiddenDocumentCount} more ${
                    hiddenDocumentCount === 1 ? 'document' : 'documents'
                  }`}
            </button>
          )}
        </div>
      )}

      {activeDocument && (
        <LibraryDocumentModal
          file={activeDocument}
          onClose={() => setActiveDocument(null)}
        />
      )}

      {reviewDocument && (
        <ExtractionReviewModal
          file={reviewDocument}
          onClose={() => setReviewDocument(null)}
          onUpdated={handleExtractionUpdated}
        />
      )}
    </main>
  );
}

export default LibraryView;
