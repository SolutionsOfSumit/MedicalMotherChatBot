const API_BASE_URL = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '');
const MISSING_API_URL_MESSAGE =
  'Backend URL is not configured. Set VITE_API_URL in frontend/.env (or in your Vercel environment variables) and rebuild the frontend.';

function getApiBaseUrl() {
  if (!API_BASE_URL) {
    throw new Error(MISSING_API_URL_MESSAGE);
  }
  return API_BASE_URL;
}

export class DuplicateFileError extends Error {
  constructor(message, { filename, suggestedFilename }) {
    super(message);
    this.name = 'DuplicateFileError';
    this.filename = filename;
    this.suggestedFilename = suggestedFilename;
  }
}

export class UploadCancelledError extends Error {
  constructor(message = 'Upload cancelled.') {
    super(message);
    this.name = 'UploadCancelledError';
  }
}

function parseUploadResponse(status, data, file) {
  if (status < 200 || status >= 300) {
    const detail = data?.detail;
    if (
      status === 409 &&
      detail &&
      typeof detail === 'object' &&
      detail.code === 'duplicate_file'
    ) {
      const filename =
        typeof detail.filename === 'string' && detail.filename.trim()
          ? detail.filename.trim()
          : typeof file?.name === 'string'
            ? file.name
            : 'file';
      const message =
        typeof detail.message === 'string' && detail.message.trim()
          ? detail.message.trim()
          : `A file named "${filename}" already exists in the database.`;
      const suggestedFilename =
        typeof detail.suggested_filename === 'string' && detail.suggested_filename.trim()
          ? detail.suggested_filename.trim()
          : '';
      throw new DuplicateFileError(message, { filename, suggestedFilename });
    }
    const errorMessage =
      typeof detail === 'string'
        ? detail
        : 'Something went wrong while uploading the file. Please try again.';
    throw new Error(errorMessage);
  }

  if (
    !data ||
    typeof data.message !== 'string' ||
    !data.message.trim() ||
    typeof data.filename !== 'string' ||
    !data.filename.trim()
  ) {
    throw new Error('The server returned an unexpected response.');
  }

  return { message: data.message, filename: data.filename };
}

export function uploadFile(file, { allowDuplicate = false, onProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new UploadCancelledError());
      return;
    }

    let baseUrl;
    try {
      baseUrl = getApiBaseUrl();
    } catch (error) {
      reject(error);
      return;
    }

    const formData = new FormData();
    formData.append('file', file);
    if (allowDuplicate) {
      formData.append('allow_duplicate', 'true');
    }

    const xhr = new XMLHttpRequest();
    let settled = false;

    const cleanup = () => {
      signal?.removeEventListener('abort', handleAbort);
    };

    function handleAbort() {
      xhr.abort();
    }

    const settle = (callback) => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      callback();
    };

    if (signal) {
      signal.addEventListener('abort', handleAbort, { once: true });
    }

    xhr.upload.addEventListener('progress', (event) => {
      if (settled || !event.lengthComputable || event.total <= 0) {
        return;
      }
      onProgress?.(Math.min(Math.max(event.loaded / event.total, 0), 1));
    });

    xhr.upload.addEventListener('load', () => {
      if (!settled) {
        onProgress?.(1);
      }
    });

    xhr.addEventListener('load', () => {
      settle(() => {
        let data = null;
        try {
          data = JSON.parse(xhr.responseText);
        } catch {
          data = null;
        }
        try {
          resolve(parseUploadResponse(xhr.status, data, file));
        } catch (error) {
          reject(error);
        }
      });
    });

    xhr.addEventListener('error', () => {
      settle(() => {
        reject(
          new Error('Cannot reach the server. Make sure the backend is running and try again.'),
        );
      });
    });

    xhr.addEventListener('abort', () => {
      settle(() => {
        reject(new UploadCancelledError());
      });
    });

    xhr.open('POST', `${baseUrl}/api/upload`);
    xhr.send(formData);
  });
}

function parseDocumentEntry(rawDocument) {
  if (!rawDocument || typeof rawDocument !== 'object') {
    return null;
  }
  const filename =
    typeof rawDocument.filename === 'string' ? rawDocument.filename.trim() : '';
  if (!filename) {
    return null;
  }
  const kind =
    rawDocument.kind === 'pdf' || rawDocument.kind === 'image' ? rawDocument.kind : 'file';
  const pageCount =
    kind === 'pdf' &&
    Number.isInteger(rawDocument.page_count) &&
    rawDocument.page_count > 0
      ? rawDocument.page_count
      : null;
  const sizeBytes =
    typeof rawDocument.size_bytes === 'number' &&
    Number.isFinite(rawDocument.size_bytes) &&
    rawDocument.size_bytes >= 0
      ? Math.floor(rawDocument.size_bytes)
      : 0;
  const extractionStatus =
    rawDocument.extraction_status === 'needs_review' ||
    rawDocument.extraction_status === 'ready' ||
    rawDocument.extraction_status === 'verified'
      ? rawDocument.extraction_status
      : null;
  const uncertainPages = Array.isArray(rawDocument.uncertain_pages)
    ? Array.from(
        new Set(
          rawDocument.uncertain_pages.filter(
            (page) => Number.isInteger(page) && page > 0,
          ),
        ),
      ).sort((first, second) => first - second)
    : [];
  return {
    filename,
    kind,
    pageCount,
    sizeBytes,
    extractionStatus,
    uncertainPages,
  };
}

function isValidIsoDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [year, month, day] = value.split('-').map(Number);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  return (
    parsed.getUTCFullYear() === year &&
    parsed.getUTCMonth() === month - 1 &&
    parsed.getUTCDate() === day
  );
}

export async function listLibraryDocuments() {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(`${baseUrl}/api/library`);
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while loading the document library. Please try again.';
    throw new Error(errorMessage);
  }

  if (!data || !Array.isArray(data.documents)) {
    throw new Error('The server returned an unexpected response.');
  }

  const documents = [];
  const seen = new Set();
  for (const rawDocument of data.documents) {
    const parsedDocument = parseDocumentEntry(rawDocument);
    if (!parsedDocument || seen.has(parsedDocument.filename)) {
      continue;
    }
    seen.add(parsedDocument.filename);
    documents.push(parsedDocument);
  }

  return documents;
}

export async function listCalendarDocuments() {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(`${baseUrl}/api/calendar`);
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while loading the calendar. Please try again.';
    throw new Error(errorMessage);
  }

  if (!data || !Array.isArray(data.documents)) {
    throw new Error('The server returned an unexpected response.');
  }

  const documents = [];
  const seen = new Set();
  for (const rawDocument of data.documents) {
    const parsedDocument = parseDocumentEntry(rawDocument);
    if (!parsedDocument || seen.has(parsedDocument.filename)) {
      continue;
    }
    seen.add(parsedDocument.filename);
    const documentDate = isValidIsoDate(rawDocument.document_date)
      ? rawDocument.document_date
      : null;
    documents.push({ ...parsedDocument, documentDate });
  }

  return documents;
}

export async function deleteLibraryDocument(filename) {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(
      `${baseUrl}/api/library/${encodeURIComponent(filename)}`,
      { method: 'DELETE' },
    );
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while deleting the document. Please try again.';
    throw new Error(errorMessage);
  }

  if (!data || typeof data.message !== 'string' || !data.message.trim()) {
    throw new Error('The server returned an unexpected response.');
  }

  const savedFilename =
    typeof data.filename === 'string' && data.filename.trim()
      ? data.filename.trim()
      : filename;
  return { message: data.message, filename: savedFilename };
}

export async function clearRag() {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(`${baseUrl}/api/rag`, {
      method: 'DELETE',
    });
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while removing RAG information. Please try again.';
    throw new Error(errorMessage);
  }

  if (!data || typeof data.message !== 'string' || !data.message.trim()) {
    throw new Error('The server returned an unexpected response.');
  }

  return data.message;
}

export async function sendMessage(message, files = []) {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(`${baseUrl}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, files }),
    });
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while getting a response. Please try again.';
    throw new Error(errorMessage);
  }

  if (!data || typeof data.reply !== 'string' || !data.reply.trim()) {
    throw new Error('The server returned an unexpected response.');
  }

  const sources = Array.isArray(data.sources)
    ? Array.from(
        new Set(
          data.sources
            .filter((source) => typeof source === 'string' && source.trim())
            .map((source) => source.trim()),
        ),
      )
    : [];

  const sourcePreviews = [];
  const seenPreviews = new Set();
  if (Array.isArray(data.source_previews)) {
    for (const rawPreview of data.source_previews) {
      if (!rawPreview || typeof rawPreview !== 'object') {
        continue;
      }
      const filename =
        typeof rawPreview.filename === 'string' ? rawPreview.filename.trim() : '';
      if (!filename) {
        continue;
      }
      const kind = rawPreview.kind === 'image' ? 'image' : 'pdf';
      let page = null;
      if (kind === 'pdf') {
        const parsedPage = Number(rawPreview.page);
        page = Number.isInteger(parsedPage) && parsedPage > 0 ? parsedPage : 1;
      }
      const key = `${kind}:${filename}:${page ?? ''}`;
      if (seenPreviews.has(key)) {
        continue;
      }
      seenPreviews.add(key);
      sourcePreviews.push({ filename, kind, page });
    }
  }

  const warnings = Array.isArray(data.warnings)
    ? data.warnings
        .filter((warning) => typeof warning === 'string' && warning.trim())
        .map((warning) => warning.trim())
    : [];

  return { reply: data.reply, sources, sourcePreviews, warnings };
}

function parseExtractedPage(rawPage) {
  if (!rawPage || typeof rawPage !== 'object') {
    return null;
  }
  const method =
    rawPage.method === 'digital' || rawPage.method === 'vision' || rawPage.method === 'ocr'
      ? rawPage.method
      : 'vision';
  const page = Number.isInteger(rawPage.page) && rawPage.page > 0 ? rawPage.page : null;
  const uncertainSegments = [];
  if (Array.isArray(rawPage.uncertain_segments)) {
    for (const segment of rawPage.uncertain_segments) {
      if (!segment || typeof segment !== 'object') {
        continue;
      }
      const text = typeof segment.text === 'string' ? segment.text : '';
      if (!text.trim()) {
        continue;
      }
      const categories = Array.isArray(segment.categories)
        ? segment.categories.filter(
            (category) => typeof category === 'string' && category.trim(),
          )
        : [];
      uncertainSegments.push({
        text,
        reason: typeof segment.reason === 'string' ? segment.reason : '',
        critical: Boolean(segment.critical),
        categories,
      });
    }
  }
  const corrections = [];
  if (Array.isArray(rawPage.corrections)) {
    for (const correction of rawPage.corrections) {
      if (!correction || typeof correction !== 'object') {
        continue;
      }
      if (
        typeof correction.original !== 'string' ||
        typeof correction.corrected !== 'string'
      ) {
        continue;
      }
      corrections.push({
        original: correction.original,
        corrected: correction.corrected,
        reason: typeof correction.reason === 'string' ? correction.reason : '',
      });
    }
  }
  const rejectedCorrections = [];
  if (Array.isArray(rawPage.rejected_corrections)) {
    for (const correction of rawPage.rejected_corrections) {
      if (!correction || typeof correction !== 'object') {
        continue;
      }
      if (
        typeof correction.original !== 'string' ||
        typeof correction.corrected !== 'string'
      ) {
        continue;
      }
      rejectedCorrections.push({
        original: correction.original,
        corrected: correction.corrected,
        reason: typeof correction.reason === 'string' ? correction.reason : '',
        blockedCategories: Array.isArray(correction.blocked_categories)
          ? correction.blocked_categories.filter((item) => typeof item === 'string')
          : [],
      });
    }
  }
  return {
    page,
    method,
    text: typeof rawPage.text === 'string' ? rawPage.text : '',
    handwritten: Boolean(rawPage.handwritten),
    uncertainSegments,
    corrections,
    rejectedCorrections,
    needsReview: Boolean(rawPage.needs_review),
    verified: Boolean(rawPage.verified),
    verifiedAt: typeof rawPage.verified_at === 'string' ? rawPage.verified_at : null,
    extractionError:
      typeof rawPage.extraction_error === 'string' ? rawPage.extraction_error : null,
    truncated: Boolean(rawPage.truncated),
  };
}

function parseExtractionPayload(data, filename) {
  if (
    !data ||
    typeof data !== 'object' ||
    !Array.isArray(data.pages) ||
    typeof data.status !== 'string'
  ) {
    throw new Error('The server returned an unexpected response.');
  }
  const pages = [];
  for (const rawPage of data.pages) {
    const parsedPage = parseExtractedPage(rawPage);
    if (parsedPage) {
      pages.push(parsedPage);
    }
  }
  if (pages.length === 0) {
    throw new Error('The server returned an unexpected response.');
  }
  const kind =
    data.kind === 'pdf' ? 'pdf' : data.kind === 'image' ? 'image' : 'file';
  const status =
    data.status === 'needs_review' || data.status === 'verified'
      ? data.status
      : 'ready';
  return {
    filename: typeof data.filename === 'string' && data.filename.trim() ? data.filename.trim() : filename,
    kind,
    pageCount: Number.isInteger(data.page_count) ? data.page_count : null,
    status,
    extractedAt: typeof data.extracted_at === 'string' ? data.extracted_at : '',
    updatedAt: typeof data.updated_at === 'string' ? data.updated_at : null,
    truncated: Boolean(data.truncated),
    pages,
    message: typeof data.message === 'string' ? data.message : '',
    reindexedChunks: Number.isInteger(data.reindexed_chunks)
      ? data.reindexed_chunks
      : 0,
  };
}

export async function getDocumentExtraction(filename) {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(
      `${baseUrl}/api/documents/${encodeURIComponent(filename)}/extraction`,
    );
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while loading the extracted text. Please try again.';
    throw new Error(errorMessage);
  }

  return parseExtractionPayload(data, filename);
}

export async function updateDocumentExtraction(filename, pages) {
  let response;
  const baseUrl = getApiBaseUrl();

  try {
    response = await fetch(
      `${baseUrl}/api/documents/${encodeURIComponent(filename)}/extraction`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pages }),
      },
    );
  } catch {
    throw new Error('Cannot reach the server. Make sure the backend is running and try again.');
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const errorMessage =
      typeof data?.detail === 'string'
        ? data.detail
        : 'Something went wrong while saving the extracted text. Please try again.';
    throw new Error(errorMessage);
  }

  return parseExtractionPayload(data, filename);
}

export function getSourcePreviewUrl(preview) {
  const params = new URLSearchParams();
  params.set('filename', preview.filename);
  if (preview.kind === 'pdf') {
    params.set('page', String(preview.page || 1));
  }
  return `${getApiBaseUrl()}/api/source-preview?${params.toString()}`;
}

export function getSourceFileUrl(preview) {
  const params = new URLSearchParams();
  params.set('filename', preview.filename);
  const baseUrl = `${getApiBaseUrl()}/api/source-file?${params.toString()}`;
  if (preview.kind === 'pdf') {
    return `${baseUrl}#page=${preview.page || 1}`;
  }
  return baseUrl;
}
