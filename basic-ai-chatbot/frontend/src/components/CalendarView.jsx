import { useEffect, useState } from 'react';

import { listCalendarDocuments } from '../services/chatService.js';
import LibraryDocumentModal from './LibraryDocumentModal.jsx';

const MONTH_LABELS = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];
const WEEKDAY_LABELS = ['', 'M', '', 'W', '', 'F', ''];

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

function formatDocumentDate(isoDate) {
  const [year, month, day] = isoDate.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
}

function getDayLevel(count) {
  if (count <= 0) {
    return 0;
  }
  if (count === 1) {
    return 1;
  }
  if (count === 2) {
    return 2;
  }
  if (count === 3) {
    return 3;
  }
  return 4;
}

function buildYearCalendar(year, documentsByDate) {
  const start = new Date(Date.UTC(year, 0, 1));
  const cells = Array(start.getUTCDay()).fill(null);
  const monthStarts = [];
  let cursor = new Date(Date.UTC(year, 0, 1));

  while (cursor.getUTCFullYear() === year) {
    const month = cursor.getUTCMonth();
    const day = cursor.getUTCDate();
    if (day === 1) {
      monthStarts.push({ month, weekIndex: Math.floor(cells.length / 7) });
    }
    const iso = `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    const documents = documentsByDate.get(iso) ?? [];
    cells.push({ iso, count: documents.length, documents });
    cursor = new Date(Date.UTC(year, month, day + 1));
  }

  while (cells.length % 7 !== 0) {
    cells.push(null);
  }

  const weeks = [];
  for (let index = 0; index < cells.length; index += 7) {
    weeks.push(cells.slice(index, index + 7));
  }
  return { weeks, monthStarts };
}

function getDayTitle(cell) {
  if (cell.count === 0) {
    return `${cell.iso}: no documents`;
  }
  const shownNames = cell.documents.slice(0, 3).join(', ');
  const countLabel = cell.count === 1 ? 'document' : 'documents';
  if (cell.count <= 3) {
    return `${cell.iso}: ${cell.count} ${countLabel} (${shownNames})`;
  }
  return `${cell.iso}: ${cell.count} ${countLabel} (${shownNames} +${cell.documents.length - 3} more)`;
}

function CalendarView() {
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshToken, setRefreshToken] = useState(0);
  const [selectedYear, setSelectedYear] = useState(null);
  const [activeDocument, setActiveDocument] = useState(null);
  const currentYear = new Date().getFullYear();

  useEffect(() => {
    let cancelled = false;

    const loadCalendar = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const loadedDocuments = await listCalendarDocuments();
        if (!cancelled) {
          setDocuments(loadedDocuments);
          const loadedYears = Array.from(
            new Set(
              loadedDocuments
                .filter((doc) => doc.documentDate)
                .map((doc) => Number(doc.documentDate.slice(0, 4))),
            ),
          ).sort((left, right) => right - left);
          const availableYears = Array.from(
            new Set([...loadedYears, new Date().getFullYear()]),
          ).sort((left, right) => right - left);
          setSelectedYear((previousYear) =>
            previousYear && availableYears.includes(previousYear)
              ? previousYear
              : availableYears[0],
          );
        }
      } catch (loadError) {
        if (!cancelled) {
          setDocuments([]);
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Could not load the document calendar. Please try again.',
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    loadCalendar();
    return () => {
      cancelled = true;
    };
  }, [refreshToken]);

  const dateDocuments = new Map();
  for (const doc of documents) {
    if (!doc.documentDate) {
      continue;
    }
    const existing = dateDocuments.get(doc.documentDate) ?? [];
    existing.push(doc.filename);
    dateDocuments.set(doc.documentDate, existing);
  }

  const documentYears = Array.from(
    new Set(
      documents
        .filter((doc) => doc.documentDate)
        .map((doc) => Number(doc.documentDate.slice(0, 4))),
    ),
  );
  const yearOptions = Array.from(
    new Set([...documentYears, currentYear]),
  ).sort((left, right) => right - left);
  const activeYear = selectedYear ?? yearOptions[0];
  const calendar = buildYearCalendar(activeYear, dateDocuments);
  const datedCount = documents.filter((doc) => doc.documentDate).length;
  const activeDays = dateDocuments.size;

  const handleYearChange = (event) => {
    setSelectedYear(Number(event.target.value));
  };

  return (
    <main className="calendar-view" aria-label="Document calendar">
      <div className="library-header calendar-header">
        <div>
          <h2>Calendar</h2>
          <p>
            Documents sorted by the date mentioned inside them. Colored days in
            the activity calendar show days that have documents.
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
          Loading calendar...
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
            🗓️
          </span>
          <h3>No documents yet</h3>
          <p>Upload a PDF or image in the Chat tab and its date will appear here.</p>
        </div>
      ) : (
        <div className="calendar-layout">
          <section
            className="calendar-documents-section"
            aria-label="Documents sorted by date"
          >
            <div className="calendar-section-heading">
              <h3>Documents by date</h3>
              <span className="calendar-section-count">
                {datedCount} {datedCount === 1 ? 'dated document' : 'dated documents'}
              </span>
            </div>
            <ul className="library-list calendar-document-list" aria-label="Documents sorted by date">
              {documents.map((doc) => {
                const canPreview = isPreviewable(doc);

                return (
                  <li className="library-list-item" key={doc.filename}>
                    <button
                      type="button"
                      className="library-list-button"
                      onClick={() => setActiveDocument(doc)}
                      disabled={!canPreview}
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
                        <span
                          className={`calendar-document-date${
                            doc.documentDate ? '' : ' calendar-document-date--missing'
                          }`}
                        >
                          {doc.documentDate
                            ? formatDocumentDate(doc.documentDate)
                            : 'No date found'}
                        </span>
                        <span className="library-list-meta">
                          {getDocumentMeta(doc)}
                          {!canPreview ? ' · No preview available' : ''}
                        </span>
                      </span>
                      {canPreview && (
                        <span className="library-list-chevron" aria-hidden="true">
                          ›
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>

          <aside className="calendar-heatmap-card" aria-label="Document activity calendar">
            <div className="calendar-heatmap-card-header">
              <div>
                <h3>Activity</h3>
                <p>Days with uploaded documents</p>
              </div>
              {yearOptions.length > 1 ? (
                <select
                  className="calendar-year-select"
                  aria-label="Calendar year"
                  value={activeYear}
                  onChange={handleYearChange}
                >
                  {yearOptions.map((year) => (
                    <option key={year} value={year}>
                      {year}
                    </option>
                  ))}
                </select>
              ) : (
                <span className="calendar-year-static">{activeYear}</span>
              )}
            </div>

            <div className="calendar-heatmap-scroll">
              <div
                className="calendar-heatmap"
                style={{ '--calendar-weeks': calendar.weeks.length }}
              >
                <div className="calendar-heatmap-months" aria-hidden="true">
                  {calendar.monthStarts.map(({ month, weekIndex }, index) => {
                    const nextStart =
                      calendar.monthStarts[index + 1]?.weekIndex ??
                      calendar.weeks.length;
                    const span = Math.max(1, nextStart - weekIndex);
                    return (
                      <span
                        key={month}
                        className="calendar-month-label"
                        style={{ gridColumn: `${weekIndex + 1} / span ${span}` }}
                      >
                        {MONTH_LABELS[month]}
                      </span>
                    );
                  })}
                </div>
                <div className="calendar-heatmap-body">
                  <div className="calendar-weekdays" aria-hidden="true">
                    {WEEKDAY_LABELS.map((label, index) => (
                      <span key={index}>{label}</span>
                    ))}
                  </div>
                  <div
                    className="calendar-weeks"
                    role="group"
                    aria-label={`Document activity for ${activeYear}`}
                  >
                    {calendar.weeks.map((week, weekIndex) => (
                      <div className="calendar-week" key={weekIndex}>
                        {week.map((cell, dayIndex) =>
                          cell ? (
                            <span
                              key={cell.iso}
                              className={`calendar-day calendar-day--level-${getDayLevel(
                                cell.count,
                              )}`}
                              role="img"
                              aria-label={getDayTitle(cell)}
                              title={getDayTitle(cell)}
                            />
                          ) : (
                            <span
                              key={`blank-${weekIndex}-${dayIndex}`}
                              className="calendar-day calendar-day--blank"
                              aria-hidden="true"
                            />
                          ),
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            <div className="calendar-heatmap-footer">
              <div className="calendar-legend" aria-label="Color legend">
                <span>Less</span>
                {[0, 1, 2, 3, 4].map((level) => (
                  <span
                    key={level}
                    className={`calendar-legend-swatch calendar-legend-swatch--level-${level}`}
                    aria-hidden="true"
                  />
                ))}
                <span>More</span>
              </div>
            </div>
            <p className="calendar-heatmap-summary">
              {datedCount === 0
                ? 'No dates were found in the uploaded documents yet.'
                : `${activeDays} active ${activeDays === 1 ? 'day' : 'days'} with documents in ${activeYear}.`}
            </p>
          </aside>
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

export default CalendarView;
