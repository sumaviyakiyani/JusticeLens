import os, tempfile
os.environ.update(
    JWT_SECRET="test-secret-test-secret-test-secret",
    STORAGE_DIR=tempfile.mkdtemp(),
    MAX_UPLOAD_MB="1",
    AUTH_RATE_LIMIT_PER_MINUTE="1000",
    GROQ_API_KEY="",
    GROQ_MODEL="",
    GEMINI_API_KEY="",
)
from sqlalchemy.engine import make_url
from app.config import Settings

source_url = make_url(Settings().database_url)
test_database = os.environ.get("JUSTICELENS_TEST_DATABASE", "justicelens_test")
if test_database != "justicelens_test" and not test_database.startswith("justicelens_test_"):
    raise RuntimeError("JUSTICELENS_TEST_DATABASE must be justicelens_test or start with justicelens_test_.")
if test_database == source_url.database:
    raise RuntimeError("Refusing to run destructive test setup against the configured application database.")
os.environ["DATABASE_URL"] = source_url.set(database=test_database).render_as_string(hide_password=False)

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.db import get_engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def database():
    with get_engine().begin() as c:  # fresh schema, then the real migration
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def make_user(client, email):
    r = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def alice(client): return make_user(client, f"alice{os.urandom(3).hex()}@example.com")


@pytest.fixture
def bob(client): return make_user(client, f"bob{os.urandom(3).hex()}@example.com")


from app.ai import get_embedder, get_llm
from app.routers.cases import optional_llm
from app.services.legal_search import (
    UnavailableLegalSearchProvider,
    get_live_legal_search_provider,
)
from tests.doubles import FakeEmbedder, FakeLLM


@pytest.fixture
def fakes(client):
    llm = FakeLLM()
    app.dependency_overrides.update({
        get_llm: lambda: llm,
        optional_llm: lambda: llm,
        get_embedder: lambda: FakeEmbedder(),
        get_live_legal_search_provider: lambda: UnavailableLegalSearchProvider(),
    })
    yield llm
    app.dependency_overrides.clear()


@pytest.fixture
def consenting(client, alice):
    client.put("/api/auth/consent", json={"ai_consent": True}, headers=alice)
    return alice


@pytest.fixture
def empty_corpus():
    with get_engine().begin() as c:
        c.execute(text("TRUNCATE legal_sources, judgments CASCADE"))


@pytest.fixture
def corpus(tmp_path, empty_corpus):
    import json
    from app.db import _session_factory
    from app.ingest import ingest
    (tmp_path / "law.txt").write_text("Section 10 of the Test Contract Act. A contract made by free consent of competent parties is valid.\n\nSection 74 of the Test Contract Act. Where a penalty is stated in a contract for breach, the party complaining of breach is entitled to reasonable compensation not exceeding the penalty.")
    (tmp_path / "case.txt").write_text("The court considered whether a landlord may evict a tenant without notice and held that proper written notice of eviction is required before a tenant can be removed from the premises.")
    (tmp_path / "other.txt").write_text("The appeal concerned the cancellation of a driving licence after a road accident and the procedure for hearing the licence holder.")
    (tmp_path / "s.json").write_text(json.dumps({"items": [{"title": "Test Contract Act", "source_url": "https://pakistancode.gov.pk/test", "file": "law.txt", "doc_type": "statute", "amendment_status": "unverified", "status_note": "Currency not checked."}]}))
    (tmp_path / "j.json").write_text(json.dumps({"items": [
        {"court": "Test High Court", "title": "Tenant v Landlord", "decided_on": "2020-05-01", "citation": "TEST 1", "source_url": "https://scp.gov.pk/j1", "file": "case.txt", "reuse_authorized": True, "reuse_note": "Synthetic test fixture."},
        {"court": "Test High Court", "title": "Licence Holder v Authority", "source_url": "https://scp.gov.pk/j2", "file": "other.txt", "reuse_authorized": True, "reuse_note": "Synthetic test fixture."}]}))
    with _session_factory()() as db:
        ingest("statutes", tmp_path / "s.json", db, FakeEmbedder())
        ingest("judgments", tmp_path / "j.json", db, FakeEmbedder())
