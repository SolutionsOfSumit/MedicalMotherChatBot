import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

function ClearRagDialog({ isClearing, onCancel, onConfirm }) {
  const [step, setStep] = useState(1);
  const cancelButtonRef = useRef(null);

  useEffect(() => {
    cancelButtonRef.current?.focus();
  }, [step]);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !isClearing) {
        onCancel();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isClearing, onCancel]);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, []);

  const handleBackdropClick = () => {
    if (!isClearing) {
      onCancel();
    }
  };

  return createPortal(
    <div
      className="clear-rag-modal"
      role="presentation"
      onClick={handleBackdropClick}
    >
      <div
        className="clear-rag-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="clear-rag-title"
        aria-describedby="clear-rag-description"
        onClick={(event) => event.stopPropagation()}
      >
        <p className="clear-rag-step">Confirmation {step} of 2</p>
        <h2 id="clear-rag-title" className="clear-rag-title">
          {step === 1
            ? 'Remove all RAG information?'
            : 'Confirm removal from the system'}
        </h2>
        <p id="clear-rag-description" className="clear-rag-text">
          {step === 1
            ? 'This will remove every uploaded PDF and image and all indexed knowledge from the RAG system. The current chat will also be cleared.'
            : 'Are you sure you want to permanently remove all information from the system? This deletes every uploaded file and indexed chunk and cannot be undone.'}
        </p>
        <div className="clear-rag-actions">
          <button
            ref={cancelButtonRef}
            type="button"
            className="button button--secondary"
            onClick={onCancel}
            disabled={isClearing}
          >
            Cancel
          </button>
          {step === 1 ? (
            <button
              type="button"
              className="button button--danger"
              onClick={() => setStep(2)}
            >
              Continue
            </button>
          ) : (
            <button
              type="button"
              className="button button--danger"
              onClick={onConfirm}
              disabled={isClearing}
              aria-busy={isClearing}
            >
              {isClearing ? 'Removing everything...' : 'Yes, remove everything'}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default ClearRagDialog;
