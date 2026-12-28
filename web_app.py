"""
J.A.R.V.I.S. - Web Agent Backend (FastAPI)

Public live-demo backend combining all features of the JARVIS project:
- Always-on web research in active mode: searches the web, fetches & processes
  top pages, and synthesizes direct answers with source links
- Conversational AI powered by the visitor's own Gemini API key (never reads server .env)
- Smart built-in Demo Mode with extractive answer synthesis from live web content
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

from web_search import research_web, search_web


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

DEFAULT_MODEL = "gemini-3.5-flash-lite"
ALLOWED_MODELS = {
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
}

GREETING_PHRASES = {
    "hi", "hello", "hey", "yo", "sup", "hola", "namaste",
    "good morning", "good afternoon", "good evening", "good night",
    "thanks", "thank you", "thx", "bye", "goodbye", "see you", "ok", "okay",
}

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "what", "who", "whom", "whose", "which", "where", "when", "why", "how",
    "do", "does", "did", "can", "could", "should", "would", "will", "shall",
    "have", "has", "had", "in", "on", "at", "to", "for", "of", "with", "by",
    "from", "as", "about", "into", "through", "over", "after", "before",
    "tell", "me", "give", "show", "explain", "define", "find", "search",
    "please", "you", "your", "my", "i", "it", "this", "that", "these", "those",
    "and", "or", "but", "if", "so", "than", "then", "also", "very", "just",
}

BOILERPLATE_HINTS = (
    "cookie", "privacy policy", "terms of service", "sign in", "log in",
    "subscribe", "newsletter", "all rights reserved", "javascript is disabled",
    "enable javascript", "accept all", "advertisement", "click here",
)


app = FastAPI(
    title="J.A.R.V.I.S. Personal AI Assistant",
    description="Web live demo for the JARVIS AI assistant with always-on web research, voice, memory, tasks, and coding mode.",
    version="1.1.0",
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
    source: str = "web"


class ChatResponse(BaseModel):
    reply: str
    voice_text: str
    used_search: bool = False
    pages_processed: int = 0
    sources: list[SearchResult] = Field(default_factory=list)
    mode_used: str = "chat"
    engine: Literal["gemini", "web_agent", "demo", "local"] = "local"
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


def _is_pure_greeting(text: str) -> bool:
    normalized = re.sub(r"[^\w\s]", "", text.lower()).strip()
    return normalized in GREETING_PHRASES


def _is_local_meta_question(text: str) -> bool:
    q = re.sub(r"[^\w\s]", "", text.lower()).strip()
    patterns = (
        "who are you", "what can you do", "what are your features",
        "what do you remember", "remember about me", "my memories",
        "my tasks", "show my tasks", "list my tasks",
        "what time is it", "current time", "todays date", "today date", "what is the date",
    )
    return any(p in q for p in patterns)


def _should_process_web(question: str, active_mode: str) -> bool:
    """In active mode (chat or search), process the web for every real question."""
    if active_mode == "search":
        return True
    if active_mode == "code":
        return False
    if _is_pure_greeting(question) or _is_local_meta_question(question):
        return False
    return len(question.strip()) >= 3


def _tokenize_keywords(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {t for t in tokens if len(t) > 1 and t not in STOP_WORDS}


def _strip_snippet_date_prefix(text: str) -> str:
    cleaned = re.sub(
        r"^(?:[A-Z][a-z]+\s+\d{1,2},\s+\d{4}|\d+\s+(?:second|minute|hour|day|week|month|year)s?\s+ago)\s*[-–—·•\u00b7]\s*",
        "",
        text.strip(),
    )
    return cleaned.strip()


def _split_sentences(text: str) -> list[str]:
    cleaned = _strip_snippet_date_prefix(re.sub(r"\s+", " ", (text or "")).strip())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [_strip_snippet_date_prefix(p) for p in parts if len(p.strip()) >= 35]


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _normalize_for_dedupe(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()[:90]


def synthesize_web_answer(
    question: str,
    sources: list[SearchResult],
    page_excerpts: list[dict[str, str]],
) -> str:
    """
    Build a concise, direct, readable answer from live search snippets and
    fetched webpage excerpts (used in active mode when no Gemini API key is set).
    """
    keywords = _tokenize_keywords(question)
    q_phrase = " ".join(re.findall(r"[a-z0-9]+", question.lower()))

    candidates: list[tuple[float, str, str]] = []
    seen_sentences: set[str] = set()

    def add_candidate(sentence: str, source_type: str, title: str) -> None:
        s = sentence.strip()
        if len(s) < 35 or len(s) > 360:
            return
        low = s.lower()
        if any(bad in low for bad in BOILERPLATE_HINTS):
            return
        norm = _normalize_for_dedupe(s)
        if not norm or norm in seen_sentences:
            return
        seen_sentences.add(norm)

        s_words = _tokenize_keywords(s)
        overlap = len(keywords & s_words) / max(len(keywords), 1) if keywords else 0.5
        if keywords and overlap == 0 and source_type not in ("instant_answer", "wikipedia"):
            return

        score = overlap * 10.0
        if q_phrase and len(q_phrase) >= 6 and q_phrase in low:
            score += 4.0
        if source_type == "instant_answer":
            score += 5.0
        elif source_type == "wikipedia":
            score += 3.5
        elif source_type == "web":
            score += 2.0
        elif source_type == "news":
            score += 2.5
        elif source_type == "page":
            score += 1.5

        if 60 <= len(s) <= 240:
            score += 1.0

        candidates.append((score, s, title))

    # 1. Add snippets from search providers
    for src in sources:
        if src.source == "news":
            headline = src.description or src.title
            if headline:
                date_prefix = f"({src.date}) " if src.date else ""
                candidates.append((4.0 if len(candidates) < 3 else 2.5, f"{date_prefix}{headline}", src.title))
            continue
        for sent in _split_sentences(src.description):
            add_candidate(sent, src.source, src.title)

    # 2. Add sentences extracted directly from fetched live web pages
    for page in page_excerpts:
        for sent in _split_sentences(page.get("text", "")):
            add_candidate(sent, "page", page.get("title", ""))

    # Sort best-matching sentences first and pick top non-redundant ones
    candidates.sort(key=lambda item: item[0], reverse=True)

    news_items = [s for s in sources if s.source == "news"]
    if len(news_items) >= 2:
        lines = [f"Here are the **latest live news headlines** for **\"{question}\"**:", ""]
        for idx, s in enumerate(news_items[:5], start=1):
            date_note = f" *({s.date})*" if s.date else ""
            if s.link:
                lines.append(f"{idx}. [{s.title}]({s.link}){date_note}")
            else:
                lines.append(f"{idx}. **{s.title}**{date_note}")
        lines.append("")
        lines.append("_Processed live from the web. Add your own Gemini API key in Settings for deeper AI synthesis._")
        return "\n".join(lines)

    picked: list[str] = []
    picked_word_sets: list[set[str]] = []
    for _, sent, _ in candidates:
        if len(picked) >= 4:
            break
        s_words = _tokenize_keywords(sent)
        # Skip near-duplicate sentences across different sites
        if any(_jaccard_similarity(s_words, existing_words) > 0.6 for existing_words in picked_word_sets):
            continue
        picked.append(sent)
        picked_word_sets.append(s_words)

    if not picked:
        # Graceful fallback listing raw results
        lines = [f"Here are the top live web results for **\"{question}\"**:", ""]
        for idx, s in enumerate(sources[:5], start=1):
            desc = s.description[:220] + ("..." if len(s.description) > 220 else "")
            label = f"[{s.title or 'Source'}]({s.link})" if s.link else (s.title or "Source")
            lines.append(f"{idx}. **{label}** — {desc}")
        return "\n".join(lines)

    answer_paragraph = " ".join(picked)
    pages_note = (
        f" and analyzed {len(page_excerpts)} web page{'s' if len(page_excerpts) != 1 else ''}"
        if page_excerpts else ""
    )

    lines = [
        answer_paragraph,
        "",
        f"_Answer processed from {len(sources)} live web source{'s' if len(sources) != 1 else ''}{pages_note}. Add your own Gemini API key in Settings for full conversational AI synthesis._",
    ]
    return "\n".join(lines)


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


def generate_local_reply(
    question: str,
    mode: str,
    memories: list[MemoryItem],
    tasks: list[TaskItem],
) -> str:
    """Handle greetings, meta-questions, and coding demo without needing search."""
    q = question.lower().strip()
    now = datetime.now()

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

    if _is_pure_greeting(question):
        return (
            "Hello! I am **J.A.R.V.I.S.**, ready in **Active Web Mode**.\n\n"
            "Ask me **any question** (by text or voice) and I will automatically search and process the web to answer you with live sources!\n"
            "You can also use `/remember`, `/addtask`, `/code`, or `/help`."
        )

    if "time" in q and ("what" in q or "current" in q or "now" in q):
        return f"The server time is currently **{now.strftime('%I:%M %p')}** on **{now.strftime('%d %B %Y')}**."

    if "date" in q and ("what" in q or "today" in q):
        return f"Today's date is **{now.strftime('%A, %d %B %Y')}**."

    if "who are you" in q or "what can you do" in q or "your features" in q:
        return (
            "I am **J.A.R.V.I.S.**, a personal AI assistant powered by FastAPI, multi-provider live web research, Web Speech API voice, and optional Google Gemini AI.\n\n"
            "- **Active Web Mode**: every question automatically searches & processes live web pages to answer you\n"
            "- **Memory & Tasks**: private browser storage (`/remember`, `/addtask`, `/memories`, `/tasks`)\n"
            "- **Voice Mode**: speak questions and hear replies aloud (`START VOICE`)\n"
            "- **Coding Mode**: `/code` with your Gemini API key\n\n"
            f"You currently have **{len(memories)}** saved memor{'y' if len(memories) == 1 else 'ies'} and **{len(tasks)}** task{'s' if len(tasks) != 1 else ''} in this browser."
        )

    if "memory" in q or "memories" in q or "remember about me" in q:
        if memories:
            return "Here is what I currently remember about you:\n\n" + format_memories(memories)
        return "You haven't saved any memories yet. Try `/remember Goal | Launch my JARVIS demo` or use the **Memory** tab!"

    if "task" in q or "todo" in q:
        if tasks:
            return "Here are your current tasks:\n\n" + format_tasks(tasks)
        return "Your task list is empty. Try `/addtask Deploy demo | Push to GitHub | 2026-12-31` or use the **Tasks** tab!"

    return (
        "I couldn't retrieve live web results for that query right now. "
        "Please try rephrasing your question, or add your own Gemini API key in **Settings**."
    )


def build_response(
    reply: str,
    used_search: bool = False,
    pages_processed: int = 0,
    sources: Optional[list[SearchResult]] = None,
    mode_used: str = "chat",
    engine: Literal["gemini", "web_agent", "demo", "local"] = "local",
    action: Optional[dict[str, Any]] = None,
) -> ChatResponse:
    return ChatResponse(
        reply=reply,
        voice_text=clean_text_for_voice(reply),
        used_search=used_search,
        pages_processed=pages_processed,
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
            "- Just ask **any question** — JARVIS automatically searches & processes the web!\n"
            "- `/remember category | information` — Save a personal memory\n"
            "- `/memories` — View all saved memories\n"
            "- `/find keyword` — Search your saved memories\n"
            "- `/search question` — Force live web search & page processing\n"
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
        "web_research": "always-on in active mode",
        "default_model": DEFAULT_MODEL,
        "available_models": sorted(ALLOWED_MODELS),
    }


@app.post("/api/search", response_model=list[SearchResult])
def api_search(req: SearchRequest):
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")
    raw = search_web(query, max_results=req.max_results)
    return [
        SearchResult(
            title=str(item.get("title", "")).strip(),
            description=str(item.get("description", "")).strip(),
            link=str(item.get("link", "")).strip(),
            date=str(item.get("date", "")).strip(),
            source=str(item.get("source", "web")).strip(),
        )
        for item in raw
    ]


@app.post("/api/chat", response_model=ChatResponse)
def api_chat(req: ChatRequest):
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

    # Always research & process the web in active mode for real questions
    sources: list[SearchResult] = []
    page_excerpts: list[dict[str, str]] = []
    should_search = _should_process_web(question, active_mode)
    if should_search:
        research = research_web(question, max_results=6, fetch_pages=3)
        sources = [
            SearchResult(
                title=str(item.get("title", "")).strip(),
                description=str(item.get("description", "")).strip(),
                link=str(item.get("link", "")).strip(),
                date=str(item.get("date", "")).strip(),
                source=str(item.get("source", "web")).strip(),
            )
            for item in research.get("sources", [])
        ]
        page_excerpts = research.get("page_excerpts", [])

    user_api_key = (req.api_key or "").strip()
    use_demo = req.demo_mode or not user_api_key

    if use_demo:
        if sources:
            answer = synthesize_web_answer(question, sources, page_excerpts)
            return build_response(
                reply=answer,
                used_search=True,
                pages_processed=len(page_excerpts),
                sources=sources,
                mode_used=active_mode,
                engine="web_agent",
            )
        local_reply = generate_local_reply(question, active_mode, req.memories, req.tasks)
        return build_response(
            reply=local_reply,
            used_search=False,
            pages_processed=0,
            sources=[],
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
        f"Title: {s.title}\nDate: {s.date}\nLink: {s.link}\nSummary: {s.description}"
        for s in sources
    )
    pages_context = "\n\n".join(
        f"Page: {p.get('title', '')}\nURL: {p.get('link', '')}\nExtracted Content: {p.get('text', '')[:1600]}"
        for p in page_excerpts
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
    elif should_search and (search_context or pages_context):
        prompt = f"""
You are JARVIS, a personal AI assistant.
Today's date is {current_date}.

The user asked a question in active mode. Process the live web search results and extracted web page content below to give a clear, accurate, direct answer.

User question:
{question}

Live search results:
{search_context}

Extracted web page content:
{pages_context or "No full page extracts needed."}

Saved user memories:
{memory_context}

Previous conversation:
{history_text}

Instructions:
1. Answer directly and accurately using the provided web information.
2. Synthesize facts clearly in simple, natural language.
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

User message:
{question}
"""

    try:
        answer = call_gemini(prompt, user_api_key, req.model)
        return build_response(
            reply=answer,
            used_search=bool(sources),
            pages_processed=len(page_excerpts),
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
