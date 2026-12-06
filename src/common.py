"""Shared config, CourtListener client (throttled + cached), and text helpers."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = DATA / "cache"
OPINIONS_DIR = DATA / "opinions"
EXTRACTIONS_DIR = DATA / "extractions"
OUTPUT_DIR = DATA / "output"
CANDIDATES_FILE = DATA / "candidates.json"
SEARCH_STATE_FILE = DATA / "search_state.json"
REQUEST_LOG_FILE = DATA / "cl_request_log.json"

API_BASE = "https://www.courtlistener.com/api/rest/v4/"
SITE_BASE = "https://www.courtlistener.com"

DATE_START = "2010-01-01"
DATE_END = "2026-12-31"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader (KEY=VALUE lines). Existing env vars win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()

# Default authenticated CourtListener limits per the API docs (Nov 2026):
# 5/min, 50/hour, 125/day. Raise these in .env if your account has more.
MAX_PER_MIN = int(os.environ.get("CL_MAX_PER_MIN", "5"))
MAX_PER_HOUR = int(os.environ.get("CL_MAX_PER_HOUR", "50"))
MAX_PER_DAY = int(os.environ.get("CL_MAX_PER_DAY", "125"))


def read_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    tmp.replace(path)


class BudgetExhausted(Exception):
    """Raised when the daily CourtListener request budget is used up."""


class CourtListener:
    """GET-only client with a persistent rolling-window throttle and disk cache.

    Every response is cached by URL, so re-running a step never re-spends
    requests. The throttle log persists across runs because the daily cap
    spans many invocations.
    """

    def __init__(self, token: str | None = None, wait_for_hour: bool = True):
        token = token or os.environ.get("COURTLISTENER_TOKEN")
        if not token:
            sys.exit(
                "COURTLISTENER_TOKEN is not set. Put it in .env "
                "(see .env.example) or export it in your shell."
            )
        self.s = requests.Session()
        self.s.headers.update(
            {
                "Authorization": f"Token {token}",
                "User-Agent": "algo-evidence-research-scripts/1.0",
            }
        )
        self.wait_for_hour = wait_for_hour
        self.requests_made = 0
        self.cache_hits = 0
        self.last_headers: dict = {}

    # ---- throttle ---------------------------------------------------------
    def _log(self) -> list[float]:
        now = time.time()
        return [t for t in read_json(REQUEST_LOG_FILE, []) if now - t < 86400]

    def budget(self) -> dict:
        log, now = self._log(), time.time()
        return {
            "last_min": sum(now - t < 60 for t in log),
            "last_hour": sum(now - t < 3600 for t in log),
            "last_day": len(log),
            "max_min": MAX_PER_MIN,
            "max_hour": MAX_PER_HOUR,
            "max_day": MAX_PER_DAY,
        }

    def _wait_for_slot(self) -> None:
        while True:
            log, now = self._log(), time.time()
            day = sorted(log)
            if len(day) >= MAX_PER_DAY:
                reset = day[len(day) - MAX_PER_DAY] + 86400
                raise BudgetExhausted(
                    f"Daily CourtListener budget ({MAX_PER_DAY}) used. "
                    f"Next slot at {time.strftime('%Y-%m-%d %H:%M', time.localtime(reset))}. "
                    "Re-run then; progress is saved."
                )
            hour = sorted(t for t in log if now - t < 3600)
            if len(hour) >= MAX_PER_HOUR:
                wait = hour[len(hour) - MAX_PER_HOUR] + 3600 - now + 1
                if not self.wait_for_hour:
                    raise BudgetExhausted(f"Hourly budget used; next slot in {wait/60:.0f} min.")
                print(f"  [throttle] hourly cap reached; sleeping {wait/60:.1f} min", flush=True)
                time.sleep(wait)
                continue
            minute = sorted(t for t in log if now - t < 60)
            if len(minute) >= MAX_PER_MIN:
                wait = minute[len(minute) - MAX_PER_MIN] + 60 - now + 0.5
                time.sleep(max(wait, 0.5))
                continue
            return

    def _record(self) -> None:
        log = self._log()
        log.append(time.time())
        write_json(REQUEST_LOG_FILE, log)
        self.requests_made += 1

    # ---- requests ---------------------------------------------------------
    @staticmethod
    def build_url(path_or_url: str, params: dict | None = None) -> str:
        url = path_or_url if path_or_url.startswith("http") else API_BASE + path_or_url.lstrip("/")
        if params:
            url += ("&" if "?" in url else "?") + urlencode(sorted(params.items()))
        return url

    @staticmethod
    def _cache_path(url: str) -> Path:
        return CACHE / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".json")

    def uncache(self, path_or_url: str, params: dict | None = None) -> None:
        """Drop a cached response (e.g. an opinion that came back with no text),
        so the next run asks CourtListener again."""
        self._cache_path(self.build_url(path_or_url, params)).unlink(missing_ok=True)

    def is_cached(self, path_or_url: str, params: dict | None = None) -> bool:
        return self._cache_path(self.build_url(path_or_url, params)).exists()

    def get(self, path_or_url: str, params: dict | None = None, use_cache: bool = True,
            method: str = "GET"):
        url = self.build_url(path_or_url, params)
        cp = self._cache_path(url)
        if use_cache and method == "GET" and cp.exists():
            self.cache_hits += 1
            return json.loads(cp.read_text())["body"]

        for attempt in range(6):
            self._wait_for_slot()
            self._record()
            try:
                r = self.s.request(method, url, timeout=60)
                self.last_headers = dict(r.headers)
            except requests.RequestException as e:
                print(f"  [net] {e}; retrying", flush=True)
                time.sleep(10 * (attempt + 1))
                continue
            if r.status_code == 429:
                wait = int(r.headers.get("Retry-After", "60"))
                print(f"  [429] server throttled; sleeping {wait}s", flush=True)
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                print(f"  [{r.status_code}] server error; retrying", flush=True)
                time.sleep(15 * (attempt + 1))
                continue
            if r.status_code in (401, 403):
                sys.exit(f"CourtListener auth failed ({r.status_code}): {r.text[:300]}")
            r.raise_for_status()
            body = r.json()
            if method == "GET":
                write_json(cp, {"url": url, "fetched": time.time(), "body": body})
            return body
        raise RuntimeError(f"Giving up on {url}")


# ---- text helpers -----------------------------------------------------------
class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
             "blockquote", "pre", "section", "article", "footnote", "opinion"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(s: str) -> str:
    p = _TextExtractor()
    p.feed(s)
    text = html.unescape("".join(p.parts))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*(\n\s*)+", "\n\n", text)
    return text.strip()


TEXT_FIELDS = ["plain_text", "html_with_citations", "html", "html_lawbox",
               "html_columbia", "html_anon_2020", "xml_harvard"]


def best_text(op: dict) -> tuple[str, str]:
    """Return (text, source_field) from an opinion record."""
    pt = (op.get("plain_text") or "").strip()
    if len(pt) > 200:
        return pt, "plain_text"
    for f in TEXT_FIELDS[1:]:
        v = (op.get(f) or "").strip()
        if len(v) > 200:
            return html_to_text(v), f
    return pt, "plain_text" if pt else "none"


def norm_ws(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace(" ", " ").replace("—", "-").replace("–", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def opinion_kind(type_str: str) -> str:
    """Map CourtListener opinion type codes/labels to main|concurrence|dissent."""
    t = (type_str or "").lower()
    if "dissent" in t:
        return "dissent"
    if "concur" in t:
        return "concurrence"
    return "main"


def core_groups() -> set[str]:
    from src.queries import QUERY_GROUPS
    return {g for g, v in QUERY_GROUPS.items() if v["tier"] == "core"}


def core_hits(rec: dict) -> int:
    """Number of core-technology regex hits in a fetched opinion record."""
    counts = rec.get("keyword_hits", {}).get("counts", {})
    return sum(n for g, n in counts.items() if g in core_groups())


# ---- documents outside the API (stored PDFs, court websites, manual files) --
STORAGE_BASE = "https://storage.courtlistener.com/"


def document_to_text(data: bytes, content_type: str = "", name: str = "") -> str:
    """Extract text from PDF, HTML, or plain-text bytes."""
    kind = (content_type or "").lower() + " " + name.lower()
    if data[:5] == b"%PDF-" or "pdf" in kind:
        import io

        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "") for p in reader.pages]
        return "\n\n".join(pages).strip()
    text = data.decode("utf-8", errors="replace")
    if "html" in kind or re.search(r"<(html|body|p|div)\b", text[:5000], re.I):
        return html_to_text(text)
    return text.strip()


def download_public(url: str, timeout: int = 60) -> tuple[bytes, str]:
    """GET a public file (no CourtListener token is sent). Returns (bytes, content-type)."""
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "algo-evidence-research-scripts/1.0"})
    r.raise_for_status()
    return r.content, r.headers.get("Content-Type", "")


def set_opinion_text(rec: dict, opinion_id, text: str, source: str, **extra) -> None:
    """Put recovered text into a fetched-opinion record and refresh its keyword hits."""
    from scripts.fetch import keyword_hits
    op = next((o for o in rec["opinions"] if str(o.get("id")) == str(opinion_id)), None)
    if op is None:
        op = {"id": opinion_id, "type": extra.pop("type", "unknown"), "kind": "main",
              "author_str": None, "per_curiam": None, "joined_by_str": None,
              "download_url": None, "extracted_by_ocr": None}
        rec["opinions"].append(op)
    op.update(text=text, text_source=source, **extra)
    full = "\n\n".join(o.get("text") or "" for o in rec["opinions"])
    rec["n_chars"] = len(full)
    rec["keyword_hits"] = keyword_hits(full)
