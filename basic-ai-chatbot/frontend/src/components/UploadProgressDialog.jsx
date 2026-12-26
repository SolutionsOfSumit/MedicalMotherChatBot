import { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';

function UploadProgressDialog({ progress, onCancel }) {
  const dialogRef = useRef(null);

  useEffect(() => {
    dialogRef.current?.focus();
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

  const percent = Math.min(100, Math.max(0, Math.round(progress.percent || 0)));
  const totalFiles = Math.max(progress.totalFiles || 1, 1);
  const fileNumber = Math.min((progress.fileIndex || 0) + 1, totalFiles);
  const filename = progress.filename || 'file';
  const isProcessing = progress.phase === 'processing';
  const phaseText = isProcessing
    ? `Processing "${filename}" on the server...`
    : `Uploading "${filename}"...`;

  return createPortal(
    <div className="upload-progress-modal" role="presentation">
      <div
        ref={dialogRef}
        className="upload-progress-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-progress-title"
        aria-describedby="upload-progress-description"
        tabIndex={-1}
      >
        <p className="upload-progress-kicker">Please wait</p>
        <h2 id="upload-progress-title" className="upload-progress-title">
          Uploading files
        </h2>
        <p id="upload-progress-description" className="upload-progress-text">
          Chat messages are paused until all files finish uploading. You can cancel
          the upload at any time.
        </p>
        <div className="upload-progress-file">
          {totalFiles > 1 && (
            <span className="upload-progress-count">
              File {fileNumber} of {totalFiles}
            </span>
          )}
          <span className="upload-progress-name">{filename}</span>
        </div>
        <div
          className="upload-progress-track"
          role="progressbar"
          aria-label="Upload progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          aria-valuetext={`${percent}%`}
        >
          <div className="upload-progress-fill" style={{ width: `${percent}%` }} />
        </div>
        <div className="upload-progress-meta">
          <span className="upload-progress-phase">{phaseText}</span>
          <span className="upload-progress-percent">{percent}%</span>
        </div>
        <div className="upload-progress-actions">
          <button
            type="button"
            className="button button--secondary"
            onClick={onCancel}
          >
            Cancel upload
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default UploadProgressDialog;
