"""
Live web search and safe webpage content extractor for J.A.R.V.I.S.

Uses a multi-provider strategy so web search works reliably both on local PCs
and on cloud hosting (such as Render) where DuckDuckGo may rate-limit IPs:
1. DuckDuckGo via `ddgs`
2. DuckDuckGo Instant Answer API (JSON)
3. Wikipedia Search + Extracts API (JSON)
4. Google News RSS (XML) for current-events / news queries
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import html
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
from typing import Any
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from ddgs import DDGS


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36 JARVIS-Assistant/1.1"
)

WIKI_USER_AGENT = "JARVIS-AI-Assistant/1.1 (https://github.com/Azeel-ops/JARVIS-AI-Assistant)"

NEWS_HINTS = {
    "today", "yesterday", "tomorrow", "latest", "current", "currently",
    "recent", "now", "news", "weather", "price", "score", "result", "live",
    "updated", "2025", "2026", "2027", "2028", "happened", "update", "updates",
    "trending", "breaking", "election", "match", "stock", "gold", "cricket",
    "won", "schedule",
}


class _ReadableTextParser(HTMLParser):
    """Extract clean body text while skipping scripts, styles, and chrome."""

    SKIP_TAGS = {
        "script", "style", "noscript", "svg", "nav", "header",
        "footer", "aside", "form", "button", "select", "iframe",
    }

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self.SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            cleaned = re.sub(r"\s+", " ", data).strip()
            if len(cleaned) >= 20:
                self._chunks.append(cleaned)

    def get_text(self, max_chars: int = 2400) -> str:
        joined = " ".join(self._chunks)
        joined = re.sub(r"\s+", " ", joined).strip()
        return joined[:max_chars]


def _is_safe_public_url(url: str) -> bool:
    """Validate URL scheme and reject private/loopback/local IPs (SSRF protection)."""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        hostname = parsed.hostname.lower()
        if hostname in ("localhost", "localhost.localdomain"):
            return False
        addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        for entry in addr_info:
            ip = ipaddress.ip_address(entry[4][0])
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                return False
        return True
    except Exception:
        return False


def _http_get_bytes(url: str, timeout: float = 5.0, max_bytes: int = 200_000, user_agent: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent or USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(max_bytes)


def _strip_html(text: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def _is_news_query(question: str) -> bool:
    words = set(re.findall(r"[a-z0-9]+", question.lower()))
    return bool(words & NEWS_HINTS)


def _clean_search_query(question: str) -> str:
    """Strip common conversational prefixes for sharper encyclopedia/API hits."""
    q = question.strip().rstrip("?!.")
    q = re.sub(
        r"^(can you |could you |please |tell me |explain |define |search for |search |look up |find out )",
        "",
        q,
        flags=re.IGNORECASE,
    ).strip()
    return q or question.strip()


def _search_ddgs(question: str, max_results: int = 6) -> list[dict[str, str]]:
    try:
        raw = DDGS().text(question, max_results=max_results) or []
        results: list[dict[str, str]] = []
        for item in raw:
            link = str(item.get("href", "")).strip()
            title = str(item.get("title", "")).strip()
            body = str(item.get("body", "")).strip()
            if title or body:
                results.append({
                    "title": title,
                    "description": body,
                    "link": link,
                    "date": "",
                    "source": "web",
                })
        return results
    except Exception as error:
        print("DDGS search error:", error)
        return []


def _search_ddg_instant_answer(question: str) -> list[dict[str, str]]:
    try:
        query = _clean_search_query(question)
        encoded = urllib.parse.quote_plus(query)
        url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1&skip_disambig=1"
        data = json.loads(_http_get_bytes(url, timeout=4.5).decode("utf-8", errors="ignore"))

        results: list[dict[str, str]] = []
        abstract = str(data.get("AbstractText", "")).strip()
        if abstract:
            results.append({
                "title": str(data.get("Heading", "")).strip() or query,
                "description": abstract,
                "link": str(data.get("AbstractURL", "")).strip(),
                "date": "",
                "source": "instant_answer",
            })

        answer = str(data.get("Answer", "")).strip()
        if answer:
            results.append({
                "title": f"Direct Answer: {query}",
                "description": _strip_html(answer),
                "link": str(data.get("AbstractURL", "")).strip(),
                "date": "",
                "source": "instant_answer",
            })

        for topic in (data.get("RelatedTopics") or [])[:3]:
            if isinstance(topic, dict) and topic.get("Text"):
                results.append({
                    "title": str(topic.get("Text", "")).split(" - ")[0][:90].strip(),
                    "description": str(topic.get("Text", "")).strip(),
                    "link": str(topic.get("FirstURL", "")).strip(),
                    "date": "",
                    "source": "instant_answer",
                })
        return results
    except Exception as error:
        print("DDG IA error:", error)
        return []


def _search_wikipedia(question: str, max_results: int = 3) -> list[dict[str, str]]:
    try:
        query = _clean_search_query(question)
        query = re.sub(
            r"^(what is an?|what are|who is|who was|who invented|where is|when was|how does|how do|why is|why do)\s+",
            "",
            query,
            flags=re.IGNORECASE,
        ).strip() or _clean_search_query(question)

        encoded = urllib.parse.quote_plus(query)
        search_url = (
            "https://en.wikipedia.org/w/api.php"
            f"?action=query&list=search&srsearch={encoded}&format=json&srlimit={max_results}"
        )
        search_data = json.loads(
            _http_get_bytes(search_url, timeout=5.0, user_agent=WIKI_USER_AGENT).decode("utf-8", errors="ignore")
        )
        hits = search_data.get("query", {}).get("search", []) or []
        if not hits:
            return []

        page_ids = [str(h["pageid"]) for h in hits if "pageid" in h]
        extracts_by_id: dict[str, str] = {}
        if page_ids:
            ids_param = "|".join(page_ids)
            extract_url = (
                "https://en.wikipedia.org/w/api.php"
                f"?action=query&prop=extracts&exintro=1&explaintext=1&exsentences=4&pageids={ids_param}&format=json"
            )
            ext_data = json.loads(
                _http_get_bytes(extract_url, timeout=5.0, user_agent=WIKI_USER_AGENT).decode("utf-8", errors="ignore")
            )
            pages = ext_data.get("query", {}).get("pages", {}) or {}
            for pid, pinfo in pages.items():
                extracts_by_id[str(pid)] = re.sub(r"\s+", " ", str(pinfo.get("extract", ""))).strip()

        results: list[dict[str, str]] = []
        for h in hits:
            title = str(h.get("title", "")).strip()
            pid = str(h.get("pageid", ""))
            extract = extracts_by_id.get(pid) or _strip_html(str(h.get("snippet", "")))
            link = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}" if title else ""
            if title and extract:
                results.append({
                    "title": f"{title} — Wikipedia",
                    "description": extract,
                    "link": link,
                    "date": "",
                    "source": "wikipedia",
                })
        return results
    except Exception as error:
        print("Wikipedia search error:", error)
        return []


def _search_google_news_rss(question: str, max_results: int = 5) -> list[dict[str, str]]:
    try:
        query = _clean_search_query(question)
        encoded = urllib.parse.quote_plus(query)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
        xml_bytes = _http_get_bytes(url, timeout=5.0, max_bytes=250_000)
        root = ET.fromstring(xml_bytes)

        results: list[dict[str, str]] = []
        for item in root.findall("./channel/item")[:max_results]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            desc = _strip_html(item.findtext("description") or "")
            if title:
                results.append({
                    "title": title,
                    "description": desc or title,
                    "link": link,
                    "date": pub_date[:16] if pub_date else "",
                    "source": "news",
                })
        return results
    except Exception as error:
        print("Google News RSS error:", error)
        return []


def _dedupe_results(results: list[dict[str, str]], max_results: int) -> list[dict[str, str]]:
    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for item in results:
        key = (item.get("link") or item.get("title") or "").strip().lower().rstrip("/")
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= max_results:
            break
    return unique


def search_web(question: str, max_results: int = 8) -> list[dict[str, str]]:
    """
    Search multiple live web providers IN PARALLEL so answers are fast and
    dependable on both local PCs and cloud hosts (like Render).
    """
    query = (question or "").strip()
    if not query:
        return []

    news_query = _is_news_query(query)
    results_by_provider: dict[str, list[dict[str, str]]] = {}

    tasks = {
        "ddgs": lambda: _search_ddgs(query, max_results=max_results),
        "instant_answer": lambda: _search_ddg_instant_answer(query),
        "wikipedia": lambda: _search_wikipedia(query, max_results=3),
    }
    if news_query:
        tasks["news"] = lambda: _search_google_news_rss(query, max_results=min(6, max_results))

    with ThreadPoolExecutor(max_workers=len(tasks)) as executor:
        future_map = {executor.submit(fn): name for name, fn in tasks.items()}
        try:
            for fut in as_completed(future_map, timeout=7.0):
                name = future_map[fut]
                try:
                    results_by_provider[name] = fut.result() or []
                except Exception:
                    results_by_provider[name] = []
        except TimeoutError:
            # Keep whatever fast providers already finished instead of failing the request
            for fut, name in future_map.items():
                if name not in results_by_provider and fut.done():
                    try:
                        results_by_provider[name] = fut.result() or []
                    except Exception:
                        results_by_provider[name] = []

    combined: list[dict[str, str]] = []
    if news_query:
        # Put real recent news headlines first so users don't get generic category homepages
        combined.extend(results_by_provider.get("news", []))
        combined.extend(results_by_provider.get("ddgs", []))
        combined.extend(results_by_provider.get("instant_answer", []))
        combined.extend(results_by_provider.get("wikipedia", []))
    else:
        # For factual / general questions, combine authoritative direct answers + web
        combined.extend(results_by_provider.get("instant_answer", []))
        combined.extend(results_by_provider.get("wikipedia", [])[:2])
        combined.extend(results_by_provider.get("ddgs", []))
        combined.extend(results_by_provider.get("wikipedia", [])[2:])

    # Last-resort news fallback if everything else returned empty
    if not combined and not news_query:
        combined.extend(_search_google_news_rss(query, max_results=min(5, max_results)))

    return _dedupe_results(combined, max_results=max_results)


def fetch_page_excerpt(url: str, timeout: float = 3.5, max_chars: int = 2400) -> str:
    """Safely fetch and extract readable text from a public webpage."""
    if not url or not _is_safe_public_url(url):
        return ""
    lowered = url.lower()
    if "news.google.com/rss/" in lowered or lowered.endswith((".pdf", ".zip", ".png", ".jpg", ".mp4")):
        return ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get("Content-Type", "").lower()
            if "text/html" not in content_type and "text/plain" not in content_type:
                return ""
            raw = resp.read(140_000)
        decoded = raw.decode("utf-8", errors="ignore")
        parser = _ReadableTextParser()
        parser.feed(decoded)
        return parser.get_text(max_chars=max_chars)
    except Exception:
        return ""


def research_web(question: str, max_results: int = 6, fetch_pages: int = 3) -> dict[str, Any]:
    """
    Search the web AND fetch readable excerpts from top result pages in parallel.
    Returns {"sources": [...], "page_excerpts": [{"title": ..., "link": ..., "text": ...}]}.
    """
    sources = search_web(question, max_results=max_results)
    if not sources:
        return {"sources": [], "page_excerpts": []}

    targets = [
        s for s in sources
        if s.get("link")
        and s.get("source") not in ("wikipedia", "instant_answer")
        and "news.google.com/rss/" not in s.get("link", "").lower()
    ][:fetch_pages]

    page_excerpts: list[dict[str, str]] = []
    if targets:
        with ThreadPoolExecutor(max_workers=min(3, len(targets))) as executor:
            future_map = {
                executor.submit(fetch_page_excerpt, t["link"]): t
                for t in targets
            }
            for fut in as_completed(future_map):
                t = future_map[fut]
                try:
                    text = fut.result()
                except Exception:
                    text = ""
                if text:
                    page_excerpts.append({
                        "title": t.get("title", ""),
                        "link": t.get("link", ""),
                        "text": text,
                    })

    return {"sources": sources, "page_excerpts": page_excerpts}
