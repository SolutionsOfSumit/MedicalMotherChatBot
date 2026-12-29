import { useEffect, useRef, useState } from 'react';

import CalendarView from './components/CalendarView.jsx';
import ChatInput from './components/ChatInput.jsx';
import ChatWindow from './components/ChatWindow.jsx';
import ClearRagDialog from './components/ClearRagDialog.jsx';
import DuplicateFileDialog from './components/DuplicateFileDialog.jsx';
import LibraryView from './components/LibraryView.jsx';
import UploadProgressDialog from './components/UploadProgressDialog.jsx';
import {
  DuplicateFileError,
  UploadCancelledError,
  clearRag,
  sendMessage,
  uploadFile,
} from './services/chatService.js';

import './App.css';

let nextMessageId = 0;

const IMAGE_EXTENSION_PATTERN =
  /\.(jpe?g|jfif|png|apng|webp|gif|bmp|tiff?|heic|heif|hif|avif|ico|tga|ppm|pgm|pbm|pcx)$/i;

function isImageFilename(filename) {
  return IMAGE_EXTENSION_PATTERN.test(filename);
}

function getInitialTheme() {
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function createMessage(
  sender,
  text,
  isError = false,
  sources = null,
  sourcePreviews = null,
  warnings = null,
) {
  nextMessageId += 1;
  return {
    id: nextMessageId,
    sender,
    text,
    isError,
    sources,
    sourcePreviews,
    warnings,
  };
}

function App() {
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [isClearingRag, setIsClearingRag] = useState(false);
  const [isClearRagDialogOpen, setIsClearRagDialogOpen] = useState(false);
  const [duplicateFilePrompt, setDuplicateFilePrompt] = useState(null);
  const duplicateConfirmationRef = useRef(null);
  const uploadAbortControllerRef = useRef(null);
  const [inputKey, setInputKey] = useState(0);
  const [activeTab, setActiveTab] = useState('chat');
  const [theme, setTheme] = useState(getInitialTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) {
      return undefined;
    }

    const updateAppHeight = () => {
      if (Math.abs(viewport.scale - 1) > 0.01) {
        return;
      }
      document.documentElement.style.setProperty(
        '--app-height',
        `${Math.round(viewport.height)}px`,
      );
    };

    updateAppHeight();
    window.addEventListener('resize', updateAppHeight);
    viewport.addEventListener('resize', updateAppHeight);
    return () => {
      window.removeEventListener('resize', updateAppHeight);
      viewport.removeEventListener('resize', updateAppHeight);
      document.documentElement.style.removeProperty('--app-height');
    };
  }, []);

  const handleToggleTheme = () => {
    setTheme((previousTheme) => (previousTheme === 'dark' ? 'light' : 'dark'));
  };

  const appendErrorMessage = (error, fallbackMessage) => {
    const errorText = error instanceof Error ? error.message : fallbackMessage;
    setMessages((previousMessages) => [
      ...previousMessages,
      createMessage('assistant', errorText, true),
    ]);
  };

  const requestDuplicateUploadDecision = (duplicate) =>
    new Promise((resolve) => {
      duplicateConfirmationRef.current = resolve;
      setDuplicateFilePrompt({
        message: duplicate.message,
        filename: duplicate.filename,
        suggestedFilename: duplicate.suggestedFilename,
      });
    });

  const resolveDuplicateUploadDecision = (proceed) => {
    const resolve = duplicateConfirmationRef.current;
    duplicateConfirmationRef.current = null;
    setDuplicateFilePrompt(null);
    if (resolve) {
      resolve(proceed);
    }
  };

  const handleCancelUpload = () => {
    uploadAbortControllerRef.current?.abort();
  };

  const handleSendMessage = async (text, files = []) => {
    if (isLoading || isUploading || (!text && files.length === 0)) {
      return;
    }

    const uploadedFilenames = [];
    const uploadFeedback = [];

    if (files.length > 0) {
      const controller = new AbortController();
      uploadAbortControllerRef.current = controller;
      setIsUploading(true);

      const fileSizes = files.map((file) => Math.max(Number(file.size) || 0, 1));
      const totalBytes = fileSizes.reduce((sum, size) => sum + size, 0);
      let completedBytes = 0;
      let cancelled = false;

      const updateProgress = (fileIndex, fraction, phase) => {
        const clampedFraction = Math.min(Math.max(fraction, 0), 1);
        const percent = Math.min(
          Math.floor(
            ((completedBytes + clampedFraction * fileSizes[fileIndex]) / totalBytes) * 100,
          ),
          99,
        );
        setUploadProgress({
          percent,
          fileIndex,
          totalFiles: files.length,
          filename: files[fileIndex]?.name || 'file',
          phase,
        });
      };

      setUploadProgress({
        percent: 0,
        fileIndex: 0,
        totalFiles: files.length,
        filename: files[0]?.name || 'file',
        phase: 'uploading',
      });

      try {
        for (let index = 0; index < files.length; index += 1) {
          if (controller.signal.aborted) {
            cancelled = true;
            break;
          }

          const file = files[index];
          updateProgress(index, 0, 'uploading');

          const runUpload = (allowDuplicate) =>
            uploadFile(file, {
              allowDuplicate,
              signal: controller.signal,
              onProgress: (fraction) => {
                updateProgress(
                  index,
                  fraction,
                  fraction >= 1 ? 'processing' : 'uploading',
                );
              },
            });

          try {
            let uploadResult;
            try {
              uploadResult = await runUpload(false);
            } catch (error) {
              if (error instanceof UploadCancelledError || controller.signal.aborted) {
                cancelled = true;
                break;
              }
              if (!(error instanceof DuplicateFileError)) {
                throw error;
              }
              const proceed = await requestDuplicateUploadDecision(error);
              if (controller.signal.aborted) {
                cancelled = true;
                break;
              }
              if (!proceed) {
                uploadFeedback.push({
                  text: `Upload cancelled: ${error.filename} already exists in the database.`,
                  isError: false,
                });
                completedBytes += fileSizes[index];
                continue;
              }
              updateProgress(index, 0, 'uploading');
              uploadResult = await runUpload(true);
            }
            completedBytes += fileSizes[index];
            uploadedFilenames.push(uploadResult.filename);
            uploadFeedback.push({ text: uploadResult.message, isError: false });
          } catch (error) {
            if (error instanceof UploadCancelledError || controller.signal.aborted) {
              cancelled = true;
              break;
            }
            uploadFeedback.push({
              text:
                error instanceof Error
                  ? error.message
                  : 'Something went wrong while uploading the file. Please try again.',
              isError: true,
            });
            completedBytes += fileSizes[index];
          }
        }
      } finally {
        uploadAbortControllerRef.current = null;
        setIsUploading(false);
        setUploadProgress(null);
      }

      if (cancelled) {
        const cancellationText = text
          ? 'Upload cancelled. Your message was not sent to the chatbot.'
          : 'Upload cancelled.';
        setMessages((previousMessages) => [
          ...previousMessages,
          ...uploadFeedback.map((item) =>
            createMessage('assistant', item.text, item.isError),
          ),
          createMessage('assistant', cancellationText),
        ]);
        return;
      }
    }

    const pendingMessages = [];
    if (text) {
      pendingMessages.push(createMessage('user', text));
    }
    for (const item of uploadFeedback) {
      pendingMessages.push(createMessage('assistant', item.text, item.isError));
    }
    if (pendingMessages.length > 0) {
      setMessages((previousMessages) => [...previousMessages, ...pendingMessages]);
    }

    const hasUploadedImage = uploadedFilenames.some(isImageFilename);
    const promptText =
      text || (hasUploadedImage ? 'Extract all information from the attached image(s).' : '');

    if (promptText) {
      setIsLoading(true);

      try {
        const { reply, sources, sourcePreviews, warnings } = await sendMessage(
          promptText,
          uploadedFilenames,
        );
        setMessages((previousMessages) => [
          ...previousMessages,
          createMessage(
            'assistant',
            reply,
            false,
            sources,
            sourcePreviews,
            warnings,
          ),
        ]);
      } catch (error) {
        appendErrorMessage(
          error,
          'Something went wrong while getting a response. Please try again.',
        );
      } finally {
        setIsLoading(false);
      }
    }
  };

  const handleNewChat = () => {
    setMessages([]);
    setInputKey((previousKey) => previousKey + 1);
    setActiveTab('chat');
  };

  const handleClearConversation = () => {
    setMessages([]);
  };

  const handleOpenClearRag = () => {
    if (isLoading || isUploading || isClearingRag) {
      return;
    }
    setIsClearRagDialogOpen(true);
  };

  const handleCancelClearRag = () => {
    if (!isClearingRag) {
      setIsClearRagDialogOpen(false);
    }
  };

  const handleConfirmClearRag = async () => {
    if (isClearingRag) {
      return;
    }

    setIsClearingRag(true);
    try {
      const message = await clearRag();
      setMessages([createMessage('assistant', message)]);
      setInputKey((previousKey) => previousKey + 1);
      setActiveTab('chat');
      setIsClearRagDialogOpen(false);
    } catch (error) {
      appendErrorMessage(
        error,
        'Could not remove RAG information. Please try again.',
      );
      setIsClearRagDialogOpen(false);
    } finally {
      setIsClearingRag(false);
    }
  };

  return (
    <div className="app">
      <div className="chat-shell">
        <header className="chat-header">
          <div className="chat-brand">
            <span className="brand-mark" aria-hidden="true">
              M
            </span>
            <div>
              <h1>MotherGPT</h1>
              <p>Basic AI Chatbot</p>
            </div>
          </div>

          <div className="chat-header-controls">
            <button
              type="button"
              className="button button--secondary theme-toggle"
              onClick={handleToggleTheme}
              aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
              title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              <span aria-hidden="true">{theme === 'dark' ? '☀️' : '🌙'}</span>
            </button>
            <div className="chat-actions">
              <button
                type="button"
                className="button button--primary"
                onClick={handleNewChat}
                disabled={isLoading || isUploading}
              >
                New Chat
              </button>
              <button
                type="button"
                className="button button--secondary"
                onClick={handleClearConversation}
                disabled={isLoading || isUploading || messages.length === 0}
              >
                Clear conversation
              </button>
              <button
                type="button"
                className="button button--danger"
                onClick={handleOpenClearRag}
                disabled={isLoading || isUploading || isClearingRag}
                title="Remove all uploaded files and indexed RAG information"
              >
                {isClearingRag ? 'Removing RAG...' : 'Remove RAG data'}
              </button>
            </div>
          </div>
        </header>

        <nav className="view-tabs" role="tablist" aria-label="Views">
          <button
            type="button"
            role="tab"
            id="chat-tab"
            aria-selected={activeTab === 'chat'}
            aria-controls="chat-panel"
            className={`view-tab${activeTab === 'chat' ? ' is-active' : ''}`}
            onClick={() => setActiveTab('chat')}
          >
            Chat
          </button>
          <button
            type="button"
            role="tab"
            id="library-tab"
            aria-selected={activeTab === 'library'}
            aria-controls="library-panel"
            className={`view-tab${activeTab === 'library' ? ' is-active' : ''}`}
            onClick={() => setActiveTab('library')}
          >
            Library
          </button>
          <button
            type="button"
            role="tab"
            id="calendar-tab"
            aria-selected={activeTab === 'calendar'}
            aria-controls="calendar-panel"
            className={`view-tab${activeTab === 'calendar' ? ' is-active' : ''}`}
            onClick={() => setActiveTab('calendar')}
          >
            Calendar
          </button>
        </nav>

        {activeTab === 'chat' ? (
          <div
            className="chat-panel"
            id="chat-panel"
            role="tabpanel"
            aria-labelledby="chat-tab"
          >
            <ChatWindow messages={messages} isLoading={isLoading} />

            <footer className="chat-footer">
              <ChatInput
                key={inputKey}
                onSend={handleSendMessage}
                isLoading={isLoading}
                isUploading={isUploading}
              />
            </footer>
          </div>
        ) : activeTab === 'library' ? (
          <div
            className="library-panel"
            id="library-panel"
            role="tabpanel"
            aria-labelledby="library-tab"
          >
            <LibraryView />
          </div>
        ) : (
          <div
            className="calendar-panel"
            id="calendar-panel"
            role="tabpanel"
            aria-labelledby="calendar-tab"
          >
            <CalendarView />
          </div>
        )}
      </div>

      {isClearRagDialogOpen && (
        <ClearRagDialog
          isClearing={isClearingRag}
          onCancel={handleCancelClearRag}
          onConfirm={handleConfirmClearRag}
        />
      )}

      {duplicateFilePrompt && (
        <DuplicateFileDialog
          duplicate={duplicateFilePrompt}
          onCancel={() => resolveDuplicateUploadDecision(false)}
          onConfirm={() => resolveDuplicateUploadDecision(true)}
        />
      )}

      {uploadProgress && !duplicateFilePrompt && (
        <UploadProgressDialog
          progress={uploadProgress}
          onCancel={handleCancelUpload}
        />
      )}
    </div>
  );
}

export default App;
