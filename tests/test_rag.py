"""Test del layer RAG."""

import json
import os
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.app import app
from src.config import settings
from src.rag.generator import (
    MockProvider,
    OllamaOpenAIProvider,
    OllamaProvider,
    get_provider,
)
from src.rag.indexer import index_modules, index_reference_catalog
from src.rag.retriever import Retriever
from src.rag.store import VectorStore


@pytest.fixture
def rag_auth():
    original_key = settings.api_key
    original_allow = settings.allow_anonymous
    settings.api_key = "test-rag-key"
    settings.allow_anonymous = False
    yield {"x-api-key": "test-rag-key"}
    settings.api_key = original_key
    settings.allow_anonymous = original_allow


class DummyEncoder:
    """Encoder deterministico per test offline."""

    def __init__(self, dim: int = 32):
        self.dim = dim

    def encode(self, texts, **kwargs):
        if isinstance(texts, str):
            texts = [texts]
        arr = []
        for t in texts:
            # hash deterministico -> vettore unitario
            h = hash(t) % (2**31)
            np.random.seed(h)
            v = np.random.randn(self.dim).astype(np.float32)
            v = v / np.linalg.norm(v)
            arr.append(v)
        return np.stack(arr)


def test_vector_store_search():
    with tempfile.TemporaryDirectory() as tmp:
        store = VectorStore(tmp)
        chunks = [
            {
                "id": "a",
                "source": "mod1.txt",
                "text": "Pathfinder 1E regole base",
                "meta": {},
            },
            {
                "id": "b",
                "source": "mod1.txt",
                "text": "Incantesimi fuoco e ghiaccio",
                "meta": {},
            },
        ]
        emb = np.random.randn(2, 16).astype(np.float32)
        emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)
        store.save(chunks, emb, "dummy")
        q = np.random.randn(16).astype(np.float32)
        q = q / np.linalg.norm(q)
        results = store.search(q, top_k=2)
        assert len(results) == 2
        assert all("score" in r for r in results)


def test_indexer_and_retriever(tmp_path):
    modules_dir = tmp_path / "modules"
    modules_dir.mkdir()
    (modules_dir / "test.txt").write_text(
        "Pathfinder 1E regole di combattimento.\n\nTalenti e prerequisiti.",
        encoding="utf-8",
    )

    store_dir = tmp_path / "store"
    store = VectorStore(store_dir)
    encoder = DummyEncoder(dim=16)
    n = index_modules(modules_dir, store, "dummy", encoder)
    assert n >= 1
    assert store.is_ready()

    retriever = Retriever(store, encoder)
    results = retriever.search("combattimento", top_k=3)
    assert len(results) >= 1
    assert any("combattimento" in r["text"].lower() for r in results)


def test_index_reference_catalog_includes_mechanics(tmp_path):
    """Una entry con mechanics produce un chunk contenente il testo "Mechanics:"."""
    reference_dir = tmp_path / "reference"
    reference_dir.mkdir()
    (reference_dir / "manifest.json").write_text(
        json.dumps(
            {
                "catalogs": [{"file": "feats.json", "kind": "feats", "is_ogc": True}],
            }
        ),
        encoding="utf-8",
    )
    (reference_dir / "feats.json").write_text(
        json.dumps(
            {
                "entries": [
                    {
                        "name": "Power Attack",
                        "description": "Colpo potente.",
                        "mechanics": {
                            "prereq": {"bab": 1},
                            "effect": "trade attack for damage",
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    store = VectorStore(tmp_path / "store")
    encoder = DummyEncoder(dim=16)
    n = index_reference_catalog(reference_dir, store, "dummy", encoder)
    assert n == 1
    text = store.chunks[0]["text"]
    assert "Mechanics:" in text
    assert '"bab": 1' in text


class CountingEncoder(DummyEncoder):
    """DummyEncoder che registra quanti testi encoda a ogni chiamata."""

    def __init__(self, dim: int = 16):
        super().__init__(dim)
        self.encoded: list[str] = []

    def encode(self, texts, **kwargs):
        if isinstance(texts, str):
            texts = [texts]
        self.encoded.extend(texts)
        return super().encode(texts, **kwargs)


def _write_reference(reference_dir: Path, entries: list[dict]):
    (reference_dir / "manifest.json").write_text(
        json.dumps(
            {
                "catalogs": [{"file": "feats.json", "kind": "feats", "is_ogc": True}],
            }
        ),
        encoding="utf-8",
    )
    (reference_dir / "feats.json").write_text(
        json.dumps({"entries": entries}), encoding="utf-8"
    )


def test_incremental_reindex_by_content_hash(tmp_path):
    """Il chunk id e' sha256(source::text)[:16]; una seconda run ri-encoda solo i delta."""
    import hashlib

    reference_dir = tmp_path / "reference"
    reference_dir.mkdir()
    entries = [
        {"name": "Power Attack", "description": "Colpo potente."},
        {"name": "Dodge", "description": "Schivata."},
    ]
    _write_reference(reference_dir, entries)

    store = VectorStore(tmp_path / "store")
    encoder = CountingEncoder()

    # prima run: tutto da encodare
    assert index_reference_catalog(reference_dir, store, "dummy", encoder) == 2
    assert len(encoder.encoded) == 2

    # id stabile al contenuto, indipendente dalla posizione
    for c in store.chunks:
        expected = hashlib.sha256(
            f"{c['source']}::{c['text']}".encode("utf-8")
        ).hexdigest()[:16]
        assert c["id"] == expected
    ids_by_source = {c["source"]: c["id"] for c in store.chunks}

    # seconda run senza cambi: 0 da ri-encodare, chunk identici
    encoder.encoded.clear()
    assert index_reference_catalog(reference_dir, store, "dummy", encoder) == 2
    assert encoder.encoded == []
    assert {c["source"]: c["id"] for c in store.chunks} == ids_by_source

    # delta: una entry modificata + una nuova -> solo 2 ri-encodate
    entries[0]["description"] = "Colpo potente migliorato."
    entries.append({"name": "Cleave", "description": "Fendente."})
    _write_reference(reference_dir, entries)
    encoder.encoded.clear()
    assert index_reference_catalog(reference_dir, store, "dummy", encoder) == 3
    assert len(encoder.encoded) == 2
    assert any("migliorato" in t for t in encoder.encoded)
    assert any("Cleave" in t for t in encoder.encoded)
    # la entry invariata mantiene id (embedding riusato)
    assert ids_by_source["reference::feats::Dodge"] in {c["id"] for c in store.chunks}

    # entry rimossa -> il suo id scompare dallo store
    entries.pop(0)
    _write_reference(reference_dir, entries)
    assert index_reference_catalog(reference_dir, store, "dummy", encoder) == 2
    assert not any("Power Attack" in c["source"] for c in store.chunks)


def _write_synthetic_manifest(reference_dir: Path, catalogs: list[dict]):
    """Manifest sintetico: nessun dato PI, nomi di entry fittizi."""
    reference_dir.mkdir(parents=True, exist_ok=True)
    (reference_dir / "manifest.json").write_text(
        json.dumps({"catalogs": catalogs}), encoding="utf-8"
    )


def _write_synthetic_catalog(reference_dir: Path, file: str, entries: list[dict]):
    path = reference_dir / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"entries": entries}), encoding="utf-8")


def _index_catalog_collecting_warnings(
    reference_dir: Path, tmp_path: Path, include_local: bool
):
    """Indicizza e restituisce (n, store, messaggi UserWarning).

    Filtra i soli UserWarning: il PytestConfigWarning del pytest.ini dell'hub
    e i DeprecationWarning di altri moduli sono baseline e non contano.
    """
    store = VectorStore(tmp_path / "store")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        n = index_reference_catalog(
            reference_dir,
            store,
            "dummy",
            DummyEncoder(dim=16),
            include_local=include_local,
        )
    messages = [str(w.message) for w in caught if issubclass(w.category, UserWarning)]
    return n, store, messages


_MISSING_LOCAL_DECLARATIONS = [
    pytest.param(
        {"file": "synthetic_missing.json", "kind": "synth_missing", "local_only": True},
        id="local_only_esplicito",
    ),
    pytest.param(
        {"file": "pi_local_only/synthetic_missing.json", "kind": "synth_missing"},
        id="percorso_pi_local_only",
    ),
]


@pytest.mark.parametrize("missing", _MISSING_LOCAL_DECLARATIONS)
def test_missing_local_catalog_warns_and_keeps_indexing_others(tmp_path, missing):
    """Catalogo locale assente con include_local=True: UserWarning con kind e
    percorso; il catalogo presente viene comunque indicizzato.

    Il catalogo mancante contribuisce 0 chunk: il totale 1 e' del secondo
    catalogo sintetico, unica source reference::synthetic::Voce Fittizia.
    """
    reference_dir = tmp_path / "reference"
    present = {"file": "synthetic_ok.json", "kind": "synthetic", "is_ogc": True}
    _write_synthetic_manifest(reference_dir, [missing, present])
    _write_synthetic_catalog(
        reference_dir,
        "synthetic_ok.json",
        [{"name": "Voce Fittizia", "description": "Testo sintetico."}],
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=True
    )

    expected_path = str(reference_dir / missing["file"])
    matching = [m for m in messages if missing["kind"] in m and expected_path in m]
    assert len(matching) == 1, messages
    assert n == 1
    assert [c["source"] for c in store.chunks] == [
        "reference::synthetic::Voce Fittizia"
    ]


def test_each_missing_local_catalog_gets_its_own_warning(tmp_path):
    """Due locali assenti -> due UserWarning distinti, ciascuno col proprio
    kind e percorso; nessun warning per il catalogo presente."""
    reference_dir = tmp_path / "reference"
    first = {"file": "synthetic_a.json", "kind": "synth_a", "local_only": True}
    second = {"file": "pi_local_only/synthetic_b.json", "kind": "synth_b"}
    present = {"file": "synthetic_ok.json", "kind": "synthetic", "is_ogc": True}
    _write_synthetic_manifest(reference_dir, [first, second, present])
    _write_synthetic_catalog(
        reference_dir,
        "synthetic_ok.json",
        [{"name": "Voce Fittizia", "description": "Testo sintetico."}],
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=True
    )

    assert len(messages) == 2, messages
    for catalog in (first, second):
        own = [
            m
            for m in messages
            if catalog["kind"] in m and str(reference_dir / catalog["file"]) in m
        ]
        assert len(own) == 1, messages
    assert n == 1


@pytest.mark.parametrize("missing", _MISSING_LOCAL_DECLARATIONS)
def test_missing_local_catalog_is_silent_without_include_local(tmp_path, missing):
    """Controllo di comportamento invariato: include_local=False salta senza diagnostica."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(reference_dir, [missing])

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=False
    )

    assert messages == []
    assert n == 0
    assert store.chunks == []


@pytest.mark.parametrize(
    "present",
    [
        pytest.param(
            {"file": "synthetic_local.json", "kind": "synthetic", "local_only": True},
            id="local_only_esplicito",
        ),
        pytest.param(
            {"file": "pi_local_only/synthetic_local.json", "kind": "synthetic"},
            id="percorso_pi_local_only",
        ),
    ],
)
def test_present_local_catalog_is_indexed_without_warning(tmp_path, present):
    """Controllo di comportamento invariato: locale presente + include_local=True."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(reference_dir, [present])
    _write_synthetic_catalog(
        reference_dir,
        present["file"],
        [{"name": "Voce Fittizia", "description": "Testo sintetico."}],
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=True
    )

    assert messages == []
    assert n == 1
    assert [c["source"] for c in store.chunks] == [
        "reference::synthetic::Voce Fittizia"
    ]


@pytest.mark.parametrize("include_local", [False, True])
def test_missing_non_local_catalog_is_silent(tmp_path, include_local):
    """Controllo di comportamento invariato: un catalogo NON locale assente
    (is_ogc=True, cosi' il chiamante lo fa arrivare a _catalog_entries) resta
    silenzioso con entrambi i valori di include_local."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(
        reference_dir,
        [{"file": "synthetic_gone.json", "kind": "synth_gone", "is_ogc": True}],
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=include_local
    )

    assert messages == []
    assert n == 0
    assert store.chunks == []


@pytest.mark.parametrize("include_local", [False, True])
@pytest.mark.parametrize("bad_file", [123, None, ["synthetic.json"]], ids=repr)
def test_non_string_file_of_skipped_catalog_does_not_raise(
    tmp_path, bad_file, include_local
):
    """Caratterizzazione di ea27a8e: un catalogo NON locale e NON OGC con
    "file" non stringa viene saltato (n=0) senza eccezioni, con entrambi i
    valori di include_local. Il manifest malformato non deve abbattere l'indice."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(
        reference_dir, [{"file": bad_file, "kind": "synth_bad_file"}]
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=include_local
    )

    assert messages == []
    assert n == 0
    assert store.chunks == []


@pytest.mark.parametrize(
    "catalog",
    [
        pytest.param({"file": 123, "local_only": True}, id="int_local_only"),
        pytest.param({"file": None, "local_only": True}, id="none_local_only"),
        pytest.param(
            {"file": ["pi_local_only/synthetic.json"], "is_ogc": True},
            id="lista_con_pi_local_only_e_ogc",
        ),
    ],
)
def test_non_string_file_of_local_catalog_is_skipped_without_include_local(
    tmp_path, catalog
):
    """Caratterizzazione di ea27a8e: con "file" non stringa il catalogo e'
    locale se ha local_only o se str(file) contiene pi_local_only (una lista
    con quel percorso conta come locale anche se is_ogc=True), quindi con
    include_local=False viene saltato (n=0) senza eccezioni."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(reference_dir, [dict(catalog, kind="synth_bad_file")])

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=False
    )

    assert messages == []
    assert n == 0
    assert store.chunks == []


@pytest.mark.parametrize(
    "catalog",
    [
        pytest.param({"file": 123, "local_only": True}, id="int_local_only"),
        pytest.param({"file": None, "local_only": True}, id="none_local_only"),
        pytest.param(
            {"file": ["pi_local_only/synthetic.json"]}, id="lista_pi_local_only"
        ),
    ],
)
def test_non_string_file_of_local_catalog_still_raises_with_include_local(
    tmp_path, catalog
):
    """Caratterizzazione di ea27a8e: con include_local=True un catalogo locale
    con "file" non stringa arriva al join del percorso e solleva TypeError
    (invariato: non e' un catalogo "assente", e' un manifest malformato)."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(reference_dir, [dict(catalog, kind="synth_bad_file")])

    with pytest.raises(TypeError):
        _index_catalog_collecting_warnings(reference_dir, tmp_path, include_local=True)


@pytest.mark.parametrize(
    "file, is_local",
    [
        ("pi_local_only/synthetic.json", True),
        ("sub/pi_local_only/synthetic.json", True),
        ("pi_local_only_x/synthetic.json", False),
        ("synthetic_pi_local_only.json", False),
    ],
)
def test_pi_local_only_is_a_path_component_not_a_substring(tmp_path, file, is_local):
    """Semantica dichiarata dell'helper: conta il COMPONENTE `pi_local_only` del
    percorso relativo, non la sottostringa. Catalogo OGC presente, include_local=
    False: se e' locale viene saltato (n=0), altrimenti indicizzato (n=1).
    (Cambio rispetto a ea27a8e, che usava la sottostringa: oggi inerte sui 22
    cataloghi reali, dove le due definizioni coincidono.)"""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(
        reference_dir, [{"file": file, "kind": "synthetic", "is_ogc": True}]
    )
    _write_synthetic_catalog(
        reference_dir,
        file,
        [{"name": "Voce Fittizia", "description": "Testo sintetico."}],
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=False
    )

    assert messages == []
    assert n == (0 if is_local else 1)


def test_missing_local_catalog_without_kind_warns_with_file_stem(tmp_path):
    """Senza "kind" il messaggio usa lo stem del file come kind. Si asserisce
    `kind=<stem> file=` perche' il percorso completo contiene gia' lo stem."""
    reference_dir = tmp_path / "reference"
    _write_synthetic_manifest(
        reference_dir, [{"file": "pi_local_only/synthetic_senza_kind.json"}]
    )

    n, store, messages = _index_catalog_collecting_warnings(
        reference_dir, tmp_path, include_local=True
    )

    assert n == 0
    assert len(messages) == 1, messages
    assert "kind=synthetic_senza_kind file=" in messages[0]


def test_mock_provider():
    p = MockProvider()
    out = p.generate(
        "qual è il miglior talento?", [{"source": "feats.txt", "text": "Power Attack"}]
    )
    assert "RISPOSTA MOCK" in out
    assert "Power Attack" in out


def test_get_provider(monkeypatch):
    # Isola il test da eventuali variabili d'ambiente/.env
    monkeypatch.delenv("RAG_LLM_PROVIDER", raising=False)
    assert isinstance(get_provider("mock"), MockProvider)
    # non crasha senza env
    assert isinstance(get_provider(), MockProvider)


def test_get_provider_ollama():
    p = get_provider("ollama")
    assert isinstance(p, OllamaProvider)
    assert (
        p.model == "qwen2.5-coder:14b"
    )  # default da eval 2026-07-25 (94% vs 89% del 7b)


def test_get_provider_ollama_openai():
    p = get_provider("ollama-openai")
    assert isinstance(p, OllamaOpenAIProvider)
    assert (
        p.model == "qwen2.5-coder:14b"
    )  # default da eval 2026-07-25 (94% vs 89% del 7b)
    assert p.base_url.endswith("/v1")
    # Ollama OpenAI-compatible does not require a real API key
    assert p.api_key is not None


def test_ollama_openai_provider_uses_local_url():
    p = OllamaOpenAIProvider(base_url="http://ollama.local:11434/v1", model="mistral")
    assert p.base_url == "http://ollama.local:11434/v1"
    assert p.model == "mistral"


@pytest.mark.skipif(
    not VectorStore(
        str(Path(__file__).resolve().parent.parent / "src" / "data" / "vector_store")
    ).is_ready(),
    reason="Indice RAG non trovato; esegui python tools/index_rag.py",
)
def test_rag_search_endpoint(rag_auth):
    with TestClient(app) as client:
        resp = client.post(
            "/rag/search",
            json={"query": "talento Power Attack", "top_k": 3},
            headers=rag_auth,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "results" in data
        assert len(data["results"]) == 3
        assert all("score" in r for r in data["results"])


@pytest.mark.skipif(
    not VectorStore(
        str(Path(__file__).resolve().parent.parent / "src" / "data" / "vector_store")
    ).is_ready(),
    reason="Indice RAG non trovato; esegui python tools/index_rag.py",
)
def test_rag_ask_endpoint(rag_auth):
    with TestClient(app) as client:
        resp = client.post(
            "/rag/ask",
            json={"query": "cosa fa Power Attack?", "top_k": 3, "provider": "mock"},
            headers=rag_auth,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "answer" in data
        assert "RISPOSTA MOCK" in data["answer"]
        assert len(data["results"]) == 3


@pytest.mark.skipif(
    not VectorStore(
        str(Path(__file__).resolve().parent.parent / "src" / "data" / "vector_store")
    ).is_ready(),
    reason="Indice RAG non trovato; esegui python tools/index_rag.py --include-local",
)
def test_rag_search_includes_local_monsters(rag_auth):
    with TestClient(app) as client:
        # Nome di mostro specifico per evitare competizione con altri cataloghi
        resp = client.post(
            "/rag/search", json={"query": "Aballonian", "top_k": 10}, headers=rag_auth
        )
        assert resp.status_code == 200
        data = resp.json()
        assert any(
            "reference::monsters" in r["source"] for r in data["results"]
        ), "Nessun mostro locale recuperato; esegui tools/index_rag.py --include-local"
