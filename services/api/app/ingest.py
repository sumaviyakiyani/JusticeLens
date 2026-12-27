"""Load legal sources and court judgments into the database.

    python -m app.ingest statutes data/my_statutes.json
    python -m app.ingest judgments data/my_judgments.json

The manifest lists items with their metadata and a local file (PDF, DOCX, image, .txt or .html), or a URL to download.
Nothing is invented: every row stores the source_url you give. verification_status is 'official_host' only when the
URL's host is in OFFICIAL_SOURCE_HOSTS; that says where the text came from, not that its content was checked."""
import argparse, json, re
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from .ai import get_embedder
from .config import get_settings
from .db import _session_factory
from .extraction import detect_kind, extract
from .models import Judgment, JudgmentChunk, LegalChunk, LegalSource

MAX_SOURCE_DOWNLOAD_BYTES = 25 * 1024 * 1024
MAX_SOURCE_REDIRECTS = 5


class _Strip(HTMLParser):
    def __init__(self):
        super().__init__(); self.out, self.skip = [], 0
    def handle_starttag(self, t, a):
        self.skip += t in ("script", "style")
    def handle_endtag(self, t):
        self.skip -= t in ("script", "style")
    def handle_data(self, d):
        if not self.skip: self.out.append(d)


def read_text(path: Path | None, data: bytes | None = None) -> str:
    if data is None:
        if path is None:
            raise ValueError("a local path or downloaded source is required")
        if path.stat().st_size > MAX_SOURCE_DOWNLOAD_BYTES:
            raise ValueError(f"Source file exceeds the {MAX_SOURCE_DOWNLOAD_BYTES // (1024 * 1024)} MB ingestion limit.")
        data = path.read_bytes()
    if len(data) > MAX_SOURCE_DOWNLOAD_BYTES:
        raise ValueError(f"Source file exceeds the {MAX_SOURCE_DOWNLOAD_BYTES // (1024 * 1024)} MB ingestion limit.")
    kind = detect_kind(data)
    if kind:
        return extract(data, kind).text
    raw = data.decode("utf-8", errors="replace")
    if re.search(r"<\s*(html|body|p|div)\b", raw[:2000], re.I):
        p = _Strip(); p.feed(raw); raw = " ".join(p.out)
    return raw


def chunk_text(text: str, size: int = 1500, overlap: int = 200) -> list[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        while len(p) > size:  # very long paragraph: hard split with overlap
            if cur: chunks.append(cur); cur = ""
            chunks.append(p[:size]); p = p[size - overlap:]
        if len(cur) + len(p) + 2 > size and cur:
            chunks.append(cur); cur = cur[-overlap:] + "\n\n" + p if overlap else p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur.strip(): chunks.append(cur)
    return [c.strip() for c in chunks if len(c.strip()) > 40]


def _verification(url: str) -> str:
    hosts = [h.strip() for h in get_settings().official_source_hosts.split(",") if h.strip()]
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    official = any(host == h or host.endswith("." + h) for h in hosts)
    return "official_host" if parsed.scheme == "https" and official else "unverified"


def _validate_source_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ValueError("Legal source URLs must use HTTPS without embedded credentials or a non-standard port.")
    if _verification(url) != "official_host":
        raise ValueError("Legal source URLs must use a configured official-source host.")


def _load(item: dict, base: Path) -> str:
    if item.get("file"):
        root = base.resolve()
        path = (root / item["file"]).resolve()
        if not path.is_relative_to(root):
            raise ValueError("The manifest file path must stay inside its data directory.")
        return read_text(path)
    if item.get("download_url"):
        url = item["download_url"]
        for _ in range(MAX_SOURCE_REDIRECTS + 1):
            _validate_source_url(url)
            with httpx.stream("GET", url, timeout=60, follow_redirects=False) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Legal source returned a redirect without a destination.")
                    url = urljoin(url, location)
                    continue
                response.raise_for_status()
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_SOURCE_DOWNLOAD_BYTES:
                        raise ValueError(
                            f"Source download exceeds the {MAX_SOURCE_DOWNLOAD_BYTES // (1024 * 1024)} MB ingestion limit."
                        )
                return read_text(None, bytes(content))
        raise ValueError("Legal source redirected too many times.")
    raise ValueError("each item needs 'file' or 'download_url'")


def _day(s):
    return date.fromisoformat(s) if s else None


def ingest(kind: str, manifest: Path, db: Session, embedder) -> dict:
    items = json.loads(manifest.read_text())["items"]
    done = skipped = 0
    for it in items:
        url = it["source_url"]
        if kind == "judgments" and (
            it.get("reuse_authorized") is not True
            or not isinstance(it.get("reuse_note"), str)
            or not it["reuse_note"].strip()
        ):
            raise ValueError(
                f"Judgment reuse authorization and an audit note are required before accessing {url}."
            )
        _validate_source_url(url)
        model = LegalSource if kind == "statutes" else Judgment
        if db.scalar(select(model).where(model.source_url == url)):
            skipped += 1; continue
        chunks = chunk_text(_load(it, manifest.parent))
        if not chunks:
            raise ValueError(f"No text could be read for {url}")
        vecs = embedder.embed(chunks, "RETRIEVAL_DOCUMENT")
        jur = it.get("jurisdiction", "PK")
        if kind == "statutes":
            amendment_status = it.get("amendment_status") or "unverified"
            status_note = it.get("status_note")
            if amendment_status == "unverified" and not status_note:
                status_note = "Current amendment or repeal status has not been verified."
            row = LegalSource(title=it["title"], jurisdiction=jur, province=it.get("province"), doc_type=it.get("doc_type", "statute"),
                              provision=it.get("provision"), publication_date=_day(it.get("publication_date")),
                              effective_date=_day(it.get("effective_date")),
                              amendment_status=amendment_status, source_url=url,
                              verification_status=_verification(url), status_note=status_note,
                              last_checked=date.today())
            row.chunks = [LegalChunk(jurisdiction=jur, text=c, embedding=v) for c, v in zip(chunks, vecs)]
        else:
            row = Judgment(jurisdiction=jur, court=it["court"], title=it["title"], decided_on=_day(it.get("decided_on")),
                           citation=it.get("citation"), source_url=url, reuse_authorized=True,
                           reuse_note=it["reuse_note"])
            row.chunks = [JudgmentChunk(jurisdiction=jur, text=c, embedding=v) for c, v in zip(chunks, vecs)]
        db.add(row); db.commit(); done += 1
    return {"ingested": done, "skipped_already_present": skipped}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("kind", choices=["statutes", "judgments"]); ap.add_argument("manifest", type=Path)
    a = ap.parse_args()
    with _session_factory()() as db:
        print(ingest(a.kind, a.manifest, db, get_embedder()))


if __name__ == "__main__":
    main()
