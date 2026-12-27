"""TEST DOUBLES ONLY. They stand in for Groq and Gemini so the tests can run without API keys.
They are never used by the application itself. The embedder is a word-hash vector, so retrieval tests prove the
pgvector plumbing and filtering, not semantic quality."""
import hashlib, math, re


class FakeEmbedder:
    def embed(self, texts, task="RETRIEVAL_DOCUMENT"):
        out = []
        for t in texts:
            v = [0.0] * 768
            for w in re.findall(r"[a-z]{3,}", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 768] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FakeLLM:
    def __init__(self):
        self.script, self.calls = {}, []

    def structured(self, system, messages, out, max_tokens=None):
        self.calls.append({"system": system, "messages": messages, "model": out, "max_tokens": max_tokens})
        r = self.script[out]
        return r(system, messages) if callable(r) else r
