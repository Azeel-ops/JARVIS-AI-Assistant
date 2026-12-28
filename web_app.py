"""
J.A.R.V.I.S. - Web Agent Backend (FastAPI)

Public live-demo backend combining all features of the JARVIS project:
- Conversational AI powered by the visitor's own Gemini API key (never reads server .env)
- Built-in interactive Demo Mode (live DuckDuckGo web search, memories, tasks, sample AI replies)
- Real-time web search via DuckDuckGo (web_search.py)
- Slash commands matching main.py (/remember, /memories, /find, /search, /addtask, /tasks, /done, /deletetask, /code, /help)
- Browser voice support (Web Speech API STT & TTS) via the frontend UI
- Isolated per-visitor memories & tasks stored in the visitor's browser localStorage
"""

from datetime import datetime
from pathlib import Path
import re
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from pydantic import BaseModel, Field

from web_search import search_web


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

DEFAULT_MODEL = "gemini-3.5-flash-lite"
ALLOWED_MODELS = {
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
}

WEB_SEARCH_KEYWORDS = [
    "today", "yesterday", "tomorrow", "latest", "current", "currently",
    "recent", "now", "news", "weather", "price", "score", "result",
    "live", "updated", "this year", "this month", "this week", "upcoming",
    "2025", "2026", "2027", "2028", "who is", "what happened",
    "statistics", "updates", "schedule", "match", "election", "trending",
    "available", "cricket", "century", "centuries", "record", "ranking",
    "who won", "how many", "stock", "gold", "president", "prime minister",
]


app = FastAPI(
    title="J.A.R.V.I.S. Personal AI Assistant",
    description="Web live demo for the JARVIS AI assistant with voice, web search, memory, tasks, and coding mode.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# -----------------------------
# MODELS
# -----------------------------

class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(default="", max_length=4000)


class MemoryItem(BaseModel):
    id: int
    category: str = Field(default="General", max_length=120)
    information: str = Field(default="", max_length=1000)


class TaskItem(BaseModel):
    id: int
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=1000)
    due_date: str = Field(default="", max_length=40)
    status: str = Field(default="Pending", max_length=40)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    mode: Literal["chat", "search", "code"] = "chat"
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    memories: list[MemoryItem] = Field(default_factory=list, max_length=200)
    tasks: list[TaskItem] = Field(default_factory=list, max_length=200)
    api_key: Optional[str] = Field(default=None, max_length=300)
    model: str = Field(default=DEFAULT_MODEL, max_length=80)
    demo_mode: bool = False


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=300)
    max_results: int = Field(default=6, ge=1, le=10)


class SearchResult(BaseModel):
    title: str
    description: str
    link: str
    date: str = ""


class ChatResponse(BaseModel):
    reply: str
    voice_text: str
    used_search: bool = False
    sources: list[SearchResult] = Field(default_factory=list)
    mode_used: str = "chat"
    engine: Literal["gemini", "demo", "local"] = "local"
    action: Optional[dict[str, Any]] = None


# -----------------------------
# HELPERS
# -----------------------------

def clean_text_for_voice(text: str) -> str:
    """Remove Markdown and decorative symbols so TTS reads answers naturally."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"```[\s\S]*?```", " code snippet omitted. ", text)
    text = text.replace("`", "")
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"__(.*?)__", r"\1", text)
    text = text.replace("*", "").replace("_", "")
    text = re.sub(r"[#@|~^=<>]", " ", text)
    text = re.sub(r"[•▪◦◆■►]", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", ". ", text)
    return text.strip()


def needs_web_search(question: str) -> bool:
    q = question.lower()
    return any(word in q for word in WEB_SEARCH_KEYWORDS)


def run_web_search(query: str, max_results: int = 6) -> list[SearchResult]:
    raw_results = search_web(query, max_results=max_results)
    sources: list[SearchResult] = []
    for item in raw_results or []:
        if isinstance(item, dict):
            sources.append(SearchResult(
                title=str(item.get("title", "")).strip(),
                description=str(item.get("description", "")).strip(),
                link=str(item.get("link", "")).strip(),
                date=str(item.get("date", "")).strip(),
            ))
    return sources


def format_memories(memories: list[MemoryItem]) -> str:
    if not memories:
        return "No personal memories saved yet."
    return "\n".join(f"{m.category}: {m.information}" for m in memories)


def format_tasks(tasks: list[TaskItem]) -> str:
    if not tasks:
        return "No tasks saved yet."
    lines = []
    for t in tasks:
        due = f" (Due: {t.due_date})" if t.due_date else ""
        desc = f" — {t.description}" if t.description else ""
        lines.append(f"- [#{t.id}] **{t.title}**{desc}{due} [{t.status}]")
    return "\n".join(lines)


def sanitize_error(error: Exception, api_key: str) -> str:
    msg = str(error)
    if api_key and api_key in msg:
        msg = msg.replace(api_key, "[REDACTED]")
    lowered = msg.lower()
    if "api_key" in lowered or "api key" in lowered or "401" in lowered or "403" in lowered:
        return "Invalid or unauthorized Gemini API key. Check your key in Settings, or switch to Demo Mode."
    if "429" in lowered or "quota" in lowered or "rate" in lowered:
        return "Gemini API rate limit or quota reached for this key. Please wait a moment or try Demo Mode."
    return f"Gemini request failed: {msg[:240]}"


def generate_demo_reply(
    question: str,
    mode: str,
    sources: list[SearchResult],
    memories: list[MemoryItem],
    tasks: list[TaskItem],
) -> str:
    """Interactive fallback when visitor has not added a Gemini API key."""
    q = question.lower().strip()
    now = datetime.now()

    if sources:
        lines = [
            f"Here are the **live web search results** for \"{question}\":",
            "",
        ]
        for idx, s in enumerate(sources[:5], start=1):
            desc = s.description[:220] + ("..." if len(s.description) > 220 else "")
            link_md = f"[{s.title or 'Source'}]({s.link})" if s.link else (s.title or "Source")
            lines.append(f"{idx}. **{link_md}** — {desc}")
        lines.append("")
        lines.append(
            "_Demo Mode performed a real DuckDuckGo search. Add your free Gemini API key in Settings for synthesized AI answers._"
        )
        return "\n".join(lines)

    if mode == "code":
        return (
            "I'm currently in **Demo Mode**, so I can show you how JARVIS Coding Mode works with a quick example:\n\n"
            "```python\n"
            "def greet_user(name: str) -> str:\n"
            "    return f\"Hello, {name}! J.A.R.V.I.S. systems are online.\"\n\n"
            "if __name__ == \"__main__\":\n"
            "    print(greet_user(\"Developer\"))\n"
            "```\n\n"
            f"Your prompt was: *\"{question}\"*\n\n"
            "Add your own free **Gemini API key** in **Settings** to get live step-by-step code generation, debugging, and explanations."
        )

    if any(g in q for g in ("hello", "hi", "hey", "good morning", "good evening", "good afternoon")):
        return (
            "Hello! I am **J.A.R.V.I.S.**, running in **Interactive Demo Mode**.\n\n"
            "Even without an API key, you can try:\n"
            "- **Live Web Search**: ask about news/weather or run `/search latest AI news`\n"
            "- **Memory System**: `/remember Name | Your Name` or open the **Memory** tab\n"
            "- **Task Manager**: `/addtask Build portfolio | Deploy live demo | 2026-12-31` or open the **Tasks** tab\n"
            "- **Voice Mode**: click **START VOICE** to talk using your browser mic & speakers\n\n"
            "Whenever you're ready for full AI reasoning, click **Settings** and paste your own Gemini API key (stored only in your browser)."
        )

    if "time" in q and ("what" in q or "current" in q or "now" in q):
        return f"The server time is currently **{now.strftime('%I:%M %p')}** on **{now.strftime('%d %B %Y')}**."

    if "date" in q and ("what" in q or "today" in q):
        return f"Today's date is **{now.strftime('%A, %d %B %Y')}**."

    if "who are you" in q or "what can you do" in q or "help" in q:
        return (
            "I am **J.A.R.V.I.S.**, a personal AI assistant built with Python, FastAPI, Google Gemini, DuckDuckGo Search, and Web Speech API.\n\n"
            "My features include:\n"
            "- Conversational AI with short-term context\n"
            "- Automatic live web search with source citations\n"
            "- Personal memory storage (`/remember`, `/memories`, `/find`)\n"
            "- Task management (`/addtask`, `/tasks`, `/done`, `/deletetask`)\n"
            "- Dedicated Coding Assistant mode (`/code`)\n"
            "- Hands-free voice input & spoken replies\n\n"
            f"You currently have **{len(memories)}** saved memor{'y' if len(memories) == 1 else 'ies'} and **{len(tasks)}** task{'s' if len(tasks) != 1 else ''} in this browser."
        )

    if "memory" in q or "memories" in q or "remember about me" in q:
        if memories:
            return "Here is what I currently remember about you (from your browser storage):\n\n" + format_memories(memories)
        return "You haven't saved any memories yet. Try `/remember Goal | Launch my JARVIS demo` or use the **Memory** tab!"

    if "task" in q or "todo" in q:
        if tasks:
            return "Here are your current tasks:\n\n" + format_tasks(tasks)
        return "Your task list is empty. Try `/addtask Deploy demo | Push to GitHub | 2026-12-31` or use the **Tasks** tab!"

    return (
        f"Got your message: *\"{question}\"*\n\n"
        "I'm running in **Demo Mode** right now, so full Gemini AI reasoning is paused to keep the project owner's API key private.\n\n"
        "You can:\n"
        "1. Click **Settings** (top-right) and enter your own free [Gemini API key](https://aistudio.google.com/apikey) to unlock full AI answers.\n"
        "2. Try a **live web search** right now with `/search " + question[:60] + "`.\n"
        "3. Test **Memory**, **Tasks**, and **Voice** controls right away!"
    )


def build_response(
    reply: str,
    used_search: bool = False,
    sources: Optional[list[SearchResult]] = None,
    mode_used: str = "chat",
    engine: Literal["gemini", "demo", "local"] = "local",
    action: Optional[dict[str, Any]] = None,
) -> ChatResponse:
    return ChatResponse(
        reply=reply,
        voice_text=clean_text_for_voice(reply),
        used_search=used_search,
        sources=sources or [],
        mode_used=mode_used,
        engine=engine,
        action=action,
    )


def call_gemini(prompt: str, api_key: str, model: str) -> str:
    chosen_model = model if model in ALLOWED_MODELS else DEFAULT_MODEL
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=chosen_model,
        contents=prompt,
    )
    return response.text or "I could not generate an answer."


def handle_slash_command(req: ChatRequest) -> Optional[ChatResponse]:
    msg = req.message.strip()

    if msg.lower() == "/help":
        reply = (
            "### Available Commands\n"
            "- `/remember category | information` — Save a personal memory\n"
            "- `/memories` — View all saved memories\n"
            "- `/find keyword` — Search your saved memories\n"
            "- `/search question` — Search the web live via DuckDuckGo\n"
            "- `/addtask title | description | YYYY-MM-DD` — Add a task\n"
            "- `/tasks` — View all tasks\n"
            "- `/done task_id` — Mark a task as completed\n"
            "- `/deletetask task_id` — Delete a task\n"
            "- `/code programming question` — Ask in expert coding mode\n"
            "- `/help` — Show this command list"
        )
        return build_response(reply, mode_used="command", engine="local")

    if msg.startswith("/remember "):
        details = msg[len("/remember "):]
        if "|" not in details:
            return build_response("Use: `/remember category | information`", mode_used="command", engine="local")
        category, info = [part.strip() for part in details.split("|", 1)]
        if not category or not info:
            return build_response("Both category and information are required. Use: `/remember category | information`", mode_used="command", engine="local")
        return build_response(
            f"Memory saved under **{category}**: {info}",
            mode_used="command",
            engine="local",
            action={"type": "add_memory", "category": category, "information": info},
        )

    if msg == "/memories":
        if not req.memories:
            return build_response("No memories saved yet. Try `/remember Name | Alex`.", mode_used="command", engine="local")
        lines = ["### Saved Memories"] + [f"- **{m.category}**: {m.information}" for m in req.memories]
        return build_response("\n".join(lines), mode_used="command", engine="local")

    if msg.startswith("/find "):
        keyword = msg[len("/find "):].strip().lower()
        matches = [
            m for m in req.memories
            if keyword in m.category.lower() or keyword in m.information.lower()
        ]
        if not matches:
            return build_response(f"No memories found matching **{keyword}**.", mode_used="command", engine="local")
        lines = [f"### Matching Memories for \"{keyword}\""] + [f"- **{m.category}**: {m.information}" for m in matches]
        return build_response("\n".join(lines), mode_used="command", engine="local")

    if msg.startswith("/addtask "):
        details = msg[len("/addtask "):]
        parts = [p.strip() for p in details.split("|")]
        if len(parts) < 1 or not parts[0]:
            return build_response("Use: `/addtask title | description | YYYY-MM-DD`", mode_used="command", engine="local")
        title = parts[0]
        description = parts[1] if len(parts) > 1 else ""
        due_date = parts[2] if len(parts) > 2 else ""
        due_note = f" (due **{due_date}**)" if due_date else ""
        return build_response(
            f"Task added: **{title}**{due_note}",
            mode_used="command",
            engine="local",
            action={"type": "add_task", "title": title, "description": description, "due_date": due_date},
        )

    if msg == "/tasks":
        if not req.tasks:
            return build_response("No tasks found. Try `/addtask Learn FastAPI | Build API | 2026-12-31`.", mode_used="command", engine="local")
        return build_response("### Your Tasks\n" + format_tasks(req.tasks), mode_used="command", engine="local")

    if msg.startswith("/done "):
        raw_id = msg[len("/done "):].strip()
        try:
            task_id = int(raw_id)
        except ValueError:
            return build_response("Use: `/done task_id` (numeric ID).", mode_used="command", engine="local")
        exists = any(t.id == task_id for t in req.tasks)
        if not exists:
            return build_response(f"Task **#{task_id}** not found.", mode_used="command", engine="local")
        return build_response(
            f"Task **#{task_id}** marked as **Completed**!",
            mode_used="command",
            engine="local",
            action={"type": "complete_task", "task_id": task_id},
        )

    if msg.startswith("/deletetask "):
        raw_id = msg[len("/deletetask "):].strip()
        try:
            task_id = int(raw_id)
        except ValueError:
            return build_response("Use: `/deletetask task_id` (numeric ID).", mode_used="command", engine="local")
        exists = any(t.id == task_id for t in req.tasks)
        if not exists:
            return build_response(f"Task **#{task_id}** not found.", mode_used="command", engine="local")
        return build_response(
            f"Task **#{task_id}** deleted.",
            mode_used="command",
            engine="local",
            action={"type": "delete_task", "task_id": task_id},
        )

    return None


# -----------------------------
# API ROUTES
# -----------------------------

@app.get("/api/health")
def health_check():
    return {
        "status": "online",
        "service": "JARVIS Web Agent",
        "default_model": DEFAULT_MODEL,
        "available_models": sorted(ALLOWED_MODELS),
    }


@app.post("/api/search", response_model=list[SearchResult])
def api_search(req: SearchRequest):
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")
    return run_web_search(query, max_results=req.max_results)


@app.post("/api/chat", response_model=ChatResponse)
def api_chat(req: ChatRequest):
    # Handle instant local slash commands first
    command_response = handle_slash_command(req)
    if command_response is not None:
        return command_response

    raw_message = req.message.strip()
    active_mode = req.mode
    question = raw_message

    if raw_message.startswith("/search "):
        active_mode = "search"
        question = raw_message[len("/search "):].strip()
        if not question:
            return build_response("Please enter a search question after `/search`.", mode_used="search", engine="local")
    elif raw_message.startswith("/code "):
        active_mode = "code"
        question = raw_message[len("/code "):].strip()
        if not question:
            return build_response("Please enter a programming question after `/code`.", mode_used="code", engine="local")

    should_search = active_mode == "search" or (active_mode == "chat" and needs_web_search(question))
    sources: list[SearchResult] = []
    if should_search:
        sources = run_web_search(question, max_results=6)

    user_api_key = (req.api_key or "").strip()
    use_demo = req.demo_mode or not user_api_key

    if use_demo:
        demo_reply = generate_demo_reply(question, active_mode, sources, req.memories, req.tasks)
        return build_response(
            reply=demo_reply,
            used_search=bool(sources),
            sources=sources,
            mode_used=active_mode,
            engine="demo",
        )

    current_date = datetime.now().strftime("%d %B %Y")
    history_text = "\n".join(
        f"{'User' if m.role == 'user' else 'JARVIS'}: {m.text}"
        for m in req.history[-10:]
    ) or "No prior conversation."
    memory_context = format_memories(req.memories)
    search_context = "\n\n".join(
        f"Title: {s.title}\nLink: {s.link}\nDescription: {s.description}"
        for s in sources
    )

    if active_mode == "code":
        prompt = f"""
You are JARVIS, an expert programming assistant.

Help the user with this programming request:
{question}

Previous conversation:
{history_text}

Instructions:
1. Explain in clear, beginner-friendly language.
2. Provide clean, well-formatted code blocks when requested.
3. Explain the code step by step.
4. Help identify and fix programming errors.
5. Never claim code has been executed or tested unless it has.
"""
    elif should_search and search_context:
        prompt = f"""
You are JARVIS, a personal AI assistant.
Today's date is {current_date}.

Answer using these live internet search results.

User question:
{question}

Search results:
{search_context}

Saved user memories:
{memory_context}

Previous conversation:
{history_text}

Instructions:
1. Summarize important information clearly and accurately.
2. Use simple, natural language.
3. Include relevant source links using Markdown format [Title](URL).
4. Do not invent facts or pretend outdated info is current.
"""
    else:
        prompt = f"""
You are JARVIS, a personal AI assistant.
Today's date is {current_date}.

Saved information about the user:
{memory_context}

Previous conversation:
{history_text}

Instructions:
1. Use saved personal information when relevant.
2. Do not invent personal information or facts.
3. Answer clearly, helpfully, and conversationally.
4. If web search was unavailable for a real-time fact, clearly mention that.

User message:
{question}
"""

    try:
        answer = call_gemini(prompt, user_api_key, req.model)
        return build_response(
            reply=answer,
            used_search=bool(sources),
            sources=sources,
            mode_used=active_mode,
            engine="gemini",
        )
    except Exception as error:
        safe_msg = sanitize_error(error, user_api_key)
        raise HTTPException(status_code=502, detail=safe_msg)


# -----------------------------
# STATIC FRONTEND
# -----------------------------

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(str(index_file))


if __name__ == "__main__":
    import os
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("web_app:app", host="0.0.0.0", port=port, reload=False)
