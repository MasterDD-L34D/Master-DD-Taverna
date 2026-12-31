import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
STRICT_DIR = REPO_ROOT / "src/data/builds/strict"
ORACLE_VARIANTS = (
    STRICT_DIR / "oracle/oracle_ghoran_spirit_guide_seer_lvl05.json",
    STRICT_DIR / "oracle/oracle_ghoran_spirit_guide_seer_lvl10.json",
)
ABILITY_KEYS = ("FOR", "DES", "COS", "INT", "SAG", "CAR")


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sheet_copies(payload):
    composite_build = payload["composite"]["build"]
    return {
        "export": payload["export"]["sheet_payload"],
        "composite.build.export": composite_build["export"]["sheet_payload"],
        "composite.build": composite_build["sheet_payload"],
        "root": payload["sheet_payload"],
    }


def test_strict_sheet_levels_match_request():
    for path in sorted(STRICT_DIR.rglob("*.json")):
        payload = _load(path)
        expected = payload["request"]["level"]
        for location, sheet in _sheet_copies(payload).items():
            levels = [entry["livelli"] for entry in sheet["classi"]]
            assert levels == [expected], f"{path}:{location}: {levels} != {[expected]}"


def test_oracle_level_dependent_fields_are_coherent():
    for path in ORACLE_VARIANTS:
        payload = _load(path)
        expected = payload["request"]["level"]
        sheets = _sheet_copies(payload)
        canonical = sheets["export"]

        for location, sheet in sheets.items():
            assert sheet == canonical, f"{path}:{location}: copia non allineata"

        for key in ABILITY_KEYS:
            assert (
                canonical["statistiche"][key]
                == payload["build_state"]["statistics"][key]
            )
        assert (
            canonical["statistiche"]["attacco"]
            == payload["benchmark"]["statistics"]["attacco"]
        )
        assert (
            canonical["statistiche"]["ca"] == payload["benchmark"]["statistics"]["ca"]
        )
        assert payload["qa"]["ruling_expert"]["context"]["level"] == expected
        assert payload["qa"]["checkpoints"]["level"] == expected
