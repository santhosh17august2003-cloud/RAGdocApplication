# Simple RAG Application

A full-stack local RAG-style document Q&A app built with Django, React, MySQL, and JWT authentication.

The app does not call any external AI API. Answers are extracted only from the uploaded document text using local chunk retrieval and sentence ranking.

## Features

- JWT authentication with access and refresh tokens
- Register, login, logout, and automatic token refresh in the frontend
- Upload `.txt`, `.pdf`, and `.docx` files
- Store documents and chunks in MySQL
- Ask questions against one selected document
- Refuses questions when no relevant document text is found

## Project Structure

```text
backend/   Django REST API
frontend/  React + Vite app
flet_app/  Optional Flet client for desktop, web, and mobile
```

## Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Create a MySQL database. If you use the default `backend/.env.example` values:

```sql
CREATE DATABASE chat_rag_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

Update `backend/.env` with your real MySQL username and password, then run:

```powershell
python manage.py migrate
python manage.py runserver 8001
```

If you see `Access denied for user 'root'@'localhost' (using password: NO)`, Django is not reading a real password. Make sure the file is named `backend/.env`, not only `.env.example`.

## Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL, usually `http://localhost:5173`.

The frontend is configured through `frontend/.env`:

```text
VITE_API_BASE=http://localhost:8001/api
```

If you change the Django port, update that value and restart the React dev server.

## Flet Client

The Flet client uses the same Django REST API, JWT tokens, MySQL data, and RAG answers. Install and run it from the project root:

```powershell
cd flet_app
python -m pip install -r requirements.txt
$env:RAG_API_BASE="http://localhost:8001/api"
flet run app.py
```

Run it in a browser with `flet run --web app.py`. Build a mobile package with `flet build apk` or `flet build ipa` according to the Flet platform requirements.

For Android/iOS, `localhost` means the phone itself. Use the computer's LAN IP instead and start Django on all interfaces:

```powershell
$env:RAG_API_BASE="http://192.168.1.10:8001/api"
cd backend
python manage.py runserver 0.0.0.0:8001
```

Replace `192.168.1.10` with the computer IP shown by `ipconfig`. Keep the phone and computer on the same network.

## API Summary

- `POST /api/auth/register/`
- `POST /api/auth/token/`
- `POST /api/auth/token/refresh/`
- `GET /api/documents/`
- `POST /api/documents/upload/`
- `DELETE /api/documents/<id>/`
- `POST /api/chat/`

## Common Local Issue

If the browser shows `Failed to fetch` and DevTools shows `Disallowed CORS origin` from `localhost:8000`, another backend is already running on port `8000`. Run this Django backend on port `8001` instead:

```powershell
cd backend
python manage.py runserver 8001
```
