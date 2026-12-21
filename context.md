# Object
Create a basic chatbot which can answer questions if asked, No chat history or need of storing any other data to it. Use a virtual environment as well for managing the liberary 

# README.md
Explain how to run the project locally step by step.
specify which APIs and envs are required and where are they specifiend other then .env

# Progress handover
use AGENTS.md and Progress.md for keeping the record of the project and if the previous agent handover the project to the next agent this file will be the first that it can refer to.

# Technology Stack

## Frontend
React
Vite
JavaScript
CSS
Fetch API for backend communication

## Backend
Python
FastAPI
Uvicorn
HTTPX
python-dotenv
Pydantic

# Folder structure 
Create the following project structure:

basic-ai-chatbot/
│
├── backend/
│   │
│   ├── venv/
│   │
│   ├── app/
│   │   ├── init.py
│   │   │
│   │   ├── main.py
│   │   │
│   │   ├── routes/
│   │   │   ├── init.py
│   │   │   └── chat.py
│   │   │
│   │   ├── services/
│   │   │   ├── init.py
│   │   │   └── ai_service.py
│   │   │
│   │   ├── schemas/
│   │   │   ├── init.py
│   │   │   └── chat.py
│   │   │
│   │   └── config.py
│   │
│   ├── .env
│   ├── .env.example
│   ├── .gitignore
│   └── requirements.txt
│
├── frontend/
│   │
│   ├── public/
│   │
│   ├── src/
│   │   ├── components/
│   │   │   ├── ChatWindow.jsx
│   │   │   ├── Message.jsx
│   │   │   └── ChatInput.jsx
│   │   │
│   │   ├── services/
│   │   │   └── chatService.js
│   │   │
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── App.css
│   │
│   ├── index.html
│   └── package.json
│
└── README.md

Do not create unnecessary files or folders.

# Frontend
Create a simple, modern chatbot interface.
Clean layout.
Central chat area.
User messages aligned right.
AI messages aligned left.
Input area fixed at the bottom.
Loading indicator while waiting for AI.
New Chat button.
Clear conversation button.


Avoid unnecessary animations and complicated design systems.

# Development rules 
Do not overengineer.
Do not introduce a database.
Do not implement RAG, embeddings, vector databases, agents, or MCP.
Do not introduce authentication.
Do not use locally hosted LLMs.
Do not put AI API logic inside FastAPI route handlers.
Keep frontend and backend independent.
Use readable variable and function names.
Follow basic Python and React best practices.
Handle errors explicitly.
Do not create unnecessary abstractions.
Do not install dependencies without a reason.