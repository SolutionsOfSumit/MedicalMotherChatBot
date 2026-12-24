import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';

function DuplicateFileDialog({ duplicate, onCancel, onConfirm }) {
  const cancelButtonRef = useRef(null);

  useEffect(() => {
    cancelButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onCancel();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onCancel]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  const savedAsText = duplicate.suggestedFilename
    ? `It will be saved as "${duplicate.suggestedFilename}".`
    : 'It will be saved with a numbered suffix such as "_1".';

  return createPortal(
    <div
      className="duplicate-file-modal"
      role="presentation"
      onClick={onCancel}
    >
      <div
        className="duplicate-file-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="duplicate-file-title"
        aria-describedby="duplicate-file-description"
        onClick={(event) => event.stopPropagation()}
      >
        <p className="duplicate-file-kicker">Duplicate file</p>
        <h2 id="duplicate-file-title" className="duplicate-file-title">
          File already exists
        </h2>
        <p id="duplicate-file-description" className="duplicate-file-text">
          {duplicate.message} Do you still want to upload it? {savedAsText}
        </p>
        <div className="duplicate-file-actions">
          <button
            ref={cancelButtonRef}
            type="button"
            className="button button--secondary"
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            type="button"
            className="button button--primary"
            onClick={onConfirm}
          >
            Upload anyway
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default DuplicateFileDialog;
