import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

import {
  getDocumentExtraction,
  updateDocumentExtraction,
} from '../services/chatService.js';

const METHOD_LABELS = {
  digital: 'Digital text',
  vision: 'Gemini Vision',
  ocr: 'OCR fallback',
};

const STATUS_LABELS = {
  needs_review: 'Needs review',
  ready: 'Extracted',
  verified: 'Verified',
};

function getMethodLabel(method) {
  return METHOD_LABELS[method] || 'Extraction';
}

function getStatusLabel(status) {
  return STATUS_LABELS[status] || 'Extracted';
}

function buildDrafts(record) {
  return record.pages.map((page) => ({
    key: `${page.page ?? 'image'}`,
    page: page.page,
    method: page.method,
    text: page.text,
    originalText: page.text,
    verified: page.verified,
    originalVerified: page.verified,
    handwritten: page.handwritten,
    uncertainSegments: page.uncertainSegments,
    corrections: page.corrections,
    rejectedCorrections: page.rejectedCorrections,
    needsReview: page.needsReview,
    extractionError: page.extractionError,
    truncated: page.truncated,
  }));
}

function isDraftDirty(draft) {
  return draft.text !== draft.originalText || draft.verified !== draft.originalVerified;
}

function getPageLabel(draft) {
  return draft.page ? `Page ${draft.page}` : 'Image';
}

function ExtractionReviewModal({ file, onClose, onUpdated }) {
  const closeButtonRef = useRef(null);
  const [record, setRecord] = useState(null);
  const [drafts, setDrafts] = useState([]);
  const [loadState, setLoadState] = useState('loading');
  const [loadError, setLoadError] = useState(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [isSaving, setIsSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [successMessage, setSuccessMessage] = useState(null);

  useEffect(() => {
    closeButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadExtraction = async () => {
      setLoadState('loading');
      setLoadError(null);
      setSaveError(null);
      setSuccessMessage(null);
      try {
        const loaded = await getDocumentExtraction(file.filename);
        if (cancelled) {
          return;
        }
        setRecord(loaded);
        setDrafts(buildDrafts(loaded));
        setLoadState('ready');
      } catch (error) {
        if (cancelled) {
          return;
        }
        setLoadError(
          error instanceof Error
            ? error.message
            : 'Could not load the extracted text. Please try again.',
        );
        setLoadState('error');
      }
    };

    loadExtraction();
    return () => {
      cancelled = true;
    };
  }, [file.filename, reloadToken]);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !isSaving) {
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isSaving, onClose]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  const dirtyCount = useMemo(
    () => drafts.filter((draft) => isDraftDirty(draft)).length,
    [drafts],
  );

  const handleBackdropClick = () => {
    if (!isSaving) {
      onClose();
    }
  };

  const handleTextChange = (key, value) => {
    setSuccessMessage(null);
    setSaveError(null);
    setDrafts((previousDrafts) =>
      previousDrafts.map((draft) => {
        if (draft.key !== key) {
          return draft;
        }
        return {
          ...draft,
          text: value,
          verified: value === draft.originalText ? draft.originalVerified : false,
        };
      }),
    );
  };

  const handleVerifiedChange = (key, checked) => {
    setSuccessMessage(null);
    setSaveError(null);
    setDrafts((previousDrafts) =>
      previousDrafts.map((draft) =>
        draft.key === key ? { ...draft, verified: checked } : draft,
      ),
    );
  };

  const handleVerifyAll = () => {
    setSuccessMessage(null);
    setSaveError(null);
    setDrafts((previousDrafts) =>
      previousDrafts.map((draft) => ({ ...draft, verified: true })),
    );
  };

  const handleSave = async () => {
    if (isSaving) {
      return;
    }
    const changedDrafts = drafts.filter((draft) => isDraftDirty(draft));
    if (changedDrafts.length === 0) {
      return;
    }

    setIsSaving(true);
    setSaveError(null);
    setSuccessMessage(null);
    try {
      const updated = await updateDocumentExtraction(
        file.filename,
        changedDrafts.map((draft) => ({
          page: draft.page,
          text: draft.text,
          verified: draft.verified,
        })),
      );
      setRecord(updated);
      setDrafts(buildDrafts(updated));
      setSuccessMessage(updated.message || 'Extracted text saved and re-indexed.');
      onUpdated?.(updated);
    } catch (error) {
      setSaveError(
        error instanceof Error
          ? error.message
          : 'Could not save the extracted text. Please try again.',
      );
    } finally {
      setIsSaving(false);
    }
  };

  const titleId = `extraction-review-title-${file.filename}`;

  return createPortal(
    <div
      className="extraction-modal"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={handleBackdropClick}
    >
      <div
        className="extraction-content"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="extraction-header">
          <div className="extraction-heading">
            <h2 id={titleId} className="extraction-title">
              Review extracted text: {file.filename}
            </h2>
            {record && (
              <p className="extraction-meta">
                {record.kind === 'pdf'
                  ? `PDF${record.pageCount ? ` · ${record.pageCount} ${record.pageCount === 1 ? 'page' : 'pages'}` : ''}`
                  : 'Image'}
                {' · '}
                <span
                  className={`extraction-badge extraction-badge--status-${record.status}`}
                >
                  {getStatusLabel(record.status)}
                </span>
              </p>
            )}
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            className="library-document-close"
            onClick={() => {
              if (!isSaving) {
                onClose();
              }
            }}
            disabled={isSaving}
            aria-label="Close extracted text review"
            title="Close extracted text review"
          >
            ×
          </button>
        </header>

        <div className="extraction-body">
          {loadState === 'loading' && (
            <p className="extraction-status" role="status">
              Loading extracted text...
            </p>
          )}

          {loadState === 'error' && (
            <div className="library-error" role="alert">
              <p>{loadError}</p>
              <button
                type="button"
                className="button button--secondary"
                onClick={() => setReloadToken((token) => token + 1)}
              >
                Try again
              </button>
            </div>
          )}

          {loadState === 'ready' &&
            drafts.map((draft) => {
              const pageLabel = getPageLabel(draft);
              const hasFlags =
                draft.needsReview || draft.uncertainSegments.length > 0;
              const textareaId = `extraction-text-${draft.key}`;
              const needsReviewId = `extraction-verify-${draft.key}`;

              return (
                <section className="extraction-page" key={draft.key}>
                  <div className="extraction-page-header">
                    <h3 className="extraction-page-title">{pageLabel}</h3>
                    <div className="extraction-page-badges">
                      <span
                        className={`extraction-badge extraction-badge--method-${draft.method}`}
                      >
                        {getMethodLabel(draft.method)}
                      </span>
                      {draft.handwritten && (
                        <span className="extraction-badge extraction-badge--handwritten">
                          Handwritten
                        </span>
                      )}
                      {draft.verified ? (
                        <span className="extraction-badge extraction-badge--verified">
                          Verified
                        </span>
                      ) : hasFlags ? (
                        <span className="extraction-badge extraction-badge--needs-review">
                          Needs review
                        </span>
                      ) : (
                        <span className="extraction-badge extraction-badge--unverified">
                          Not verified
                        </span>
                      )}
                    </div>
                  </div>

                  {draft.extractionError && (
                    <p className="extraction-note extraction-note--error" role="alert">
                      Extraction problem: {draft.extractionError}
                    </p>
                  )}

                  {draft.truncated && (
                    <p className="extraction-note extraction-note--warning">
                      Extracted text for this page was truncated at the length
                      limit.
                    </p>
                  )}

                  {draft.uncertainSegments.length > 0 && (
                    <div className="extraction-flags">
                      <p className="extraction-section-label">
                        Flagged uncertain text (not guessed)
                      </p>
                      <ul className="extraction-flag-list">
                        {draft.uncertainSegments.map((segment, index) => (
                          <li
                            className="extraction-flag"
                            key={`${index}-${segment.text}`}
                          >
                            <div className="extraction-flag-head">
                              <mark className="extraction-flag-mark">
                                {segment.text}
                              </mark>
                              {segment.critical && (
                                <span className="extraction-badge extraction-badge--critical">
                                  Critical medical value
                                </span>
                              )}
                            </div>
                            <p className="extraction-flag-reason">
                              {segment.reason ||
                                'Unclear text flagged during extraction.'}
                            </p>
                            {segment.categories.length > 0 && (
                              <p className="extraction-flag-categories">
                                {segment.categories.join(', ')}
                              </p>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {draft.corrections.length > 0 && (
                    <p className="extraction-note extraction-note--info">
                      <strong>Safe corrections applied:</strong>{' '}
                      {draft.corrections
                        .map(
                          (correction) =>
                            `“${correction.original}” → “${correction.corrected}”`,
                        )
                        .join('; ')}
                    </p>
                  )}

                  {draft.rejectedCorrections.length > 0 && (
                    <div className="extraction-note extraction-note--warning">
                      <p className="extraction-note-title">
                        Blocked automatic corrections of critical medical values
                      </p>
                      <ul className="extraction-rejected-list">
                        {draft.rejectedCorrections.map((correction, index) => (
                          <li key={`${index}-${correction.original}`}>
                            “{correction.original}” → “{correction.corrected}”
                            {correction.reason ? ` — ${correction.reason}` : ''}
                            {correction.blockedCategories.length > 0
                              ? ` (${correction.blockedCategories.join(', ')})`
                              : ''}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <label className="extraction-text-label" htmlFor={textareaId}>
                    Extracted text for {pageLabel}
                  </label>
                  <textarea
                    id={textareaId}
                    className="extraction-textarea"
                    value={draft.text}
                    onChange={(event) =>
                      handleTextChange(draft.key, event.target.value)
                    }
                    rows={8}
                    maxLength={100000}
                    disabled={isSaving}
                    spellCheck="false"
                  />
                  <p className="extraction-hint">
                    Editing the text clears verification; re-check it after
                    confirming the page against the original document. The
                    original PDF or image is never modified.
                  </p>

                  <label
                    className="extraction-verify-toggle"
                    htmlFor={needsReviewId}
                  >
                    <input
                      id={needsReviewId}
                      type="checkbox"
                      checked={draft.verified}
                      onChange={(event) =>
                        handleVerifiedChange(draft.key, event.target.checked)
                      }
                      disabled={isSaving}
                    />
                    <span>
                      I manually verified the extracted text on {pageLabel}
                    </span>
                  </label>
                </section>
              );
            })}
        </div>

        {loadState === 'ready' && (
          <footer className="extraction-footer">
            <div className="extraction-feedback">
              {saveError && (
                <p className="extraction-feedback-error" role="alert">
                  {saveError}
                </p>
              )}
              {successMessage && (
                <p className="extraction-feedback-success" role="status">
                  {successMessage}
                </p>
              )}
              {!saveError && !successMessage && dirtyCount > 0 && (
                <p className="extraction-feedback-pending">
                  {dirtyCount} {dirtyCount === 1 ? 'page' : 'pages'} with unsaved
                  changes
                </p>
              )}
            </div>
            <div className="extraction-actions">
              <button
                type="button"
                className="button button--secondary"
                onClick={handleVerifyAll}
                disabled={isSaving || drafts.every((draft) => draft.verified)}
              >
                Verify all pages
              </button>
              <button
                type="button"
                className="button button--secondary"
                onClick={onClose}
                disabled={isSaving}
              >
                Close
              </button>
              <button
                type="button"
                className="button button--primary"
                onClick={handleSave}
                disabled={isSaving || dirtyCount === 0}
              >
                {isSaving ? 'Saving...' : 'Save & re-index'}
              </button>
            </div>
          </footer>
        )}
      </div>
    </div>,
    document.body,
  );
}

export default ExtractionReviewModal;
