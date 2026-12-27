import re


def norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().casefold()


def locate(quote: str, pages: list[dict]) -> tuple[bool, int | None]:
    """True only if the quote really appears in the document text. Models can misquote; we check."""
    q = norm(quote)
    if len(q) < 8:
        return False, None
    for p in pages:
        if q in norm(p["text"]):
            return True, p["page"]
    return False, None


def tagged_text(pages: list[dict], limit: int) -> tuple[str, bool]:
    out = "\n\n".join(f"[Page {p['page']}]\n{p['text']}" for p in pages if p["text"])
    return out[:limit], len(out) > limit
