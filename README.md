# J.A.R.V.I.S. — Personal AI Assistant

A personal AI assistant built with **Python**, **FastAPI**, **Google Gemini**, **DuckDuckGo Web Search**, and **Voice Recognition / Text-to-Speech** — available as both an interactive **web live demo** and a **Windows desktop / CLI assistant**.

<p align="center">
  <a href="https://jarvis-ai-assistant-u9nb.onrender.com" target="_blank">
    <img src="https://img.shields.io/badge/LIVE%20DEMO-Click%20to%20Launch%20J.A.R.V.I.S.-00D9FF?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Click to See Live Demo" />
  </a>
</p>

<p align="center">
  <a href="https://jarvis-ai-assistant-u9nb.onrender.com" target="_blank"><strong>👉 Click here to see the Live Demo</strong></a>
</p>

---

## Live Demo Features

The web agent (`web_app.py` + `static/`) brings every JARVIS capability to any browser:

- **Interactive Chat & Arc Reactor HUD** — Dark futuristic interface with live status animations (Idle / Listening / Thinking / Speaking)
- **Built-in Demo Mode** — Works immediately with zero setup and no API key required
- **Bring Your Own Gemini API Key** — Visitors can paste their own free [Google AI Studio](https://aistudio.google.com/apikey) key in **Settings** (stored only in their browser's `localStorage`; your personal key is never exposed)
- **Live Web Search** — Real-time DuckDuckGo search (`ddgs`) with clickable source links and automatic detection of current-events questions
- **Browser Voice Control** — Hands-free voice input (Speech Recognition) and spoken replies (Text-to-Speech) with `START VOICE` / `STOP` / `Esc` controls
- **Private Memory & Task Manager** — Save, search, complete, and delete memories and tasks right in the side panel or via slash commands (isolated per visitor in `localStorage`)
- **Dedicated Coding Assistant Mode** — Beginner-friendly code generation, explanation, and debugging via `/code` or the **Code** tab

---

## Available Slash Commands

| Command | Description |
| :--- | :--- |
| `/remember category \| information` | Save a personal memory |
| `/memories` | List all saved memories |
| `/find keyword` | Search saved memories |
| `/search question` | Run a live DuckDuckGo web search |
| `/addtask title \| description \| YYYY-MM-DD` | Add a new task |
| `/tasks` | View all tasks |
| `/done task_id` | Mark a task as completed |
| `/deletetask task_id` | Delete a task |
| `/code programming question` | Switch to expert coding mode |
| `/help` | Display all available commands |

---

## Deploy Your Live Demo (Free)

### Option 1 — Render (Recommended, Zero Docker Setup)

1. Push this project to a GitHub repository.
2. Sign in to [Render](https://render.com) → **New +** → **Blueprint** (or **Web Service**).
3. Connect your GitHub repo — Render detects [`render.yaml`](render.yaml) automatically:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn web_app:app --host 0.0.0.0 --port $PORT`
   - **Health Check:** `/api/health`
4. Click **Apply** and wait ~1–2 minutes for your public `https://*.onrender.com` URL.
5. Replace `https://YOUR-LIVE-DEMO-URL` in this `README.md` with your live Render URL, commit, and push!

### Option 2 — Hugging Face Spaces (Docker)

1. Create a new Space on [Hugging Face Spaces](https://huggingface.co/spaces) and choose **Docker** as the SDK.
2. Upload or push this repo (it includes [`Dockerfile`](Dockerfile), configured for port `7860`).
3. Wait for the build to finish and copy your Space URL into the **Live Demo** badge above.

> No server environment variables are required for the public live demo — visitors can use **Demo Mode** immediately or plug in their own Gemini API key in **Settings**.

---

## Run Locally

### 1. Web Agent (Live Demo UI)

```bash
pip install -r requirements.txt
uvicorn web_app:app --reload
```

Open `http://127.0.0.1:8000` in your browser (Chrome or Edge recommended for full voice support).

### 2. Windows Desktop GUI / CLI / Voice Assistant

1. Install desktop dependencies (includes microphone & offline TTS support):

   ```bash
   pip install -r requirements-desktop.txt
   ```

2. Copy `.env.example` to `.env` and add your Gemini API key:

   ```bash
   GEMINI_API_KEY=your_gemini_api_key_here
   ```

3. Run any desktop mode:
   - **Tkinter GUI:** `python jarvis_gui.py` (or double-click `Start_JARVIS.bat`)
   - **CLI Assistant (SQLite memory + tasks):** `python main.py`
   - **Voice Console Assistant:** `python voice_assistant.py`

---

## Project Structure

```text
JARVIS/
├── web_app.py              # FastAPI backend for the live web demo
├── static/
│   ├── index.html          # J.A.R.V.I.S. web interface
│   ├── style.css           # Dark HUD & Arc Reactor styling
│   └── app.js              # Chat, Web Speech API voice, localStorage memory/tasks
├── web_search.py           # Live DuckDuckGo search helper (shared by web & desktop)
├── jarvis_gui.py           # Desktop Tkinter GUI assistant
├── main.py                 # CLI assistant with SQLite memory & tasks
├── voice_assistant.py      # Console voice assistant
├── config.py               # Loads GEMINI_API_KEY from .env (desktop/CLI only)
├── memory/                 # SQLite memory database & manager (CLI)
├── tasks/                  # SQLite task database & manager (CLI)
├── Dockerfile              # Docker config for Hugging Face Spaces / cloud hosts
├── render.yaml             # Render 1-click deployment blueprint
├── requirements.txt        # Web demo Python dependencies
├── requirements-desktop.txt# Windows desktop voice/GUI dependencies
├── .env.example            # Environment variable template
└── .gitignore              # Keeps .env and *.db out of GitHub
```

---

## Privacy & Security

- **`.env` and `*.db` files are gitignored** so your personal Gemini API key and local SQLite data are never committed to GitHub.
- The public web backend (`web_app.py`) **never reads `config.py` or `.env`** — it only uses a visitor's own API key when they explicitly provide one in **Settings**, and never logs or persists it on the server.
- All web demo memories, tasks, and optional API keys stay isolated inside each visitor's own browser `localStorage`.
