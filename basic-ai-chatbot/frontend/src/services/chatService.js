const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');

export async function uploadFile(file) {
  const formData = new FormData();
  formData.append('file', file);

  let response;

  try {
    response = await fetch(`${API_BASE_URL}/api/upload`, {
      method: 'POST',
      body: formData,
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

export async function sendMessage(message, files = []) {
  let response;

  try {
    response = await fetch(`${API_BASE_URL}/api/chat`, {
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

  return { reply: data.reply, sources };
}
