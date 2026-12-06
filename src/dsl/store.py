"""Archivio sessione (ADR 009): porta di persistenza per i verbi sessione.

JsonFilePort e' la porta concreta di default: un unico file JSON, scrittura
atomica (tmp + os.replace), caricamento all'init. Il path si sovrascrive con
la env MASTERS_DD_SESSIONS_PATH; default: var/sessions/store.json sotto repo.

Confine fiducia: la validazione delle chiavi NON vive qui ma nei verbi
dell'interprete — la porta si fida dei chiamanti (in-process, moduli solo
dal repo, vedi modello di minaccia in interpreter.py).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

_ENV_PATH = "MASTERS_DD_SESSIONS_PATH"


def default_path() -> Path:
    """Repo root = genitore di src/dsl; var/ e' gitignored (git clean -fdx
    lo cancella: vedi README)."""
    return Path(__file__).resolve().parents[2] / "var" / "sessions" / "store.json"


def loads(text: str) -> Any:
    """json.loads, ma un testo annidato oltre il limite di ricorsione e'
    JSONDecodeError come il JSON malformato, non RecursionError (ADR 016,
    "Rinviati"). Lo usano lo store e il verbo parse_json."""
    try:
        return json.loads(text)
    except RecursionError:
        raise json.JSONDecodeError(
            "JSON annidato troppo in profondita'", text, 0
        ) from None


class JsonFilePort:
    """Porta JSON su file unico: save/load/list + emit in memoria.

    emit non persiste perche' gli eventi hanno gia' il loro canale nel
    runtime (it.events); la firma serve ai verbi per restare indiretti."""

    def __init__(self, path: os.PathLike | str | None = None) -> None:
        # ponytail: env prima del default repo — l'override di deployment e'
        # un solo getenv, non una config class
        if path is None:
            env = os.environ.get(_ENV_PATH)
            path = env if env else default_path()
        self.path = Path(path)
        self._data: dict[str, Any] = {}
        self.events_log: list[dict[str, Any]] = []
        # niente lettura qui (review #586): load/list rileggono comunque, e un
        # errore nel costruttore uscirebbe fuori da ogni punto d'ingresso

    def _leggi(self) -> dict[str, Any]:
        """Store dal disco. JSON valido ma non oggetto (`[]`, `null`) e'
        uno store corrotto: JSONDecodeError, come per il JSON malformato,
        cosi' i verbi lo vedono come errore_io (review #586). Anche uno store
        annidato oltre il limite di ricorsione (ADR 016, "Rinviati")."""
        text = self.path.read_text(encoding="utf-8")
        data = loads(text)
        if not isinstance(data, dict):
            raise json.JSONDecodeError("store non e' un oggetto JSON", text, 0)
        return data

    def save(self, key: str, value: Any) -> None:
        """Scrittura atomica (tmp + os.replace) in read-modify-write: ogni
        save rilegge il file dal disco prima di fondere — due istanze sulla
        stessa path non si sovrascrivono a vicenda (review Codex P1, PR #554
        giro 2; rimane TOCTOU tra processi concorrenti: out of scope, il
        modello e' sequenziale in-process). Il commit in memoria avviene SOLO
        dopo la serializzazione: un valore non serializzabile (TypeError da
        json.dumps) non resta ne' in _data ne' su disco (giro 1). Lo snapshot
        e' deepcopy del chiamante (verb), non qui."""
        fresh = self._leggi() if self.path.exists() else {}
        fresh[key] = value
        payload = json.dumps(fresh, ensure_ascii=False, indent=1)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, self.path)
        finally:
            # mai un .tmp orfano se codifica o replace falliscono (#582)
            tmp.unlink(missing_ok=True)
        self._data = fresh

    def _refresh(self) -> None:
        """Rilegge il file dal disco: load/list vedono i save fatti da
        altre istanze dopo la nostra init (review Codex P2 #554 giro 5).
        TOCTOU tra processi concorrenti: fuori scope, modello sequenziale."""
        if self.path.exists():
            self._data = self._leggi()

    def load(self, key: str) -> Any:
        self._refresh()
        return self._data.get(key)

    def list(self, prefix: str) -> list[str]:
        self._refresh()
        return sorted(k for k in self._data if k.startswith(prefix))

    def emit(self, topic: str, payload: Any) -> None:
        self.events_log.append({"topic": topic, "payload": payload})


_ENV_EXPORTS_PATH = "MASTERS_DD_EXPORTS_PATH"

# ADR 010: estensioni che il verbo export puo' produrre — il formato e'
# reso da template (quindi influenzabile da input utente): mai un nome
# file arbitrario, mai path traversal.
EXPORT_EXTENSIONS = frozenset(
    {"json", "md", "markdown", "txt", "csv", "brew", "zip", "pdf", "canvas"}
)


def default_exports_path() -> Path:
    return Path(__file__).resolve().parents[2] / "var" / "exports"


class ExportDirPort:
    """Porta export (ADR 010): directory di file testuali, scrittura
    atomica. La porta ASSEGNA il nome: il contatore deriva dai file gia'
    presenti (la directory e' la verita' persistente) — un interprete
    nuovo non riparte da export_1 e non sovrascrive l'export di una
    sessione precedente (review Codex P1 #555 giro 1). L'estensione
    arriva dal verbo, gia' whitelistata."""

    def __init__(self, path: os.PathLike | str | None = None) -> None:
        if path is None:
            env = os.environ.get(_ENV_EXPORTS_PATH)
            path = env if env else default_exports_path()
        self.path = Path(path)

    def write(self, ext: str, content: str) -> str:
        n = 1
        if self.path.exists():
            for f in self.path.glob("export_*.*"):
                if f.suffix == ".tmp":
                    continue
                try:
                    n = max(n, int(f.name.split(".")[0].removeprefix("export_")) + 1)
                except ValueError:
                    pass  # ponytail: nome non numerico non conteggia
        name = f"export_{n}.{ext}"
        self.path.mkdir(parents=True, exist_ok=True)
        tmp = self.path / (name + ".tmp")
        try:
            tmp.write_text(content, encoding="utf-8")
            os.replace(tmp, self.path / name)
        finally:
            tmp.unlink(missing_ok=True)  # come JsonFilePort.save (#582)
        return name
