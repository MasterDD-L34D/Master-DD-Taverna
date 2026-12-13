"""Gate ES1 (piano planning/2026-10-26-esecutore-dsl-fase0.md).

Replay deterministico di comandi reali di minmax_builder + copertura G2
+ gate statico G3. Zero LLM, zero random/now nei comandi di replay.
"""

import copy
import json
import re
from pathlib import Path

import pytest

from src.dsl.loader import Kernel, load_kernel
from src.dsl.interpreter import DslAbort, Interpreter
from src.dsl.state import get_path, set_path

MODULES = Path(__file__).resolve().parent.parent / "src" / "modules"


@pytest.fixture(scope="module")
def kernel() -> Kernel:
    return load_kernel(MODULES)  # tutti i moduli: per G2 copertura e G3


@pytest.fixture(scope="module")
def kernel_minmax() -> Kernel:
    # replay G1: solo kernel + minmax — nomi comando omonimi tra moduli
    # (es. /update_build in Taverna_NPC) risolti dal perimetro del replay
    return load_kernel(MODULES, only=("minmax_builder.txt",))


@pytest.fixture()
def interp(kernel_minmax: Kernel):
    return Interpreter(kernel_minmax)


# ---- G1 replay: semantica reale dei file (oracoli seguono il modulo) ----


def test_toggle_rules_pfs_on(interp: Interpreter):
    interp.run_command("/toggle_rules", pfs="on")
    assert interp.state["build_state"]["rules"]["pfs_active"] is True
    # binding D8: abp/eitr NON passati -> condizione falsa, nessuna scrittura
    assert not interp.state["build_state"]["rules"].get("abp_active")


def test_toggle_rules_abp_off(interp: Interpreter):
    interp.state["build_state"].setdefault("rules", {})["abp_active"] = True
    interp.run_command("/toggle_rules", abp="off")
    assert interp.state["build_state"]["rules"]["abp_active"] is False


def test_update_build_merge_parciale(interp: Interpreter):
    before = copy.deepcopy(interp.state)
    interp.run_command("/update_build", nome="Grog", razza="Mezzorco")
    bs = interp.state["build_state"]
    # ADR 008 (ri-pin 2026-10-27): i campi dichiarati-non passati NON sono
    # piu' azzerati a None — le scritture su param non legato sono no-op e
    # i campi restano ASSENTI; statistiche_chiave azzerato e poi RICOSTRUITO
    # dai derived del comando stesso; fonti_meta svuotato dalla scan branch
    for campo in (
        "ruolo",
        "classi",
        "statistiche",
        "salvezze",
        "tratti",
        "background",
        "fonti",
    ):
        assert campo not in bs, f"{campo} atteso assente, trovato {bs[campo]!r}"
    assert bs["nome"] == "Grog"
    assert bs["razza"] == "Mezzorco"
    assert bs["statistiche_chiave"] == {"CA": 10, "meta_tier": "Tier1"}
    assert bs["fonti_meta"] == []
    assert bs["derived"]["core"] == {"initiative_mod": 0, "speed_total": 30}
    # evento aggregato ADR 008: il merge parziale e' documentato, mai silenzioso
    ev = [e for e in interp.events if "update_parziale" in e]
    assert ev and ev[0]["update_parziale"]["comando"] == "/update_build"
    # nessuna mutazione fuori dai campi del comando, i suoi derivati e i
    # sotto-stati scritti dal /run_benchmark annidato (meta_cache, label)
    diff = {
        k
        for k in interp.state["build_state"]
        if interp.state["build_state"][k] != before["build_state"].get(k)
    }
    atteso = {
        "nome",
        "razza",
        "statistiche_chiave",
        "fonti_meta",
        "sinergie",
        "derived",
        "benchmarks",
        "meta_cache",
        "benchmark_reference_label",
    }
    assert diff <= atteso, f"mutazioni fuori perimetro: {diff - atteso}"


def test_set_profile_param_non_passato_assente(interp: Interpreter):
    interp.run_command("/set_profile", lingue="Elfico, Comune", allineamento="CN")
    profile = interp.state["build_state"]["profile"]
    assert profile["lingue"] == "Elfico, Comune"
    assert profile["allineamento"] == "CN"
    # ADR 008 (ri-pin 2026-10-27): xp dichiarato non passato = non legato:
    # la scrittura e' no-op, la chiave resta ASSENTE (non None)
    assert "xp" not in profile


# ---- G2 copertura: ogni comando dei moduli classificato ----


def test_copertura_comandi(kernel: Kernel, tmp_path):
    report = Interpreter(kernel).coverage_report()
    (tmp_path / "dsl_coverage.json").write_text(
        json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    assert report["totale"] >= 240, f"comandi attesi >= 240, {report['totale']}"
    assert not report["errore"], f"verbi sconosciuti: {report['errore'][:10]}"
    # i verbi no-op devono essere dichiarati (lista nominale), non silenziosi
    assert isinstance(report["no_op_cmds"], list)


# ---- G3 statico: compile logic + parse template ----
# Lista nominale pinna i 18 referti attesi (misura 2026-10-27, cantiere 0):
# documentazione brew di meta_doc (5) e mini-lingua @var@ dello state_machine
# di Taverna_NPC (13) — fuori perimetro fino a decisione ES2. Le comprehension
# Python (4) e il dict vuoto di /risk_heatmap sono stati curati in cantiere 0.
G3_PIN = {
    "Taverna_NPC.txt: state_machine.GameMode.BackgroundTraits.items.actions[1].params.gp",
    "Taverna_NPC.txt: state_machine.GameMode.BackgroundTraits.traits.guards[0].condition",
    "Taverna_NPC.txt: state_machine.GameMode.BackgroundTraits.traits.when",
    "Taverna_NPC.txt: state_machine.GameMode.BackgroundTraits.traits_random.actions[0].with.total",
    "Taverna_NPC.txt: state_machine.GameMode.BackgroundTraits.traits_random.when",
    "Taverna_NPC.txt: state_machine.GameMode.Gambling.play.actions[2].then[0].params.gp",
    "Taverna_NPC.txt: state_machine.GameMode.Gambling.play.actions[2].then[1].value",
    "Taverna_NPC.txt: state_machine.GameMode.KingdomTurn.when",
    "Taverna_NPC.txt: state_machine.GameMode.MassCombat.when",
    "Taverna_NPC.txt: state_machine.GameMode.OnboardingTheme.gender_age.actions[2].output",
    "Taverna_NPC.txt: state_machine.GameMode.OnboardingTheme.portrait.actions[0].then[1].output",
    "Taverna_NPC.txt: state_machine.GameMode.SoloLoop.actions[0].with.ctt_map",
    "Taverna_NPC.txt: state_machine.GameMode.SoloLoop.actions[0].with.traits",
    "meta_doc.txt: commands./brew_lint.action[0].output",
    "meta_doc.txt: commands./render_brew_example.action[0].cases[13].do[0].output",
    "meta_doc.txt: commands./render_brew_example.action[0].cases[14].do[0].output",
    "meta_doc.txt: commands./render_brew_example.action[0].cases[15].do[0].output",
    "meta_doc.txt: commands./render_brew_example.action[0].cases[17].do[0].output",
}


def test_g3_statico(kernel: Kernel):
    esiti = kernel.static_check()
    assert esiti["logic_errori"] == [], esiti["logic_errori"][:5]
    # ADR 008 (Codex P2 giro 4): il divieto value:null e' un gate vero,
    # non solo un campo restituito — sui moduli del repo deve essere vuoto
    assert esiti["null_errori"] == [], esiti["null_errori"][:5]
    # BASSA-13: pin normalizzato — gli indici degli array non contano
    # (fix modulo che sposta una action non deve far saltare il gate);
    # vige il vincolo "nessun referto nuovo e conteggio non cresce"
    # (evita il treadmill da indici senza perdere la segnalazione).
    norm = lambda s: re.sub(r"\[\d+\]", "[]", s)
    pin = {norm(t) for t in G3_PIN}
    prefissi = {
        norm(t.split(": TemplateSyntaxError")[0]) for t in esiti["template_errori"]
    }
    assert prefissi <= pin, f"nuovi referti non pinna: {sorted(prefissi - pin)[:5]}"
    assert len(esiti["template_errori"]) <= len(
        G3_PIN
    ), f"referti cresciuti: {len(esiti['template_errori'])} > {len(G3_PIN)}"


# ---- difese (rilevi ALTA/MEDIA della review Claude su PR #550) ----
# Kernel sintetici in tmp_path: load_kernel prende una directory, quindi
# un mini modulo YAML basta per isolare ogni difesa.


def _mini(tmp_path: Path, yaml_text: str) -> Kernel:
    (tmp_path / "mini.txt").write_text(yaml_text, encoding="utf-8")
    return load_kernel(tmp_path)


RECURSIVI = """
commands:
  /a:
    action: [{command: /b}]
  /b:
    action: [{command: /a}]
"""


def test_ricorsione_command_abortisce(tmp_path):
    # ALTA-2: /a <-> /b devono abortire con DslAbort, non con RecursionError
    with pytest.raises(DslAbort):
        Interpreter(_mini(tmp_path, RECURSIVI)).run_command("/a")


def test_helper_import_non_permesso(tmp_path):
    # ALTA-1: la whitelist import deve mordere davvero (import os -> ImportError)
    k = _mini(
        tmp_path,
        "helpers:\n  bad:\n    logic: |\n      import os\n      return 1\n"
        "commands:\n  /go:\n    action: [{call: bad}]\n",
    )
    with pytest.raises(ImportError):
        Interpreter(k).run_command("/go")


def test_helper_eval_negato(tmp_path):
    # ALTA-1: senza builtins veri nel globals, eval non esiste -> NameError
    k = _mini(
        tmp_path,
        "helpers:\n  bad:\n    logic: |\n      return eval('1+1')\n"
        "commands:\n  /go:\n    action: [{call: bad}]\n",
    )
    with pytest.raises(NameError):
        Interpreter(k).run_command("/go")


def test_foreach_su_nome_scratch_e_stato(tmp_path):
    # ALTA-3: foreach su nome senza punto risolve nello stato (non i caratteri)
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - set: items\n        value: [1, 2]\n"
        "      - foreach: items\n        actions:\n"
        "          - output: '{{ item }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.output_log == ["1", "2"]


def test_foreach_nome_mancante_evento_e_stato_intatto(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - foreach: nome_mancante\n        actions:\n"
        "          - set: build_state.colpito\n            value: 1\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.events and "foreach_non_risolto" in it.events[0]
    assert "colpito" not in it.state["build_state"]


def test_parse_json_in_scratch_e_foreach(tmp_path):
    # ALTA-3: lo scratch e' consultato dal foreach (parse_json -> as -> loop)
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        '      - parse_json: {input: \'[{"v": 1}, {"v": 2}]\', as: rows}\n'
        "      - foreach: rows\n        actions:\n"
        "          - output: '{{ item.v }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.output_log == ["1", "2"]


def test_parse_json_annidato_troppo_e_jsondecodeerror_non_recursionerror(tmp_path):
    # come il JSON malformato (ADR 016, "Rinviati"): niente RecursionError grezzo
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [x]\n    action:\n"
        "      - parse_json: {input: '{{ x }}', as: r}\n",
    )
    with pytest.raises(json.JSONDecodeError):
        Interpreter(k).run_command("/go", x="[" * 100_000 + "]" * 100_000)


def test_action_dict_singolo_normalizzato(tmp_path):
    # MEDIA-4: then: {command: /x} (dict invece di lista) non e' piu' silenzioso
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - if: '{{ 1 }}'\n        then: {command: /inner}\n"
        "  /inner:\n    action: [{set: build_state.x, value: ok}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.state["build_state"]["x"] == "ok"


def test_argomenti_posizionali_legati_e_extra_segnalati(tmp_path):
    # MEDIA-5: /bench -q lega -q al primo param dichiarato; l'extra e' evento
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [q]\n"
        "    action: [{set: build_state.q, value: '{{ q }}'}]\n"
        "  /bare:\n    action: [{output: x}]\n"
        "  /go:\n    action:\n      - command: /inner -q\n"
        "      - command: /bare extra\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.state["build_state"]["q"] == "-q"
    assert any("argomento_posizionale_scolto" in e for e in it.events)


def test_precedenza_stato_su_dati_modulo(tmp_path):
    # MEDIA-6: una chiave di stato vince sul dato top-level omonimo del modulo
    k = _mini(
        tmp_path,
        "saluto: dal_modulo\ncommands:\n  /go:\n    action:\n"
        "      - set: build_state.saluto\n        value: dallo_stato\n"
        "      - output: '{{ saluto }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.output_log == ["dallo_stato"]


def test_scratch_non_tracima_al_chiamante(tmp_path):
    # MEDIA-8: lo scratch scritto da un comando annidato muore con lui
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    action:\n"
        "      - parse_json: {input: '[1]', as: leaked}\n"
        "  /go:\n    action:\n      - command: /inner\n"
        "      - foreach: leaked\n        actions:\n"
        "          - output: '{{ item }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.output_log == []
    assert any("foreach_non_risolto" in e for e in it.events)


def test_templates_in_scende_nei_cases(tmp_path):
    # BASSA-10: il gate G2 vede i template citati dentro cases[].do
    k = _mini(
        tmp_path,
        "ui_templates:\n  ok: fine\n"
        "commands:\n  /go:\n    action:\n"
        "      - switch: '{{ 1 }}'\n        cases:\n"
        "          - when: '1'\n            do:\n"
        "              - output_template: ok\n"
        "          - when: '2'\n            do:\n"
        "              - output_template: mancante\n",
    )
    report = Interpreter(k).coverage_report()
    assert report["errore"], "template mancante dentro cases non segnalato"
    assert report["errore"][0]["template_mancanti"] == ["mancante"]


def test_lookup_primo_token_nomi_con_firma(tmp_path):
    # BASSA-13: il dizionario chiave per nome intero, il modello scrive il
    # primo token; il placeholder <set_id> lega il posizionale
    k = _mini(
        tmp_path,
        "commands:\n"
        '  /quiz_bestworst <set_id> best="<opzione>" worst="<opzione>":\n'
        "    action: [{set: build_state.scelta, value: '{{ set_id }}'}]\n"
        "  /go:\n    action: [{command: '/quiz_bestworst s01 best=a worst=b'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.state["build_state"]["scelta"] == "s01"


def test_set_ricorsivo_su_mapping_e_liste(tmp_path):
    # Codex P1: value mapping/lista con template annidati -> resi, non literal
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [nome]\n    action:\n"
        "      - set: build_state.anagrafica\n        value:\n"
        "          nome: '{{ nome }}'\n          tags: ['{{ nome }}']\n",
    )
    it = Interpreter(k)
    it.run_command("/go", nome="Ada")
    assert it.state["build_state"]["anagrafica"] == {"nome": "Ada", "tags": ["Ada"]}


def test_command_con_template_reso_prima_di_tokenizzare(tmp_path):
    # Codex P2: /inner count={{ n or 3 }} lega count=3, non count="{{"
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [count]\n"
        "    action: [{set: build_state.count, value: '{{ count }}'}]\n"
        "  /go:\n    action: [{command: '/inner count={{ n or 3 }}'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.state["build_state"]["count"] == 3  # int nativo, non stringa


def test_helper_sotto_namespace(tmp_path):
    # Codex P3: helpers Echo.saluta (namespace) caricati e chiamabili via call
    k = _mini(
        tmp_path,
        "helpers:\n  Echo:\n    saluta:\n      params: [nome]\n"
        "      logic: |\n        return 'ciao ' + nome\n"
        "commands:\n  /go:\n    action:\n"
        "      - call: Echo.saluta\n        with: {nome: Ada}\n"
        "        return_as: res\n      - output: '{{ res }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.output_log == ["ciao Ada"]


def test_compute_forma_espresione(tmp_path):
    # Codex P4: logic template su riga unica = espressione, non corpo Python
    k = _mini(
        tmp_path,
        "helpers:\n  doppia:\n    params: [x]\n    logic: |\n      return x * 2\n"
        "commands:\n  /go:\n    params: [n, q, v]\n    action:\n"
        "      - compute: uno\n        logic: '{{ doppia(n) }}'\n"
        "      - compute: due\n        logic: '{{q|int}} * {{v|float}}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go", n=4, q=3, v=2.5)
    assert it.state["uno"] == 8
    assert it.state["due"] == 7.5


# ---- ES2: update parziale (ADR 008 — merge su param non legato) ----

UPDATE_MINI = """
commands:
  /update:
    params: [nome, ruolo, classi]
    action:
      - set: build_state.nome
        value: "{{ nome }}"
      - set: build_state.ruolo
        value: "{{ ruolo }}"
      - set: build_state.classi
        value: "{{ classi }}"
"""


def test_update_parciale_merge_e_evento(tmp_path):
    # param non legato: no-op, lo stato conserva il valore esistente
    it = Interpreter(_mini(tmp_path, UPDATE_MINI))
    it.state["build_state"]["ruolo"] = "Tank"
    it.run_command("/update", nome="Grog")
    assert it.state["build_state"]["nome"] == "Grog"
    assert it.state["build_state"]["ruolo"] == "Tank"  # non azzerato
    ev = [e for e in it.events if "update_parziale" in e]
    assert ev, f"evento mancante: {it.events}"
    assert ev[0]["update_parziale"]["comando"] == "/update"
    assert ev[0]["update_parziale"]["saltati"] == [
        "build_state.ruolo",
        "build_state.classi",
    ]


def test_param_none_esplicito_e_cancellazione_voluta(tmp_path):
    # None PASSATO esplicitamente e' legato: scrive None, non e' un salto
    it = Interpreter(_mini(tmp_path, UPDATE_MINI))
    it.run_command("/update", nome="Grog", ruolo=None)
    assert "ruolo" in it.state["build_state"]  # scritto (None), non saltato
    ev = [e for e in it.events if "update_parziale" in e]
    assert "build_state.ruolo" not in ev[0]["update_parziale"]["saltati"]


def test_template_misto_salta_intera_action(tmp_path):
    # '{{nome}} {{ruolo}}' con ruolo non legato: niente scrittura parziale falsa
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [nome, ruolo]\n    action:\n"
        '      - set: build_state.etichetta\n        value: "{{ nome }} {{ ruolo }}"\n',
    )
    it = Interpreter(k)
    it.run_command("/go", nome="Grog")
    assert "etichetta" not in it.state["build_state"]
    assert any(
        "build_state.etichetta" in e.get("update_parziale", {}).get("saltati", [])
        for e in it.events
    )


def test_contaminazione_scratch_return_as(tmp_path):
    # call saltato con return_as -> tmp non legato per il resto del comando
    k = _mini(
        tmp_path,
        "helpers:\n  doppia:\n    params: [v]\n    logic: |\n      return (v or 0) * 2\n"
        "commands:\n  /go:\n    params: [x]\n    action:\n"
        "      - call: doppia\n        with: {v: '{{ x }}'}\n        return_as: tmp\n"
        "      - set: build_state.risultato\n        value: '{{ tmp }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert "risultato" not in it.state["build_state"]
    saltati = [e for e in it.events if "update_parziale" in e][0]["update_parziale"][
        "saltati"
    ]
    assert "call:doppia" in saltati and "build_state.risultato" in saltati


def test_spec_comando_token_non_legato_scolto(tmp_path):
    # '/inner count={{ n }}' con n non legato: il token viene scartato e
    # /inner vede count non legato (no wipe silenzioso 'count=None')
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [count]\n"
        "    action: [{set: build_state.count, value: '{{ count }}'}]\n"
        "  /go:\n    params: [n]\n    action: [{command: '/inner count={{ n }}'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert "count" not in it.state["build_state"]
    eventi = [e["update_parziale"] for e in it.events if "update_parziale" in e]
    assert any(
        ev["comando"] == "/inner" and ev["param_non_legati"] == ["count"]
        for ev in eventi
    )
    assert any(any(s.startswith("arg:") for s in ev["saltati"]) for ev in eventi)


def test_value_null_vietato_al_caricamento(tmp_path):
    # value: null su verbo mutante = gate rosso (ADR 008, divieto)
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action: [{set: build_state.x, value: null}]\n",
    )
    esiti = k.static_check()
    assert esiti["null_errori"], "divieto value:null non rilevato"


def test_value_assente_su_set_vietato(tmp_path):
    # value mancante su set (a.get('value') -> None) = stesso wipe: vietato
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action: [{set: build_state.x}]\n",
    )
    assert k.static_check()["null_errori"], "value assente non rilevato"


# ---- ES2: review Codex PR #553 (4 findings P2) ----


def test_nome_da_chiave_stato_flatten_non_saltato(tmp_path):
    # Codex P2-1: '{{ name }}' che risolve a una chiave flatten di stato
    # (ctx.update(root) in _ctx) NON e' non legato: la scrittura avviene
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - set: build_state.name\n        value: Grog\n"
        "      - set: build_state.copia\n        value: '{{ name }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.state["build_state"]["copia"] == "Grog"
    assert not [e for e in it.events if "update_parziale" in e]


def test_guardia_is_not_none_mantiene_semantica_pre_es2(tmp_path):
    # Codex P2-2: le CONDIZIONI vedono il param dichiarato-non passato come
    # None (semantica pre-ES1, ADR 008: guardie mai scansionate). Senza il
    # fix, Undefined is not none -> True ed il ramo then scrive lo stesso
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [n]\n    action:\n"
        "      - if: '{{ n is not none }}'\n"
        "        then: [{set: build_state.x, value: pieno}]\n"
        "      - set: build_state.fuori\n        value: sempre\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert "x" not in it.state["build_state"]  # ramo then NON entrato
    assert it.state["build_state"]["fuori"] == "sempre"
    it2 = Interpreter(k)
    it2.run_command("/go", n=5)
    assert it2.state["build_state"]["x"] == "pieno"


def test_posizionale_dropped_non_shifta_i_successivi(tmp_path):
    # Codex P2-3: '/inner {{ a }} {{ b }}' con solo b legato: il token di a
    # e' scartato ma il suo slot posizionale resta — b arriva a 'second'
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [first, second]\n"
        "    action:\n"
        "      - set: build_state.f\n        value: '{{ first }}'\n"
        "      - set: build_state.s\n        value: '{{ second }}'\n"
        "  /go:\n    params: [b]\n"
        "    action: [{command: '/inner {{ a }} {{ b }}'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go", b="B")
    assert it.state["build_state"]["s"] == "B"
    assert "f" not in it.state["build_state"]


def test_quoted_arg_con_template_dropped_intero(tmp_path):
    # Codex P2-4: 'text="{{ n }} suffix"' con n non legato: l'argomento
    # quoted e' UN token — drop intero, mai ValueError di shlex per quote
    # spezzate ne' scrittura parziale
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [text]\n"
        "    action: [{set: build_state.t, value: '{{ text }}'}]\n"
        "  /go:\n    params: [n]\n"
        "    action: [{command: '/inner text=\"{{ n }} suffix\"'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert "t" not in it.state["build_state"]
    saltati = [
        s for e in it.events for s in e.get("update_parziale", {}).get("saltati", [])
    ]
    assert any(s.startswith("arg:") for s in saltati)
    # con n legato il quoted arg rende intero e viene scritto
    it2 = Interpreter(k)
    it2.run_command("/go", n="N")
    assert it2.state["build_state"]["t"] == "N suffix"


# ---- ES2: review Codex PR #553 giro 2 (3 findings P2) ----


def test_filtro_o_aritmetica_su_non_legato_dropped_prima_del_render(tmp_path):
    # Codex P2 (giro 2): '/inner count={{ n|int }}' con n omesso — la
    # sentinella-stringa verrebbe coercita dal filtro (count=0, wipe muto)
    # e '{{ n + 1 }}' abortirebbe col TypeError. Il token va droppato PRIMA
    # del render: nessuna scrittura, nessun abort, arg: registrato
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [count]\n"
        "    action: [{set: build_state.c, value: '{{ count }}'}]\n"
        "  /go:\n    params: [n]\n"
        "    action:\n"
        "      - command: '/inner count={{ n|int }}'\n"
        "      - command: '/inner count={{ n + 1 }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")  # non deve alzare TypeError
    assert "c" not in it.state["build_state"]
    saltati = [
        s for e in it.events for s in e.get("update_parziale", {}).get("saltati", [])
    ]
    assert len([s for s in saltati if s.startswith("arg:")]) == 2


def test_fallback_per_occorrenza_non_per_nome(tmp_path):
    # Codex P2 (giro 2): '{{ n|default("fallback") }} {{ n }}' con n omesso
    # — l'occorrenza NON protetta rende il template misto: salta tutto
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [n]\n"
        "    action:\n"
        "      - set: build_state.x\n"
        "        value: '{{ n|default(\"fallback\") }} {{ n }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert "x" not in it.state["build_state"]
    it2 = Interpreter(k)
    it2.run_command("/go", n="N")
    assert it2.state["build_state"]["x"] == "N N"  # n legato: default non scatta


def test_call_saltato_invalida_scratch_stale(tmp_path):
    # Codex P2 (giro 2): call con return_as saltata dopo che tmp e' stato
    # valorizzato — il valore stale non deve sopravvivere: il set dipendente
    # salta (tmp e' di nuovo non risolvibile)
    k = _mini(
        tmp_path,
        "helpers:\n  doppia:\n    params: [v]\n    logic: |\n      return (v or 0) * 2\n"
        "commands:\n  /go:\n    params: [n]\n    action:\n"
        "      - call: doppia\n        with: {v: 1}\n        return_as: tmp\n"
        "      - call: doppia\n        with: {v: '{{ n }}'}\n        return_as: tmp\n"
        "      - set: build_state.risultato\n        value: '{{ tmp }}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert "risultato" not in it.state["build_state"]
    saltati = [
        s for e in it.events for s in e.get("update_parziale", {}).get("saltati", [])
    ]
    assert "call:doppia" in saltati and "build_state.risultato" in saltati


# ---- ES2: review Codex PR #553 giro 3 (2 findings P2) ----


def test_variabili_locali_jinja_non_sono_non_legate(tmp_path):
    # Codex P2 (giro 3): le variabili bound dai loop/set interni al
    # template ('{% for x in values %}{{ x }}') NON sono dipendenze esterne:
    # la scansione deve essere scope-aware come find_undeclared_variables
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [values]\n"
        "    action:\n"
        "      - set: build_state.xs\n"
        "        value: '{% for x in values %}{{ x }}{% endfor %}'\n",
    )
    it = Interpreter(k)
    it.run_command("/go", values=[1, 2])
    assert it.state["build_state"]["xs"] == 12  # native env: output adiacenti
    assert not [e for e in it.events if "update_parziale" in e]


def test_uguale_in_template_non_rende_named_l_argomento(tmp_path):
    # Codex P2 (giro 3): '{{ n == 1 }}' e' un argomento POSIZIONALE (l'= e'
    # dentro l'espressione): renderizzato a 'True' deve legarsi al param
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [flag]\n"
        "    action: [{set: build_state.f, value: '{{ flag }}'}]\n"
        "  /go:\n    params: [n]\n"
        "    action: [{command: '/inner {{ n == 1 }}'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go", n=1)
    assert it.state["build_state"]["f"] is True  # bool nativo dal render


# ---- ES2: review Codex PR #553 giro 4 (2 findings P2 + gate collegato) ----


def test_fallback_protetto_maschera_param_omesso_su_omonimo_stato(tmp_path):
    # Codex P2 (giro 4): '{{ n or 3 }}' con n dichiarato omesso deve
    # risolvere il fallback (3, semantica pre-ES1), non l'omonima chiave di
    # stato (build_state.n = 7)
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [n]\n"
        "    action:\n"
        "      - set: build_state.altro\n        value: '{{ n or 3 }}'\n",
    )
    it = Interpreter(k)
    it.state["build_state"]["n"] = 7
    it.run_command("/go")
    assert it.state["build_state"]["altro"] == 3


def test_template_che_espande_in_piu_argomenti_mantiene_slot(tmp_path):
    # Codex P2 (giro 4): '{{ words }}' non quotato con words='one two' rende
    # DUE argomenti shlex — i successivi argomenti prendono gli slot in
    # sequenza ('tail' non va scartato)
    k = _mini(
        tmp_path,
        "commands:\n  /inner:\n    params: [first, second, third]\n"
        "    action:\n"
        "      - set: build_state.f\n        value: '{{ first }}'\n"
        "      - set: build_state.s\n        value: '{{ second }}'\n"
        "      - set: build_state.t\n        value: '{{ third }}'\n"
        "  /go:\n    params: [words]\n"
        "    action: [{command: '/inner {{ words }} tail'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go", words="one two")
    assert it.state["build_state"]["f"] == "one"
    assert it.state["build_state"]["s"] == "two"
    assert it.state["build_state"]["t"] == "tail"


# ---- ES2-a1: archivio sessione (ADR 009) ----


class FakePort:
    """Porta in-memory (ADR 009): i verbi non toccano disco/bus diretti."""

    def __init__(self):
        self.data: dict = {}
        self.events_log: list = []

    def save(self, key, value):
        self.data[key] = value

    def load(self, key):
        return self.data.get(key)

    def list(self, prefix):
        return sorted(k for k in self.data if k.startswith(prefix))

    def emit(self, topic, payload):
        self.events_log.append({"topic": topic, "payload": payload})


SESSIONE_MINI = """
commands:
  /save:
    params: [nome]
    action:
      - set: build_state.nome
        value: '{{ nome }}'
      - save_session:
          key: 'build_{{ nome }}'
          value: '{{ build_state }}'
  /load:
    params: [nome]
    action:
      - load_session:
          key: 'build_{{ nome }}'
          as: loaded
      - if: '{{ loaded is not none }}'
        then:
          - set: build_state.riportato
            value: '{{ loaded.nome }}'
  /list:
    action:
      - list_session_keys:
          prefix: build_
          as: keys
      - set: build_state.n_keys
        value: '{{ keys | length }}'
"""


def test_save_e_load_session_via_porta(tmp_path):
    # ADR 009: save scrive il nodo reso sulla porta, load lo riporta e la
    # guardia 'is not None' dei moduli funziona
    k = _mini(tmp_path, SESSIONE_MINI)
    port = FakePort()
    it = Interpreter(k, port=port)
    it.state["build_state"]["punteggi"] = {"for": 16}
    it.run_command("/save", nome="Grog")
    assert port.data["build_Grog"]["punteggi"] == {"for": 16}
    it.run_command("/load", nome="Grog")
    assert it.state["build_state"]["riportato"] == "Grog"


def test_load_assente_da_none_e_nessun_evento_difetto(tmp_path):
    k = _mini(tmp_path, SESSIONE_MINI)
    port = FakePort()
    it = Interpreter(k, port=port)
    it.run_command("/load", nome="Mancante")
    assert "riportato" not in it.state["build_state"]
    assert not [e for e in it.events if "load" in str(e)]


def test_list_session_keys_filtra_per_prefisso(tmp_path):
    k = _mini(tmp_path, SESSIONE_MINI)
    port = FakePort()
    port.data = {"build_A": {}, "build_B": {}, "enc_C": {}}
    it = Interpreter(k, port=port)
    it.run_command("/list")
    assert it.state["build_state"]["n_keys"] == 2


def test_chiave_sessione_non_valida_rifiutata(tmp_path):
    # ADR 009 (confine fiducia): la chiave resa e' whitelist; il rifiuto e'
    # un evento, mai una sanificazione silenziosa
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [nome]\n    action:\n"
        "      - save_session:\n"
        "          key: 'build_{{ nome }}'\n          value: x\n",
    )
    port = FakePort()
    it = Interpreter(k, port=port)
    it.run_command("/go", nome="../escape")
    assert not port.data
    assert any("chiave" in str(e) for e in it.events)


def test_emit_event_su_porta(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [termine]\n    action:\n"
        "      - emit_event:\n"
        "          topic: explain.theme\n"
        "          payload: {termine: '{{ termine }}', from: Test}\n",
    )
    port = FakePort()
    Interpreter(k, port=port).run_command("/go", termine="Attacco")
    assert port.events_log == [
        {"topic": "explain.theme", "payload": {"termine": "Attacco", "from": "Test"}}
    ]


def test_replace_placeholder_nella_variabile_di_loop(tmp_path):
    # forma reale di minmax_builder /run_benchmark: il pattern contiene il
    # placeholder letterale <classe>, risolto prima della search
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - set: local.classe\n        value: chierico\n"
        "      - foreach: meta_reference.patterns\n        loop_as: pattern\n"
        "        actions:\n"
        "          - replace_placeholder: <classe>\n"
        "            with: '{{ local.classe }}'\n"
        "          - output: '{{ pattern }}'\n",
    )
    k.data["meta_reference"] = {"patterns": ["DPR <classe> build", "<classe> tier"]}
    it = Interpreter(k)
    it.run_command("/go")
    assert it.output_log == ["DPR chierico build", "chierico tier"]


def test_goto_state_senza_state_machine_evento_e_nessuna_scrittura(tmp_path):
    # ADR 012: senza state_machine dichiarato il flat non e' validabile —
    # evento, mai silenzioso, nessuna scrittura (v4 del test ADR 009:
    # goto_state e' ora eseguibile, il rifiuto resta rendicontato)
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action: [{goto_state: READY}]\n",
    )
    it = Interpreter(k)
    it.run_command("/go")
    assert it.noop_log == []
    assert [e.get("stato_non_valido") for e in it.events] == ["READY"]
    assert "runtime" not in it.state or "current_state" not in it.state.get(
        "runtime", {}
    )


def test_porta_json_persiste_su_disco(tmp_path):
    # ADR 009: JsonFilePort reale — round-trip tra due istanze, scrittura
    # atomica (tmp + os.replace), override del percorso via env
    from src.dsl.store import JsonFilePort

    path = tmp_path / "var" / "sessions" / "store.json"
    p1 = JsonFilePort(path)
    p1.save("build_Grog", {"punteggi": {"for": 16}})
    assert path.exists()
    p2 = JsonFilePort(path)
    assert p2.load("build_Grog") == {"punteggi": {"for": 16}}
    assert p2.list("build_") == ["build_Grog"]
    assert p2.load("mancante") is None


def test_save_e_snapshot_indipendente_dallo_stato_vivo(tmp_path):
    # P1 review Codex #554: la entry salvata non deve mutare quando il
    # build_state vivo viene modificato dopo il save
    k = _mini(tmp_path, SESSIONE_MINI)
    port = FakePort()
    it = Interpreter(k, port=port)
    it.state["build_state"]["punteggi"] = {"for": 16}
    it.run_command("/save", nome="Grog")
    it.state["build_state"]["punteggi"]["for"] = 99
    assert port.data["build_Grog"]["punteggi"]["for"] == 16


def test_porta_onora_env_path(tmp_path, monkeypatch):
    # P2 review Codex #554: MASTERS_DD_SESSIONS_PATH e' l'override di
    # deployment promesso dall'ADR 009, non decorazione
    from src.dsl.store import JsonFilePort

    target = tmp_path / "altro" / "store.json"
    monkeypatch.setenv("MASTERS_DD_SESSIONS_PATH", str(target))
    port = JsonFilePort()
    port.save("build_X", {"a": 1})
    assert target.exists()
    assert JsonFilePort().load("build_X") == {"a": 1}


def test_save_con_param_omesso_non_fabbrica_chiave(tmp_path):
    # P2 review Codex #554 giro 2: il param omesso non deve rendere la
    # chiave valida 'build_None' — la scrittura e' saltata con evento
    k = _mini(tmp_path, SESSIONE_MINI)
    port = FakePort()
    it = Interpreter(k, port=port)
    it.run_command("/save")  # nome omesso
    assert not port.data
    assert any("update_parziale" in str(e) for e in it.events)


def test_due_porte_stesso_file_non_si_sovrascrivono(tmp_path):
    # P1 review Codex #554 giro 2: read-modify-write — il save di B non
    # cancella l'entry scritta da A sulla stessa path
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    JsonFilePort(path).save("build_A", {"x": 1})
    JsonFilePort(path).save("build_B", {"x": 2})
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"build_A": {"x": 1}, "build_B": {"x": 2}}


def test_load_e_list_vedono_save_di_altra_istanza(tmp_path):
    # P2 review Codex #554 giro 5: load/list rinfrescano dal disco — una
    # porta inizializzata PRIMA del save altrui non resta cieca all'entry
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    prima = JsonFilePort(path)
    JsonFilePort(path).save("build_Esterno", {"x": 1})
    assert prima.load("build_Esterno") == {"x": 1}
    assert prima.list("build_") == ["build_Esterno"]


def test_save_di_radice_stato_creata_dinamicamente(tmp_path):
    # P2 review Codex #554 giro 6: forked_build (/fork_build) e forked
    # (/fork_encounter) sono radici create dal comando stesso — _ctx le
    # espone a render, lo skip statico non deve trattarle come non legate
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [variant_id]\n    action:\n"
        "      - set: forked_build.variant_id\n        value: '{{ variant_id }}'\n"
        "      - save_session:\n"
        "          key: 'build_{{ variant_id }}'\n"
        "          value: '{{ forked_build }}'\n",
    )
    port = FakePort()
    Interpreter(k, port=port).run_command("/go", variant_id="variant1")
    assert port.data == {"build_variant1": {"variant_id": "variant1"}}


def test_valore_non_serializzabile_fallisce_esplicito(tmp_path):
    # ADR 009: mai str() silenzioso — evento e nessuna scrittura
    from src.dsl.store import JsonFilePort

    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - call: bad\n        return_as: raw\n"
        "      - save_session:\n"
        "          key: build_x\n"
        "          value: '{{ raw }}'\n",
    )
    # helper che rende un oggetto non JSON-serializzabile
    k.helpers["bad"] = {"params": [], "logic": "return object()", "origin": "t"}
    port = JsonFilePort(tmp_path / "store.json")
    it = Interpreter(k, port=port)
    it.run_command("/go")
    assert not (tmp_path / "store.json").exists()
    assert any("serializ" in str(e) for e in it.events)


def test_moduli_template_senza_is_not_None_maiuscolo():
    # P2 review Codex #554 giro 3: 'is not None' non e' un test jinja valido
    # ("No test named 'None'") — la guardia e' morta sempre falsa. I helper
    # python (logic) possono usare 'is not None' legitimo: si scansionano
    # solo le righe con template {{ ... }}
    for f in sorted(MODULES.glob("*.txt")):
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if "{{" in line and "is not None" in line:
                pytest.fail(f"{f.name}:{i}: 'is not None' in template jinja")


# ---- ES2-a3: verbo export (ADR 010) ----


class FakeExportPort:
    """Porta export in-memory (ADR 010): i verbi non toccano disco.
    Replica la semantica di naming della porta vera: contatore dalla
    directory (qui: dal numero di file scritti)."""

    def __init__(self):
        self.files: dict = {}

    def write(self, ext: str, content: str) -> str:
        name = f"export_{len(self.files) + 1}.{ext}"
        self.files[name] = content
        return name


def test_export_persiste_ultimo_output(tmp_path):
    # forma reale (adventurer_ledger /export_pg_sheet_json): output_template
    # inline + export: json — il file contiene il render del template;
    # exported_path e' leggibile dagli action successivi dello stesso
    # comando (lo scratch non tracima fuori dal comando, MEDIA-8)
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - output_template: |\n"
        '          {"wbl": {{ loot_state.wbl | tojson }}}\n'
        "      - export: json\n"
        "      - output: 'file: {{ exported_path }}'\n",
    )
    port = FakeExportPort()
    it = Interpreter(k, export_port=port)
    # lo stato popolato vince sui dati del kernel nel ctx (MEDIA-6):
    # la forma reale ha loot_state valorizzato dai comandi precedenti
    it.state["loot_state"]["wbl"] = {"current_gp": 100}
    it.run_command("/go")
    assert port.files == {"export_1.json": '{"wbl": {"current_gp": 100}}'}
    assert it.output_log[-1] == "file: export_1.json"


def test_export_formato_con_fallback_quando_param_assente(tmp_path):
    # forma reale (adventurer_ledger /export_loot): il fallback protetto
    # rende il formato, non e' un nome non legato
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [format]\n    action:\n"
        "      - output: loot doc\n"
        "      - export: '{{ format or \"markdown\" }}'\n",
    )
    port = FakeExportPort()
    Interpreter(k, export_port=port).run_command("/go")
    assert list(port.files) == ["export_1.markdown"]


def test_export_formato_non_in_whitelist_rifiutato(tmp_path):
    # confine fiducia (ADR 010): mai un nome file arbitrario da input utente
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [format]\n    action:\n"
        "      - output: doc\n"
        "      - export: '{{ format }}'\n",
    )
    port = FakeExportPort()
    it = Interpreter(k, export_port=port)
    it.run_command("/go", format="../../evil")
    assert not port.files
    assert any("formato" in str(e) for e in it.events)


def test_export_senza_output_evento_e_no_op(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action: [{export: json}]\n",
    )
    port = FakeExportPort()
    it = Interpreter(k, export_port=port)
    it.run_command("/go")
    assert not port.files
    assert any("senza_output" in str(e) for e in it.events)


def test_export_contatore_deterministico_tra_comandi(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /a:\n    action:\n"
        "      - output: doc a\n      - export: json\n"
        "  /b:\n    action:\n"
        "      - output: doc b\n      - export: md\n",
    )
    port = FakeExportPort()
    it = Interpreter(k, export_port=port)
    it.run_command("/a")
    it.run_command("/b")
    assert sorted(port.files) == ["export_1.json", "export_2.md"]


def test_export_dir_port_scrive_su_disco(tmp_path, monkeypatch):
    # ADR 010: ExportDirPort reale — scrittura atomica, env override,
    # rilettura del contatore dalla directory: una seconda istanza NON
    # riparte da export_1 (review Codex P1 #555 giro 1)
    from src.dsl.store import ExportDirPort

    target = tmp_path / "out"
    monkeypatch.setenv("MASTERS_DD_EXPORTS_PATH", str(target))
    p = ExportDirPort()
    assert p.write("json", '{"a": 1}') == "export_1.json"
    assert (target / "export_1.json").read_text(encoding="utf-8") == '{"a": 1}'
    # istanza nuova, stessa directory: il contatore deriva dai file
    assert ExportDirPort().write("md", "x") == "export_2.md"
    assert (target / "export_2.md").exists()
    assert (target / "export_1.json").exists()  # nessuna sovrascrittura


# ---- Namespace comandi: collisioni rendicontate (ADR 011) ----


def test_loader_rendiconda_shadowed_e_vince_ultimo(tmp_path):
    # ADR 011: la sovrascrittura silenziosa diventa ispezionabile —
    # shadowed[name] = origini in ordine di caricamento, vincitore ultimo
    (tmp_path / "aaa_mod.txt").write_text(
        "commands:\n  /go: {action: [{output: da aaa}]}\n", encoding="utf-8"
    )
    (tmp_path / "zzz_mod.txt").write_text(
        "commands:\n  /go: {action: [{output: da zzz}]}\n", encoding="utf-8"
    )
    k = load_kernel(tmp_path)
    assert k.commands["/go"]["origin"] == "zzz_mod.txt"
    assert k.shadowed == {"/go": ["aaa_mod.txt", "zzz_mod.txt"]}


def test_loader_niente_shadowed_senza_collisioni(tmp_path):
    (tmp_path / "uno.txt").write_text(
        "commands:\n  /a: {action: [{output: x}]}\n", encoding="utf-8"
    )
    (tmp_path / "due.txt").write_text(
        "commands:\n  /b: {action: [{output: y}]}\n", encoding="utf-8"
    )
    k = load_kernel(tmp_path)
    assert k.shadowed == {}


def test_censimento_collisioni_moduli_reali(kernel):
    # ADR 011: censimento 2026-10-27 — 22 nomi in collisione su 12 moduli.
    # Chi cura una collisione (rename authoring) aggiorna questo test
    # consapevolmente: il numero e' un gate, non un accidente.
    assert len(kernel.shadowed) == 22
    for nome in ("/update_build", "/status", "/explain_rule", "/export_vtt"):
        assert nome in kernel.shadowed
    # il vincitore e' sempre l'ultima origine della lista (ordine di load)
    for nome, origini in kernel.shadowed.items():
        assert kernel.commands[nome]["origin"] == origini[-1]


def test_coverage_report_espose_shadowed(kernel):
    # ADR 011: i gate G2 vedono le collisioni, mai silenziose
    report = Interpreter(kernel).coverage_report()
    assert len(report["shadowed"]) == 22
    assert "/update_build" in report["shadowed"]


# ---- goto_state eseguibile (ADR 012) -------------------------------------

GOTO_MINI = """\
state_machine:
  states: [IDLE, QUIZ, READY]
  transitions: []
  GameMode:
    TestWiz:
      start: {prompt: "Scegli: 1/2", parse: {"1": {set: x, value: a}}, next: end}
commands:
  /go_quiz: {action: [{goto_state: QUIZ}]}
  /go_bad: {action: [{goto_state: BOGUS}]}
  /go_wiz: {action: [{goto_state: GameMode.TestWiz.start}]}
  /go_badwiz: {action: [{goto_state: GameMode.Nope.start}]}
  /go_empty: {action: [{goto_state: ""}]}
"""


def test_goto_state_flat_scrive_runtime_current_state(tmp_path):
    it = Interpreter(_mini(tmp_path, GOTO_MINI))
    it.run_command("/go_quiz")
    assert get_path(it.state, "runtime.current_state") == "QUIZ"
    assert it.events == []


def test_goto_state_flat_non_valido_evento_e_nessuna_scrittura(tmp_path):
    it = Interpreter(_mini(tmp_path, GOTO_MINI))
    it.run_command("/go_bad")
    assert get_path(it.state, "runtime.current_state") is None
    assert [e.get("stato_non_valido") for e in it.events] == ["BOGUS"]


def test_goto_state_wizard_scrive_e_emette_prompt(tmp_path):
    it = Interpreter(_mini(tmp_path, GOTO_MINI))
    it.run_command("/go_wiz")
    assert get_path(it.state, "runtime.current_state") == "GameMode.TestWiz.start"
    assert it.output_log == ["Scegli: 1/2"]


def test_goto_state_wizard_primo_segmento_sconosciuto(tmp_path):
    it = Interpreter(_mini(tmp_path, GOTO_MINI))
    it.run_command("/go_badwiz")
    assert get_path(it.state, "runtime.current_state") is None
    assert [e.get("stato_non_valido") for e in it.events] == ["GameMode.Nope.start"]


def test_goto_state_target_vuoto_evento(tmp_path):
    it = Interpreter(_mini(tmp_path, GOTO_MINI))
    it.run_command("/go_empty")
    assert it.events and all("stato_non_valido" in e for e in it.events)


def test_goto_state_moduli_reali(kernel: Kernel):
    # ADR 012 pin: /play_game (Taverna_NPC) fa goto wizard con prompt
    it = Interpreter(kernel)
    it.run_command("/play_game")
    assert (
        get_path(it.state, "runtime.current_state") == "GameMode.OnboardingTheme.lang"
    )
    assert any("Scegli lingua" in o for o in it.output_log)


# ---- Verbi dominio: zucchero su helper omonimi (ADR 013) ----------------

DOMAIN_MINI = """\
helpers:
  compute_xp_budget_estimate:
    params: [party_level, party_size]
    logic: |
      return int(party_level) * int(party_size)
commands:
  /enc:
    params: [lvl]
    action:
      - compute_xp_budget_estimate:
          {party_level: "{{lvl}}", party_size: "4", as: xp}
      - output: "XP={{xp}}"
  /enc_noas:
    action:
      - compute_xp_budget_estimate: {party_level: "2", party_size: "3"}
  /enc_unbound:
    params: [mancante]
    action:
      - compute_xp_budget_estimate:
          {party_level: "{{mancante}}", party_size: "4", as: xp}
  /auto:
    action:
      - generate_enemies_from_biome: {biome: x, as: suggeriti}
  /inp:
    action:
      - {input: "x"}
"""


def test_domain_verb_chiama_helper_omonimo(tmp_path):
    it = Interpreter(_mini(tmp_path, DOMAIN_MINI))
    it.run_command("/enc", lvl=3)
    # MEDIA-8: lo scratch di un comando non tracima — il risultato si
    # dimostra nell'output renderizzato nel comando stesso
    assert it.output_log == ["XP=12"]


def test_domain_verb_senza_as_non_scrive_scratch(tmp_path):
    it = Interpreter(_mini(tmp_path, DOMAIN_MINI))
    it.run_command("/enc_noas")
    assert it.noop_log == []
    assert "xp" not in it.scratch


def test_domain_verb_param_non_legato_no_op(tmp_path):
    # ADR 008: param non legato -> il verbo e' no-op, mai un None fabbricato
    it = Interpreter(_mini(tmp_path, DOMAIN_MINI))
    it.run_command("/enc_unbound")
    assert "xp" not in it.scratch


def test_verbo_senza_helper_motivo_non_implementato(tmp_path):
    it = Interpreter(_mini(tmp_path, DOMAIN_MINI))
    it.run_command("/auto")
    assert it.noop_log == [
        {"verb": "generate_enemies_from_biome", "reason": "non_implementato"}
    ]


def test_input_rimosso_da_no_op_rumoreso(tmp_path):
    # ADR 013: `input` fuori da NO_OP — un uso come verbo e' "?" rumoroso,
    # mai swallowing silenzioso
    it = Interpreter(_mini(tmp_path, DOMAIN_MINI))
    it.run_command("/inp")
    assert it.noop_log and it.noop_log[0]["verb"] == "?"


def test_domain_verb_moduli_reali(tmp_path):
    # ADR 013 pin: /auto_balance (Encounter_Designer) — XP = 100*lvl*size*mult
    k = load_kernel(MODULES, only=("Encounter_Designer.txt",))
    it = Interpreter(k)
    it.state["encounter_state"] = {
        "party": {"average_level": 5, "size": 4, "rules": {}},
        "difficulty": {"target": "Moderate"},
        "enemies": [],
    }
    it.run_command("/auto_balance")
    snap = it.state["encounter_state"]["balance_snapshot"]
    assert snap["xp_budget_est"] == 2000
    assert snap["labels"] == ["unrated"]


def test_domain_verb_risolve_bare_ref_a_oggetto_stato(tmp_path):
    # Codex P2 (#558): in_list: loot_state.inventory e' una ref nuda —
    # l'helper deve ricevere la LISTA viva (e mutarla), non la stringa
    mini = """\
helpers:
  find_and_update_item:
    params: [in_list, filter, set]
    logic: |
      items = in_list or []
      key, val = (filter or {}).get("by"), str((filter or {}).get("value"))
      for it in items:
        if str(it.get(key)) == val:
          for k, v in (set or {}).items():
            it[k] = v
          return True
      return False
commands:
  /tagga:
    params: [nome]
    action:
      - find_and_update_item:
          {in_list: loot_state.inventory, filter: {by: name, value: "{{nome}}"}, set: {tagged: true}, as: ok}
      - output: "ok={{ok}}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.state["loot_state"]["inventory"] = [{"name": "spada", "tagged": False}]
    it.run_command("/tagga", nome="spada")
    assert it.state["loot_state"]["inventory"][0]["tagged"] is True
    assert it.output_log == ["ok=True"]


# ---- Wizard input routing (ADR 014) ------------------------------------

WIZARD_MINI = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared:
      profile: {name: "", lang: ""}
    Test:
      entry:
        prompt: "Nome?"
        parse:
          any: {set: "@GameMode.shared.profile.name", value: "{{input}}"}
        next: lang
      lang:
        prompt: "Lingua 1/2?"
        parse:
          "1": {set: "@GameMode.shared.profile.lang", value: "fr"}
          "2": {set: "@GameMode.shared.profile.lang", value: "en"}
          regex: "^(it|en)$"
          groups: [lingua]
          any: {set: "@GameMode.shared.profile.lang", value: "{{input}}"}
        actions:
          # sulla via regex il group lingua e' legato; sulle via map/any
          # e' non-legato -> set no-op ADR 008 (lang gia' scritto)
          - set: "@GameMode.shared.profile.lang"
            value: "{{lingua}}"
        guards:
          - condition: "{{ GameMode.shared.profile.lang != 'xx' }}"
            on_fail: "lingua vietata"
        next: done
      done:
        actions:
          - output: "Fatto {{GameMode.shared.profile.name}}"
        end: true
commands:
  /start: {action: [{goto_state: GameMode.Test.entry}]}
  /status: {action: [{output: "stato ok"}]}
"""


def _wiz(tmp_path) -> Interpreter:
    it = Interpreter(_mini(tmp_path, WIZARD_MINI))
    it.run_command("/start")
    return it


def test_run_input_any_e_avanza_con_prompt(tmp_path):
    it = _wiz(tmp_path)
    it.run_input("Grog")
    assert get_path(it.state, "game_mode.shared.profile.name") == "Grog"
    assert get_path(it.state, "runtime.current_state") == "GameMode.Test.lang"
    assert it.output_log[-1] == "Lingua 1/2?"


def test_run_input_map_esatta_vince_su_regex(tmp_path):
    it = _wiz(tmp_path)
    it.run_input("Grog")
    it.run_input("2")
    assert get_path(it.state, "game_mode.shared.profile.lang") == "en"


def test_run_input_regex_e_groups(tmp_path):
    it = _wiz(tmp_path)
    it.run_input("Grog")
    it.run_input("it")  # regex ^(it|en)$ -> groups[lingua], map non matcha
    assert get_path(it.state, "game_mode.shared.profile.lang") == "it"


def test_run_input_guard_fallito_rimane_sul_nodo(tmp_path):
    it = _wiz(tmp_path)
    it.run_input("Grog")
    it.run_input("xx")  # any lo scrive, guard lo rifiuta -> stay
    assert get_path(it.state, "runtime.current_state") == "GameMode.Test.lang"
    assert it.output_log[-1] == "lingua vietata"


def test_run_input_end_ripristina_idle(tmp_path):
    it = _wiz(tmp_path)
    it.run_input("Grog")
    it.run_input("2")
    assert get_path(it.state, "runtime.current_state") == "IDLE"
    assert it.output_log[-1] == "Fatto Grog"


def test_run_input_senza_wizard_evento(tmp_path):
    it = Interpreter(_mini(tmp_path, WIZARD_MINI))
    it.run_input("ciao")
    assert [e.get("input_fuori_wizard") for e in it.events] == ["ciao"]


def test_run_input_comando_vince_sul_nodo(tmp_path):
    it = _wiz(tmp_path)
    it.run_input("/status")
    assert it.output_log[-1] == "stato ok"
    # il wizard non ha consumato l'input: si resta sul nodo entry
    assert get_path(it.state, "runtime.current_state") == "GameMode.Test.entry"


def test_run_input_modulo_reale_play_game(tmp_path):
    # ADR 014 pin: /play_game poi "3" -> lang=it (map), prompt universo
    k = load_kernel(MODULES, only=("Taverna_NPC.txt",))
    it = Interpreter(k)
    it.run_command("/play_game")
    it.run_input("3")
    assert get_path(it.state, "game_mode.shared.profile.lang") == "it"
    assert get_path(it.state, "runtime.current_state") == (
        "GameMode.OnboardingTheme.universe"
    )
    assert any("Scegli universo" in o for o in it.output_log)


def test_wizard_tratti_random_non_resta_bloccato():
    # Bug authoring (backlog ES3-2): "(b) random" andava a next: traits,
    # guardato 'manual' -> wizard_guard_falso e wizard fermo su entry.
    k = load_kernel(MODULES, only=("Taverna_NPC.txt",))
    it = Interpreter(k)
    set_path(it.state, "game_mode.shared.profile.points_cap", 18)
    set_path(it.state, "runtime.current_state", "GameMode.BackgroundTraits.entry")
    it.run_input("b")
    assert get_path(it.state, "runtime.current_state") != (
        "GameMode.BackgroundTraits.entry"
    )


def test_param_opzionale_con_punto_interrogativo_si_lega(tmp_path):
    # Convenzione dei moduli (54 params in 27 comandi): "nome?" = opzionale.
    # Il chiamante passa "nome", senza il marcatore: deve legarsi.
    k = _mini(
        tmp_path,
        "commands:\n  /p:\n    params: ['x?']\n"
        "    action: [{set: out, value: '{{x}}'}]\n",
    )
    it = Interpreter(k)
    it.run_command("/p", x="grog")
    assert get_path(it.state, "out") == "grog"


def _call_names(node):
    if isinstance(node, dict):
        if isinstance(node.get("call"), str):
            yield node["call"]
        for v in node.values():
            yield from _call_names(v)
    elif isinstance(node, list):
        for v in node:
            yield from _call_names(v)


def test_ogni_call_dei_moduli_punta_a_un_helper_compilato():
    # Bug authoring: Taverna_NPC chiamava "GameMode.helpers.X" ma l'helper
    # si chiama "GameMode.X" -> noop "helper non compilato" (es. il sorteggio
    # dei tratti random non produceva mai RAND).
    # Area LLM di design (come i NO_OP motivati di ES3): renderla eseguibile
    # sarebbe competenza finta, quindi resta senza helper.
    lato_llm = {"Taverna_NPC.txt: extractor.run"}
    mancanti = []
    for path in sorted(MODULES.glob("*.txt")):
        k = load_kernel(MODULES, only=(path.name,))
        data = dict(k.modules).get(path.name) or {}
        for name in _call_names(data):
            voce = f"{path.name}: {name}"
            if name not in k.helpers and "{{" not in name and voce not in lato_llm:
                mancanti.append(voce)
    assert mancanti == []


def test_run_input_yes_no_lega_boolean(tmp_path):
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {portrait_done: false}
    T:
      p:
        prompt: "Ritratto?"
        parse:
          yes_no: {key: gen}
        actions:
          - if: "{{gen}}"
            then:
              - set: "@GameMode.shared.portrait_done"
                value: true
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.p}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("sì")
    assert get_path(it.state, "game_mode.shared.portrait_done") is True
    assert get_path(it.state, "runtime.current_state") == "IDLE"


def test_run_input_end_action_vince_su_next(tmp_path):
    # Codex P2 #559: un'action `- end: true` chiude il wizard; il next
    # del nodo NON riapre il flusso (pattern Chase.turn)
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      loop:
        prompt: "Turno"
        parse:
          any: {set: risposta, value: "{{input}}"}
        actions:
          - if: '{{ risposta == "fine" }}'
            then:
              - end: true
        next: loop
commands:
  /s: {action: [{goto_state: GameMode.T.loop}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("fine")
    assert get_path(it.state, "runtime.current_state") == "IDLE"
    it.run_input("ancora")  # fuori wizard: evento, nessun prompt turno
    assert [e.get("input_fuori_wizard") for e in it.events] == ["ancora"]


def test_run_input_action_only_avanza(tmp_path):
    # Codex P1 #559 giro 2: nodo senza prompt (solo actions+next) esegue
    # le actions all'arrivo e avanza subito — il flusso non si parchereggia
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      start:
        prompt: "Parti?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        next: setup
      setup:
        actions:
          - set: "@GameMode.shared.ready"
            value: true
        next: nome
      nome:
        prompt: "Come ti chiami?"
        parse:
          any: {set: nome, value: "{{input}}"}
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.start}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("vai")
    assert get_path(it.state, "game_mode.shared.ready") is True
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.nome"
    assert it.output_log[-1] == "Come ti chiami?"


def test_run_input_foreach_legge_params_parse(tmp_path):
    # Codex P2 #559 giro 2: any_list lega in params; foreach con nome nudo
    # risolve il binding del parse, non solo scratch/stato/kernel
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      items:
        prompt: "Cosa prendi?"
        parse:
          any_list: {as: items, sep: ","}
        actions:
          - foreach: items
            loop_as: it
            actions:
              - set: "@GameMode.shared.last"
                value: "{{it}}"
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.items}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("spada, scudo")
    assert get_path(it.state, "game_mode.shared.last") == "scudo"
    assert not [e for e in it.events if "foreach_non_risolto" in e]


def test_run_input_command_params_dichiarati_vincolati(tmp_path):
    # Codex P2 #559 giro 2 (end-to-end): i params dichiarati su `command:`
    # erano ignorati — il comando girava con i declared unbound
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      items:
        prompt: "Cosa prendi?"
        parse:
          any_list: {as: items, sep: ","}
        actions:
          - foreach: items
            loop_as: it
            actions:
              - command: /add_item
                params:
                  oggetto: "{{it | trim}}"
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.items}]}
  /add_item:
    params: [oggetto]
    action:
      - set: inventario
        value: "{{ (inventario or []) + [oggetto] }}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("spada, scudo")
    assert it.state.get("inventario") == ["spada", "scudo"]


def test_run_input_slash_command_con_argomenti(tmp_path):
    # Codex P2 #559 giro 3: durante il wizard, /comando arg=val instrada
    # l'input intero — gli argomenti non si scartano dopo il nome
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      p:
        prompt: "Fermo?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.p}]}
  /add_item:
    params: [oggetto]
    action:
      - set: inventario
        value: "{{ (inventario or []) + [oggetto] }}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("/add_item oggetto=spada")
    assert it.state.get("inventario") == ["spada"]
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.p"


def test_run_input_command_params_omessi_non_legano_none(tmp_path):
    # Codex P2 #559 giro 4: params action che referenziano un param del
    # chiamante omesso si omettono — il None reso aggirerebbe la protezione
    # unbound del comando nested (wipe silenzioso di existing)
    mini = """\
state_machine:
  states: [IDLE]
commands:
  /outer: {action: [{command: /inner, params: {value: "{{missing}}"}}]}
  /inner:
    params: [value]
    action:
      - set: existing
        value: "{{value}}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.state["existing"] = "salvato"
    it.run_command("/outer")
    assert it.state["existing"] == "salvato"
    assert any("param:value" in s for s in it._saltati) or [
        e for e in it.events if "update_parziale" in e
    ]


def test_run_input_parse_entry_guardata_non_consuma(tmp_path):
    # Codex P2 #559 giro 4: entry map esatta con when falsa non accettata —
    # il match continua e il catch-all any consuma l'input
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      p:
        prompt: "Scelta?"
        parse:
          segreta:
            when: "{{ false }}"
            set: "@GameMode.shared.hit"
            value: true
          any: {set: "@GameMode.shared.preso", value: "{{input}}"}
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.p}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("segreta")
    assert get_path(it.state, "game_mode.shared.hit") is None
    assert get_path(it.state, "game_mode.shared.preso") == "segreta"


def test_run_input_command_params_game_mode_alias_e_omesso(tmp_path):
    # Codex P2 #559 giro 5: '@GameMode.' normalizzato anche nell'analisi
    # dei ref — sennò il parse fallisce, espone zero refs e il None reso
    # aggira la protezione unbound del comando nested
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {suffix: ok}
commands:
  /outer: {action: [{command: /inner, params: {value: "{{ missing }}{{ @GameMode.shared.suffix }}"}}]}
  /inner:
    params: [value]
    action:
      - set: existing
        value: "{{value}}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.state["existing"] = "salvato"
    it.run_command("/outer")
    assert it.state["existing"] == "salvato"


def test_run_input_command_params_game_mode_alias_sano(tmp_path):
    # controllo: params SOLO @GameMode. (senza nomi omessi) NON si droppa
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {money_gp: 25}
commands:
  /outer: {action: [{command: /inner, params: {value: "{{ @GameMode.shared.money_gp }}"}}]}
  /inner:
    params: [value]
    action:
      - set: existing
        value: "{{value}}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/outer")
    assert it.state["existing"] == 25


def test_run_input_parse_entry_guardata_vera_esegue_sibling(tmp_path):
    # Codex P2 #559 giro 6: when vero tolto prima del dispatch — sennò
    # _dispatch invocherebbe _v_when e il sibling set saltava (ordine YAML)
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      p:
        prompt: "Scelta?"
        parse:
          accetta:
            when: "{{ true }}"
            set: "@GameMode.shared.accepted"
            value: true
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.p}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("accetta")
    assert get_path(it.state, "game_mode.shared.accepted") is True


def test_run_input_slash_utente_mai_renderizzato(tmp_path):
    # Codex P1 #559 giro 7: l'input slash utente NON passa da _rn —
    # Jinja non sandboxed non e' esposta all'input (RCE via template)
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      p:
        prompt: "Fermo?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.p}]}
  /segna:
    params: [val]
    action:
      - set: preso
        value: "{{val}}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input('/segna val="{{ 7 * 7 }}"')
    assert it.state.get("preso") == "{{ 7 * 7 }}"  # letterale, non 49
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.p"


def test_goto_su_action_only_esegue_e_avanza(tmp_path):
    # Codex P2 #559 giro 7: goto_state su nodo senza prompt (Chase.entry,
    # Gambling) — le actions girano all'arrivo e si avanza al nodo
    # interattivo, non si resta parcheggiati senza parser
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      entry:
        actions:
          - set: "@GameMode.shared.entrato"
            value: true
        next: turno
      turno:
        prompt: "Turno 1?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        end: true
commands:
  /chase_start: {action: [{goto_state: GameMode.T.entry}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/chase_start")
    assert get_path(it.state, "game_mode.shared.entrato") is True
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.turno"
    assert it.output_log[-1] == "Turno 1?"


def test_run_input_slash_quoting_malformato_evento_non_crash(tmp_path):
    # Codex P2 #559 giro 8: quoting malformato nell'input utente -> evento
    # diagnostico e si resta sul nodo, mai ValueError all'host
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      p:
        prompt: "Fermo?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.p}]}
  /segna:
    params: [val]
    action:
      - set: preso
        value: "{{val}}"
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input('/segna val="spada')  # quote non chiusa
    assert [e for e in it.events if "tokenizzazione_fallita" in e]
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.p"
    assert it.state.get("preso") is None


def test_run_input_next_valuta_guard_tema_genitore(tmp_path):
    # Codex P2 #559 giro 8: next che entra in un tema con when falso sul
    # TEMA (non sul nodo) -> wizard_guard_falso, nessuna esecuzione
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      start:
        prompt: "Vai?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        next: "@GameMode.K.entry"
    K:
      when: "{{ false }}"
      entry:
        actions:
          - set: "@GameMode.shared.fatto"
            value: true
        prompt: "Tema guardato?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        end: true
commands:
  /s: {action: [{goto_state: GameMode.T.start}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/s")
    it.run_input("vai")
    assert [e for e in it.events if "wizard_guard_falso" in e]
    assert get_path(it.state, "game_mode.shared.fatto") is None


def test_goto_action_only_rispetta_guard_tema(tmp_path):
    # Codex P2 #559 giro 9: goto_state su nodo action-only di un tema con
    # when falso — guard valutato PRIMA delle arrival actions
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    K:
      when: "{{ false }}"
      entry:
        actions:
          - set: "@GameMode.shared.fatto"
            value: true
        next: p
      p:
        prompt: "?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        end: true
commands:
  /go: {action: [{goto_state: GameMode.K.entry}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/go")
    assert [e for e in it.events if "wizard_guard_falso" in e]
    assert get_path(it.state, "game_mode.shared.fatto") is None


def test_goto_self_action_only_bounded(tmp_path):
    # Codex P2 #559 giro 9: self-goto su nodo action-only — depth cresce,
    # evento diagnostico, mai RecursionError
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    T:
      loop:
        actions:
          - set: "@GameMode.shared.n"
            value: "{{ (game_mode.shared.n or 0) + 1 }}"
          - goto_state: GameMode.T.loop
commands:
  /go: {action: [{goto_state: GameMode.T.loop}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/go")
    assert [e for e in it.events if "avanzamento_profondita_max" in e]


def test_goto_interattivo_rispetta_guard_tema(tmp_path):
    # Codex P2 #559 giro 10: goto su nodo CON prompt sotto tema guardato —
    # guard valutato prima di atterrare, nessuna action del nodo
    mini = """\
state_machine:
  states: [IDLE]
  GameMode:
    shared: {}
    K:
      when: "{{ false }}"
      p:
        prompt: "Tema guardato?"
        parse:
          any: {set: "@GameMode.shared.accepted", value: true}
        end: true
commands:
  /go: {action: [{goto_state: GameMode.K.p}]}
"""
    it = Interpreter(_mini(tmp_path, mini))
    it.run_command("/go")
    assert [e for e in it.events if "wizard_guard_falso" in e]
    assert get_path(it.state, "game_mode.shared.accepted") is None
    assert (
        get_path(it.state, "runtime.current_state") != "GameMode.K.p"
    )  # mai atterrato


# ---- Router input libero (ADR 015, ES4) --------------------------------

# raw string: i pattern regex con \b restano letterali fino a re
_ROUTER_MINI = r"""
router:
  intent_detection:
    normalize: {lowercase: true, strip_punct: true, fold_accents: true, regex_flags: "i"}
    segmenter:
      enabled: true
      split_regex: '(?:,?\s*(?:e poi|poi|quindi|;)\s+)'
      per_segment_routing: true
      merge_same_module: true
  rules:
    - match: ['^/help\b']
      route_to: "Documentazione"
      short_circuit: true
    - match_any:
        - '\b(talento|feat|regola)\b'
        - '\btwo[- ]weapon fighting\b'
      not_match: ['\b(storia)\b']
      route_to: "Ruling Expert"
    - match_any:
        - '\b(storia|golarion)\b'
      route_to: "Archivist"
    - match_any:
        - '\b(npc|quiz)\b'
      embedding: true
      rerank: true
      route_to: "Taverna NPC"
    - condition: "runtime.intent_candidates && runtime.intent_candidates.length > 1"
      after_segments: true
      reply: "Quale modulo?"
      stop: true
    - fallback: "Ruling Expert"
  fallback_policy:
    multi_match: "ask_clarification"
    no_match: "Ruling Expert"
    clarification_prompt: "Dimmi il tuo intento."
  decorators:
    pre_routing:
      - if: "!runtime.preload_done"
        then:
          - invoke: "orchestration.pipeline.Preload_Warmup"
          - set: [runtime.preload_done: true]
    post_routing:
      - if: "route_to"
        then:
          - set: [runtime.mode_attivo: "{{ route_to }}"]
"""


def test_route_input_match_regex(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    rt = it.route_input("cosa fa il talento Pounce?")
    assert rt == "Ruling Expert"
    assert get_path(it.state, "runtime.route_to") == "Ruling Expert"
    assert get_path(it.state, "runtime.mode_attivo") == "Ruling Expert"


def test_route_input_short_circuit_primo_vince(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("/help qualcosa") == "Documentazione"


def test_route_input_not_match_esclude(tmp_path):
    # 'storia' matcha Archivist; la regola Ruling ha not_match su 'storia'
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("parlami della storia di Golarion") == "Archivist"


def test_route_input_normalize_accenti_e_maiuscole(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("TALENTO Àèì") == "Ruling Expert"


def test_route_input_multi_match_chiede_chiarimento(tmp_path):
    # 'talento' + 'npc': due moduli diversi -> clarification, niente route
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("talento npc") is None
    assert "Quale modulo?" in it.output_log
    assert "Dimmi il tuo intento." not in it.output_log  # una sola reply (g4)
    cands = get_path(it.state, "runtime.intent_candidates")
    assert set(cands) == {"Ruling Expert", "Taverna NPC"}


def test_route_input_fallback_no_match(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("xyzzy pinco pallino") == "Ruling Expert"


def test_route_input_embedding_rerank_noop_log(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("genera npc") == "Taverna NPC"
    assert any(
        n.get("reason") == "pipeline_non_implementata"
        for n in it.noop_log
        if n.get("verb") in ("embedding", "rerank")
    )


def test_route_input_invoke_noop_pipeline(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    it.route_input("cosa fa il talento Pounce?")
    assert any(
        n.get("verb") == "invoke" and n.get("reason") == "pipeline_non_implementata"
        for n in it.noop_log
    )
    # i set dei decorators invece si applicano
    assert get_path(it.state, "runtime.preload_done") is True


def test_route_input_segmenter_merge_stesso_modulo(tmp_path):
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    rt = it.route_input("spiegami il talento Pounce; poi una regola")
    assert rt == "Ruling Expert"
    cands = get_path(it.state, "runtime.intent_candidates")
    assert cands == ["Ruling Expert"]


def test_route_input_condition_sintassi_authored(tmp_path):
    # '!' tradotto: la condition authored non e' falsa per sintassi — la
    # rule non matcha il regex ma non deve neanche dichiarare l'evento
    mini = _ROUTER_MINI.replace(
        '- condition: "runtime.intent_candidates && runtime.intent_candidates.length > 1"',
        '- condition: "!runtime.preload_done"\n'
        "      match: ['^__mai__']\n"
        "      continue: true",
    )
    it = Interpreter(_mini(tmp_path, mini))
    it.route_input("talento")
    assert not [e for e in it.events if "condizione" in str(e)]


def test_route_input_condition_falsa_valutata(tmp_path):
    # Codex P1 #560: condition bare valutata come ESPRESSIONE ({{ }}), non
    # truthy di una stringa non vuota — decorator condizionale non scatta
    mini = _ROUTER_MINI.replace(
        """    post_routing:
      - if: "route_to"
        then:
          - set: [runtime.mode_attivo: "{{ route_to }}"]""",
        """    post_routing:
      - if: "route_to"
        then:
          - set: [runtime.mode_attivo: "{{ route_to }}"]
      - if: "route_to == 'Archivist'"
        then:
          - set: [runtime.solo_archivist: true]""",
    )
    it = Interpreter(_mini(tmp_path, mini))
    assert it.route_input("talento Pounce") == "Ruling Expert"
    assert get_path(it.state, "runtime.mode_attivo") == "Ruling Expert"
    assert get_path(it.state, "runtime.solo_archivist") is None
    it.route_input("storia di Absalom")
    assert get_path(it.state, "runtime.solo_archivist") is True


def test_route_input_fallback_solo_a_candidato_zero(tmp_path):
    # Codex P2 #560: un match unico NON diventa multi-match col fallback
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("genera npc") == "Taverna NPC"
    assert get_path(it.state, "runtime.intent_candidates") == ["Taverna NPC"]
    assert "Dimmi il tuo intento." not in it.output_log


def test_route_input_disambiguazione_vede_candidati_correnti(tmp_path):
    # Codex P2 #560: la rule disambiguazione legge i candidati del turno
    # corrente (non quelli precedenti) nel reply
    mini = _ROUTER_MINI.replace(
        'reply: "Quale modulo?"',
        "reply: \"Candidati: {{ runtime.intent_candidates | join(', ') }}\"",
    )
    it = Interpreter(_mini(tmp_path, mini))
    assert it.route_input("talento npc") is None
    assert "Candidati: Ruling Expert, Taverna NPC" in it.output_log
    it.output_log.clear()
    assert it.route_input("storia") == "Archivist"
    assert not [o for o in it.output_log if o.startswith("Candidati:")]


def test_route_input_fallback_indipendente_da_ordine_segmenti(tmp_path):
    # Codex P2 #560 g2: il fallback e' default dell'input intero — un
    # segmento non riconosciuto accanto a uno riconosciuto non lo attiva
    # in nessun ordine
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("xyzzy; poi storia di golarion") == "Archivist"
    it2 = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it2.route_input("storia di golarion; poi xyzzy") == "Archivist"


def test_route_input_clarification_resetta_route_to(tmp_path):
    # Codex P2 #560 g2: turno non risolto (clarification) -> route_to
    # azzerato, non resta quello del turno precedente
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("talento Pounce") == "Ruling Expert"
    assert get_path(it.state, "runtime.route_to") == "Ruling Expert"
    assert it.route_input("talento npc") is None
    assert get_path(it.state, "runtime.route_to") is None


def test_route_input_segmenter_rispetta_regex_flags(tmp_path):
    # Codex P2 #560 g3: "POI" maiuscolo deve splittare come "poi" —
    # sennò "/help" short-circuit consuma anche il segmento successivo
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("/HELP POI TALENTO") is None
    assert len(get_path(it.state, "runtime.intent_candidates")) == 2


def test_route_input_strip_punct_pattern_classe_carattere(tmp_path):
    # Codex P2 #560 g3: strip_punct trasforma "two-weapon" in "two weapon" —
    # nei pattern la punteggiatura va data come classe ([- ]), come gia'
    # faceva flat[- ]footed in base_profile.txt
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("spiega il TWO-WEAPON FIGHTING") == "Ruling Expert"


def test_route_input_disambiguazione_dopo_tutti_i_segmenti(tmp_path):
    # Codex P2 #560 g4: la reply disambiguazione va emessa UNA volta sui
    # candidati finali — non una parziale per ogni segmento (input
    # multi-segmento emetteva prompt ripetuti e crescenti)
    it = Interpreter(_mini(tmp_path, _ROUTER_MINI))
    assert it.route_input("storia; poi talento; poi npc") is None
    assert [o for o in it.output_log if o == "Quale modulo?"].count(
        "Quale modulo?"
    ) == 1
    assert len(get_path(it.state, "runtime.intent_candidates")) == 3


# ---- Contratto esito save, fetta 1: fail-stop su save_session ----

SAVE_FAILSTOP = """
commands:
  /s:
    params: [nome]
    action:
      - save_session:
          key: 'build_{{ nome }}'
          value: '{{ build_state }}'
      - output: salvato
  /esterno:
    params: [nome]
    action:
      - command: '/s nome="{{ nome }}"'
      - output: esterno_ok
"""


def _fallite(it):
    return [e["scrittura_fallita"] for e in it.events if "scrittura_fallita" in e]


def test_save_chiave_rifiutata_ferma_il_comando(tmp_path):
    port = FakePort()
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=port)
    it.run_command("/s", nome="../x")
    assert "salvato" not in it.output_log
    assert it.output_log == ["Salvataggio non riuscito (chiave_non_valida)."]
    assert any("chiave_sessione_non_valida" in e for e in it.events)
    assert _fallite(it) == [
        {"verbo": "save_session", "motivo": "chiave_non_valida", "comando": "/s"}
    ]
    assert not port.data


def test_save_param_omesso_ferma_il_comando(tmp_path):
    port = FakePort()
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=port)
    it.run_command("/s")  # nome omesso
    assert "salvato" not in it.output_log
    assert it.output_log == ["Salvataggio non riuscito (parametro_non_legato)."]
    # regola 7: update_parziale emesso anche sul ramo d'eccezione
    parziali = [e["update_parziale"] for e in it.events if "update_parziale" in e]
    assert [p["comando"] for p in parziali] == ["/s"]
    assert parziali[0]["saltati"] == ["save_session:key"]
    assert _fallite(it) == [
        {"verbo": "save_session", "motivo": "parametro_non_legato", "comando": "/s"}
    ]
    assert not port.data


def test_save_valore_non_serializzabile_ferma_il_comando(tmp_path):
    from src.dsl.store import JsonFilePort

    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - call: bad\n        return_as: raw\n"
        "      - save_session:\n          key: build_x\n"
        "          value: '{{ raw }}'\n"
        "      - output: salvato\n",
    )
    k.helpers["bad"] = {"params": [], "logic": "return object()", "origin": "t"}
    it = Interpreter(k, port=JsonFilePort(tmp_path / "store.json"))
    it.run_command("/go")
    assert "salvato" not in it.output_log
    assert any("valore_non_serializzabile" in e for e in it.events)
    assert [f["motivo"] for f in _fallite(it)] == ["valore_non_serializzabile"]


def test_save_ok_stampa_successo_senza_scrittura_fallita(tmp_path):
    port = FakePort()
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=port)
    it.run_command("/s", nome="Grog")
    assert it.output_log == ["salvato"]
    assert _fallite(it) == []
    assert "build_Grog" in port.data


def test_save_fallito_annidato_ferma_anche_il_chiamante(tmp_path):
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=FakePort())
    it.run_command("/esterno", nome="../x")
    assert "salvato" not in it.output_log
    assert "esterno_ok" not in it.output_log
    assert it.output_log == ["Salvataggio non riuscito (chiave_non_valida)."]
    assert [f["comando"] for f in _fallite(it)] == ["/esterno"]  # una sola cattura


def test_save_contatore_annidamento_si_azzera_dopo_fermo(tmp_path):
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=FakePort())
    it.run_command("/esterno", nome="../x")
    it.run_command("/s", nome="Grog")  # nuovo comando = di nuovo il piu' esterno
    it.run_command("/s", nome="../y")
    assert [f["comando"] for f in _fallite(it)] == ["/esterno", "/s"]
    assert it.output_log[-1] == "Salvataggio non riuscito (chiave_non_valida)."


def _reale(nome_file, comando, **params):
    k = load_kernel(MODULES, only=(nome_file,))
    port = FakePort()
    it = Interpreter(k, port=port)
    it.run_command(comando, **params)
    return it, port


@pytest.mark.parametrize(
    "modulo,comando,params,successo",
    [
        (
            "minmax_builder.txt",
            "/save_build",
            {"nome_build": "../x"},
            "salvata con successo",
        ),
        ("adventurer_ledger.txt", "/save_loot", {"nome": "../x"}, "salvato"),
        ("narrative_flow.txt", "/save_story", {"titolo": "../x"}, "salvata"),
    ],
)
def test_moduli_reali_save_con_chiave_rifiutata_non_mentono(
    modulo, comando, params, successo
):
    it, port = _reale(modulo, comando, **params)
    assert not any(successo in riga for riga in it.output_log)
    assert it.output_log == ["Salvataggio non riuscito (chiave_non_valida)."]
    assert not port.data


def test_save_fallito_dopo_dslabort_stessa_istanza(tmp_path):
    # il contatore di annidamento non resta sporco dopo un DslAbort
    k = _mini(
        tmp_path,
        SAVE_FAILSTOP + "  /rotto:\n    action:\n      - error: boom\n",
    )
    it = Interpreter(k, port=FakePort())
    with pytest.raises(DslAbort):
        it.run_command("/rotto")
    it.run_command("/s", nome="../x")  # nessuna eccezione verso l'host
    assert it.output_log == ["Salvataggio non riuscito (chiave_non_valida)."]
    assert [f["comando"] for f in _fallite(it)] == ["/s"]


SAVE_WIZARD = """state_machine:
  states: [IDLE]
  GameMode:
    W:
      ask:
        prompt: "nome?"
        parse:
          any: {set: risposta, value: "{{input}}"}
        next: salva
      salva:
        actions:
          - save_session:
              key: 'build_{{ input }}'
              value: '{{ build_state }}'
          - output: salvato
commands:
  /go: {action: [{goto_state: GameMode.W.ask}]}
"""


def test_run_input_nodo_action_only_save_fallito_non_solleva(tmp_path):
    # fetta 3: run_input e' punto d'ingresso, nessuna eccezione verso l'host
    it = Interpreter(_mini(tmp_path, SAVE_WIZARD), port=FakePort())
    it.run_command("/go")
    it.run_input("../x")
    assert any("chiave_sessione_non_valida" in e for e in it.events)
    assert [f["comando"] for f in _fallite(it)] == ["GameMode.W.ask"]
    assert "salvato" not in it.output_log
    assert get_path(it.state, "runtime.current_state") == "GameMode.W.ask"


SAVE_NIDO_PARZIALE = """
commands:
  /inner:
    params: [a, nome]
    action:
      - set: build_state.x
        value: '{{ a }}'
      - save_session:
          key: 'build_{{ nome }}'
          value: '{{ build_state }}'
      - output: salvato
  /outer:
    params: [nome]
    action:
      - command: '/inner nome="{{ nome }}"'
      - output: esterno_ok
"""


def test_save_annidato_ogni_frame_emette_update_parziale(tmp_path):
    it = Interpreter(_mini(tmp_path, SAVE_NIDO_PARZIALE), port=FakePort())
    it.run_command("/outer", nome="../x")
    parziali = [e["update_parziale"] for e in it.events if "update_parziale" in e]
    assert [p["comando"] for p in parziali] == ["/inner"]
    assert parziali[0]["saltati"]
    # inner prima della scrittura_fallita, che e' la cattura dell'esterno
    nomi = [next(iter(e)) for e in it.events]
    assert nomi.index("update_parziale") < nomi.index("scrittura_fallita")
    assert [f["comando"] for f in _fallite(it)] == ["/outer"]
    assert it.output_log == ["Salvataggio non riuscito (chiave_non_valida)."]


def test_save_chiave_valida_valore_non_legato(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    params: [dati]\n    action:\n"
        "      - save_session:\n          key: build_x\n"
        "          value: '{{ dati }}'\n"
        "      - output: salvato\n",
    )
    port = FakePort()
    it = Interpreter(k, port=port)
    it.run_command("/go")
    assert it.output_log == ["Salvataggio non riuscito (parametro_non_legato)."]
    assert [f["motivo"] for f in _fallite(it)] == ["parametro_non_legato"]
    assert not port.data


# ---- Contratto esito save, fetta 2: fail-stop su export ----

EXPORT_FAILSTOP = """
commands:
  /e:
    params: [format]
    action:
      - output: doc
      - export: '{{ format }}'
      - output: completato
  /vuoto:
    action:
      - export: json
      - output: completato
  /esterno:
    params: [format]
    action:
      - command: '/e format="{{ format }}"'
      - output: esterno_ok
"""


def test_export_formato_non_valido_ferma_il_comando(tmp_path):
    port = FakeExportPort()
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=port)
    it.run_command("/e", format="exe")
    assert "completato" not in it.output_log
    assert it.output_log == ["doc", "Export non riuscito (formato_non_valido)."]
    assert any("formato_export_non_valido" in e for e in it.events)  # regola 4
    assert _fallite(it) == [
        {"verbo": "export", "motivo": "formato_non_valido", "comando": "/e"}
    ]
    assert not port.files


def test_export_senza_output_ferma_il_comando(tmp_path):
    port = FakeExportPort()
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=port)
    it.run_command("/vuoto")
    assert it.output_log == ["Export non riuscito (nessun_output)."]
    assert any("export_senza_output" in e for e in it.events)
    assert [f["motivo"] for f in _fallite(it)] == ["nessun_output"]
    assert not port.files


def test_export_formato_non_legato_ferma_il_comando(tmp_path):
    port = FakeExportPort()
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=port)
    it.run_command("/e")  # format omesso
    assert it.output_log == ["doc", "Export non riuscito (parametro_non_legato)."]
    assert any("update_parziale" in e for e in it.events)  # regola 4
    assert [f["motivo"] for f in _fallite(it)] == ["parametro_non_legato"]
    assert not port.files


def test_export_ok_stampa_successo_senza_scrittura_fallita(tmp_path):
    port = FakeExportPort()
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=port)
    it.run_command("/e", format="json")
    assert it.output_log == ["doc", "completato"]
    assert _fallite(it) == []
    assert port.files == {"export_1.json": "doc"}


def test_export_fallito_annidato_ferma_anche_il_chiamante(tmp_path):
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=FakeExportPort())
    it.run_command("/esterno", format="exe")
    assert "esterno_ok" not in it.output_log
    assert it.output_log == ["doc", "Export non riuscito (formato_non_valido)."]
    assert [f["comando"] for f in _fallite(it)] == ["/esterno"]


def test_modulo_reale_export_build_formato_non_valido_non_mente(kernel: Kernel):
    # gate sui moduli reali (fetta 2): export fallito su minmax_builder, nessuna
    # eccezione verso l'host, copertura e G3 invariati dopo l'esecuzione
    prima = (Interpreter(kernel).coverage_report(), kernel.static_check())
    port = FakeExportPort()
    it = Interpreter(kernel, port=FakePort(), export_port=port)
    it.run_command("/export_build", format="exe")
    assert not any("pronto" in str(riga) for riga in it.output_log)
    assert it.output_log[-1] == "Export non riuscito (formato_non_valido)."
    assert [f["motivo"] for f in _fallite(it)] == ["formato_non_valido"]
    assert not port.files
    assert (Interpreter(kernel).coverage_report(), kernel.static_check()) == prima


EXPORT_WIZARD = SAVE_WIZARD.replace(
    """          - save_session:
              key: 'build_{{ input }}'
              value: '{{ build_state }}'
          - output: salvato
""",
    """          - output: doc
          - export: '{{ input }}'
""",
)


def test_run_input_nodo_action_only_export_fallito_non_solleva(tmp_path):
    # fetta 3: run_input e' punto d'ingresso, nessuna eccezione verso l'host
    port = FakeExportPort()
    it = Interpreter(_mini(tmp_path, EXPORT_WIZARD), export_port=port)
    it.run_command("/go")
    it.run_input("exe")
    assert any("formato_export_non_valido" in e for e in it.events)
    assert [f["motivo"] for f in _fallite(it)] == ["formato_non_valido"]
    assert it.output_log[-1] == "Export non riuscito (formato_non_valido)."
    assert not port.files


# ---- Contratto esito save, fetta 3: wizard e annidamento ----

WIZ_FAILSTOP = """state_machine:
  states: [IDLE]
  GameMode:
    T:
      a:
        prompt: "prompt_a"
        parse:
          any: {set: risposta, value: "{{input}}"}
        next: b
      b:
        actions:
          - save_session:
              key: 'build_../x'
              value: '{{ build_state }}'
        next: c
      c:
        prompt: "prompt_c"
      a2:
        prompt: "prompt_a2"
        parse:
          any: {set: risposta, value: "{{input}}"}
        next: fine
      fine:
        end: true
        actions:
          - save_session:
              key: 'build_../x'
              value: '{{ build_state }}'
      a3:
        prompt: "prompt_a3"
        parse:
          any: {set: risposta, value: "{{input}}"}
        next: chiama
      chiama:
        actions:
          - command: '/interno'
          - output: dopo
        next: c
commands:
  /interno:
    action:
      - save_session:
          key: 'build_../x'
          value: '{{ build_state }}'
      - output: interno_ok
  /vai:
    action:
      - goto_state: GameMode.T.b
      - output: vai_ok
"""

RIGA_SAVE_KO = "Salvataggio non riuscito (chiave_non_valida)."


def _wiz_ko(tmp_path, stato):
    it = Interpreter(_mini(tmp_path, WIZ_FAILSTOP), port=FakePort())
    set_path(it.state, "runtime.current_state", stato)
    return it


def test_wizard_nodo_action_only_save_fallito_resta_sul_nodo(tmp_path):
    # b1: il wizard resta dove l'utente lo aveva trovato
    it = _wiz_ko(tmp_path, "GameMode.T.a")
    it.run_input("x")
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.a"
    assert "prompt_c" not in it.output_log
    assert it.output_log == [RIGA_SAVE_KO]
    assert _fallite(it) == [
        {
            "verbo": "save_session",
            "motivo": "chiave_non_valida",
            "comando": "GameMode.T.a",
        }
    ]


def test_wizard_nodo_end_save_fallito_non_chiude(tmp_path):
    # b2: niente ritorno a IDLE su un salvataggio finale fallito
    it = _wiz_ko(tmp_path, "GameMode.T.a2")
    it.run_input("x")
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.a2"
    assert it.output_log == [RIGA_SAVE_KO]


def test_goto_state_da_comando_save_fallito_ripristina_stato(tmp_path):
    # b3: stato iniziale IDLE -> torna IDLE
    it = _wiz_ko(tmp_path, "IDLE")
    it.run_command("/vai")
    assert get_path(it.state, "runtime.current_state") == "IDLE"
    assert "vai_ok" not in it.output_log
    assert it.output_log == [RIGA_SAVE_KO]


def test_goto_state_da_comando_save_fallito_stato_assente_resta_assente(tmp_path):
    # b3: stato iniziale assente -> la chiave resta assente (non None)
    it = Interpreter(_mini(tmp_path, WIZ_FAILSTOP), port=FakePort())
    (it.state.get("runtime") or {}).pop("current_state", None)
    it.run_command("/vai")
    assert "current_state" not in (it.state.get("runtime") or {})
    assert it.output_log == [RIGA_SAVE_KO]


def test_wizard_command_annidato_fallito_ferma_il_nodo(tmp_path):
    # b4: run_input conta nel contatore, il comando annidato non e' il piu' esterno
    it = _wiz_ko(tmp_path, "GameMode.T.a3")
    it.run_input("x")
    assert "dopo" not in it.output_log
    assert "interno_ok" not in it.output_log
    assert it.output_log == [RIGA_SAVE_KO]
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.a3"
    assert len(_fallite(it)) == 1


def test_run_input_comando_fallito_riga_senza_eccezione(tmp_path):
    # c: /comando digitato dentro il wizard
    it = _wiz_ko(tmp_path, "GameMode.T.a")
    it.run_input("/interno")
    assert it.output_log == [RIGA_SAVE_KO]
    # il comando digitato, non il nodo (review #581 P2)
    assert [(f["verbo"], f["comando"]) for f in _fallite(it)] == [
        ("save_session", "/interno")
    ]
    assert get_path(it.state, "runtime.current_state") == "GameMode.T.a"


def test_run_input_contatore_pulito_dopo_fermo(tmp_path):
    # dopo un fermo in run_input, un comando sulla stessa istanza e' di nuovo
    # il piu' esterno
    it = _wiz_ko(tmp_path, "GameMode.T.a")
    it.run_input("x")
    it.run_command("/interno")
    assert len(_fallite(it)) == 2
    assert it.output_log == [RIGA_SAVE_KO, RIGA_SAVE_KO]


def test_run_input_dslabort_azzera_contatore(tmp_path):
    # regola 6: un DslAbort dentro run_input non lascia sporco il contatore
    k = _mini(
        tmp_path,
        WIZ_FAILSTOP.replace(
            "commands:\n",
            "      rotto:\n        prompt: p\n        parse:\n"
            "          any: {error: boom}\n"
            "commands:\n",
        ),
    )
    it = Interpreter(k, port=FakePort())
    set_path(it.state, "runtime.current_state", "GameMode.T.rotto")
    with pytest.raises(DslAbort):
        it.run_input("x")
    it.run_command("/interno")
    assert it.output_log == [RIGA_SAVE_KO]
    assert [f["comando"] for f in _fallite(it)] == ["/interno"]


# ---- Contratto esito save, fetta 4: errori di I/O della porta ----


class _PortaRotta(FakePort):
    def save(self, key, value):
        raise PermissionError("disco in sola lettura")


class _ExportRotto(FakeExportPort):
    def write(self, ext, content):
        raise OSError("disco pieno")


def test_save_oserror_della_porta_diventa_errore_io(tmp_path):
    # comportamento RIMOSSO verso l'host: prima l'OSError usciva grezzo da
    # run_command anche per un comando non annidato
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=_PortaRotta())
    it.run_command("/s", nome="Grog")  # non solleva
    assert it.output_log == ["Salvataggio non riuscito (errore_io)."]
    assert any(e.get("errore_io") == "build_Grog" for e in it.events)
    assert _fallite(it) == [
        {"verbo": "save_session", "motivo": "errore_io", "comando": "/s"}
    ]


def test_save_store_corrotto_e_errore_io_non_valore(tmp_path):
    # JSONDecodeError e' sottoclasse di ValueError: senza ramo dedicato
    # finiva in valore_non_serializzabile, che accusa il valore e non il file
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    port = JsonFilePort(path)
    path.write_text("{non json", encoding="utf-8")
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=port)
    it.run_command("/s", nome="Grog")
    assert [f["motivo"] for f in _fallite(it)] == ["errore_io"]
    assert not any("valore_non_serializzabile" in e for e in it.events)
    assert path.read_text(encoding="utf-8") == "{non json"  # nessuna scrittura


def test_save_store_non_utf8_e_errore_io(tmp_path):
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    port = JsonFilePort(path)
    path.write_bytes(b"\xff\xfe{}")
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=port)
    it.run_command("/s", nome="Grog")
    assert [f["motivo"] for f in _fallite(it)] == ["errore_io"]


def test_save_oserror_annidato_ferma_anche_il_chiamante(tmp_path):
    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=_PortaRotta())
    it.run_command("/esterno", nome="Grog")
    assert it.output_log == ["Salvataggio non riuscito (errore_io)."]
    assert _fallite(it) == [
        {"verbo": "save_session", "motivo": "errore_io", "comando": "/esterno"}
    ]


def test_export_oserror_della_porta_diventa_errore_io(tmp_path):
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=_ExportRotto())
    it.run_command("/e", format="json")  # non solleva
    assert it.output_log == ["doc", "Export non riuscito (errore_io)."]
    assert any(e.get("errore_io") == "json" for e in it.events)
    assert _fallite(it) == [{"verbo": "export", "motivo": "errore_io", "comando": "/e"}]
    assert "exported_path" not in it.scratch


def test_export_porta_reale_su_path_file_e_errore_io(tmp_path):
    # porta vera: la directory export e' un file -> mkdir solleva OSError
    from src.dsl.store import ExportDirPort

    bloccata = tmp_path / "exports"
    bloccata.write_text("non una directory", encoding="utf-8")
    it = Interpreter(
        _mini(tmp_path, EXPORT_FAILSTOP), export_port=ExportDirPort(bloccata)
    )
    it.run_command("/e", format="json")
    assert [f["motivo"] for f in _fallite(it)] == ["errore_io"]
    assert "completato" not in it.output_log


def test_export_oserror_fuori_da_un_comando_non_scrive_exported_path(tmp_path):
    # fuori da run_command/run_input _fermo non solleva: il ramo deve
    # comunque uscire senza fabbricare exported_path
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=_ExportRotto())
    it.output_log.append("doc")
    it._v_export({"export": "json"}, {}, 0)
    assert "exported_path" not in it.scratch
    assert any(e.get("errore_io") == "json" for e in it.events)


def test_export_output_non_codificabile_e_errore_io(tmp_path):
    # review #582 P2: un surrogato isolato nell'output fa fallire la codifica
    # UTF-8 nella porta vera (UnicodeEncodeError, sottoclasse di ValueError):
    # non deve uscire grezzo verso l'host ne' lasciare file .tmp
    from src.dsl.store import ExportDirPort

    d = tmp_path / "exports"
    it = Interpreter(_mini(tmp_path, EXPORT_FAILSTOP), export_port=ExportDirPort(d))
    it.output_log.append("x\udcff")
    it._nest = 1  # dentro un comando: il fermo solleva
    from src.dsl.interpreter import _ScritturaFallita

    with pytest.raises(_ScritturaFallita) as exc:
        it._v_export({"export": "json"}, {}, 0)
    assert exc.value.motivo == "errore_io"
    assert list(d.glob("*")) == []


def test_save_valore_non_codificabile_non_lascia_tmp(tmp_path):
    # review #582 P2: la codifica fallisce dopo l'apertura del .tmp
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    with pytest.raises(UnicodeEncodeError):
        JsonFilePort(path).save("k", "x\udcff")
    assert list(tmp_path.glob("*")) == []


def test_save_errore_non_io_della_porta_non_viene_inghiottito(tmp_path):
    # il ramo errore_io non deve mascherare bug di programmazione
    class _PortaBuggata(FakePort):
        def save(self, key, value):
            raise AttributeError("bug")

    it = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=_PortaBuggata())
    with pytest.raises(AttributeError):
        it.run_command("/s", nome="Grog")


# ---- Contratto esito save, fetta 6: gate sulle action dopo una scrittura ----
# ADR 016, regola di authoring: dopo un verbo che scrive, solo output /
# output_template (il resto non girerebbe se il verbo fallisce).


def test_gate_action_dopo_save_segnalata(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - save_session: {key: k, value: v}\n"
        "      - set: build_state.x\n        value: 1\n"
        "      - output: ok\n",
    )
    assert k.static_check()["dopo_scrittura"] == ["/go: save_session seguito da set"]


def test_gate_solo_output_dopo_scrittura_nessun_referto(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /s:\n    action:\n"
        "      - save_session: {key: k, value: v}\n"
        "      - output: salvato\n"
        "  /e:\n    action:\n"
        "      - output: doc\n"
        "      - export: json\n"
        "      - output_template: fatto\n",
    )
    assert k.static_check()["dopo_scrittura"] == []


def test_gate_action_dopo_export_annidato_in_then(tmp_path):
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - if: '{{ true }}'\n        then:\n"
        "          - export: json\n"
        "          - command: /altro\n",
    )
    assert k.static_check()["dopo_scrittura"] == ["/go: export seguito da command"]


def test_gate_dopo_scrittura_moduli_reali_puliti(kernel: Kernel):
    # atteso dal censimento della proposta (sezioni 2.1 e 2.3)
    assert kernel.static_check()["dopo_scrittura"] == []


def test_gate_action_dopo_output_che_segue_la_scrittura(tmp_path):
    # l'output intermedio non "chiude" la scrittura: il set non girerebbe
    k = _mini(
        tmp_path,
        "commands:\n  /go:\n    action:\n"
        "      - save_session: {key: k, value: v}\n"
        "      - output: ok\n"
        "      - set: build_state.x\n        value: 1\n",
    )
    assert k.static_check()["dopo_scrittura"] == ["/go: save_session seguito da set"]


def _dopo(tmp_path, azioni_yaml):
    k = _mini(tmp_path, "commands:\n  /go:\n    action:\n" + azioni_yaml)
    return k.static_check()["dopo_scrittura"]


def test_gate_scrittura_annidata_ferma_anche_la_lista_esterna(tmp_path):
    # review #584 P2: il fermo risale, il set esterno non girerebbe
    assert _dopo(
        tmp_path,
        "      - if: '{{ true }}'\n        then:\n          - export: json\n"
        "      - set: build_state.x\n        value: 1\n",
    ) == ["/go: export seguito da set"]


def test_gate_esito_condizionale_dopo_scrittura_ammesso(tmp_path):
    # review #584 P2: un if che contiene solo output e' un esito, non un
    # referto; un if che contiene un set e' un referto sul set
    assert (
        _dopo(
            tmp_path,
            "      - save_session: {key: k, value: v}\n"
            "      - if: '{{ true }}'\n        then:\n          - output: ok\n"
            "        else: {output: altro}\n",
        )
        == []
    )
    assert _dopo(
        tmp_path,
        "      - save_session: {key: k, value: v}\n"
        "      - if: '{{ true }}'\n        then: {set: build_state.x, value: 1}\n",
    ) == ["/go: save_session seguito da set"]


def test_gate_rami_esclusivi_non_si_contaminano(tmp_path):
    # una scrittura nel then non rende "dopo scrittura" l'else
    assert (
        _dopo(
            tmp_path,
            "      - if: '{{ true }}'\n        then: [{export: json}]\n"
            "        else: [{set: build_state.x, value: 1}]\n",
        )
        == []
    )


def test_gate_verbo_risolto_come_il_runtime(tmp_path):
    # review #584 P2: {when, export} esegue solo when (export morto): non e'
    # una scrittura; il nome nel referto e' il verbo eseguito
    assert (
        _dopo(
            tmp_path,
            "      - when: '{{ true }}'\n        export: json\n"
            "      - set: build_state.x\n        value: 1\n",
        )
        == []
    )
    assert _dopo(
        tmp_path,
        "      - export: json\n"
        "      - when: '{{ true }}'\n        do: [{set: build_state.x, value: 1}]\n",
    ) == ["/go: export seguito da set"]


def test_gate_vede_le_scritture_dei_moduli_reali(kernel: Kernel):
    # review #584 P3: il "zero referti" non e' vacuo solo se il gate visita
    # la forma reale: un set dopo il save di un comando vero va segnalato
    from src.dsl.interpreter import _action_dopo_scrittura

    reali = [
        (n, c)
        for n, c in kernel.commands.items()
        if any(
            isinstance(a, dict) and "save_session" in a for a in c.get("action") or []
        )
    ]
    assert reali, "nessun comando reale con save_session al primo livello"
    nome, cmd = reali[0]
    finto = copy.deepcopy(cmd)
    finto["action"].append({"set": "build_state.x", "value": 1})
    assert _action_dopo_scrittura({nome: finto}) == [
        f"{nome}: save_session seguito da set"
    ]


def test_gate_referto_nomina_il_verbo_non_la_prima_chiave(tmp_path):
    assert _dopo(
        tmp_path,
        "      - save_session: {key: k, value: v}\n"
        "      - value: 1\n        set: build_state.x\n",
    ) == ["/go: save_session seguito da set"]


def test_gate_corpi_di_foreach_for_e_cases(tmp_path):
    # review #584 giro 2 P3: actions (foreach), do (for), cases.do (switch)
    assert _dopo(
        tmp_path,
        "      - foreach: build_state.lista\n        actions:\n"
        "          - save_session: {key: k, value: v}\n"
        "          - set: build_state.x\n            value: 1\n",
    ) == ["/go: save_session seguito da set"]
    assert _dopo(
        tmp_path,
        "      - for: x in build_state.lista\n        do:\n"
        "          - export: json\n"
        "          - set: build_state.x\n            value: 1\n",
    ) == ["/go: export seguito da set"]
    switch = (
        "      - switch: '{{ m }}'\n        cases:\n"
        "          - when: a\n            do: [{save_session: {key: k, value: v}}]\n"
        "          - when: b\n            do: [{set: build_state.x, value: 1}]\n"
    )
    assert _dopo(tmp_path, switch) == []  # case esclusivi
    assert _dopo(tmp_path, switch + "      - append: build_state.l\n") == [
        "/go: save_session seguito da append"
    ]


def test_gate_action_vuota_dopo_scrittura_non_rompe_il_check(tmp_path):
    # Codex #584 P2: {} e' un no-op tollerato da _dispatch; il gate non
    # deve sollevare StopIteration
    assert _dopo(
        tmp_path, "      - save_session: {key: k, value: v}\n      - {}\n"
    ) == ["/go: save_session seguito da ?"]


# seguito ADR 016: il gate segue i comandi chiamati via command / route /
# call_command. Un comando chiamato che scrive ferma anche il chiamante.
_SALVA = (
    "  /salva:\n    action:\n"
    "      - if: '{{ true }}'\n        then: [{save_session: {key: k, value: v}}]\n"
    "      - output: salvato\n"
)


def _gate(tmp_path, comandi_yaml):
    return _mini(tmp_path, "commands:\n" + comandi_yaml).static_check()[
        "dopo_scrittura"
    ]


def test_gate_segue_il_comando_chiamato_che_scrive(tmp_path):
    for verbo in ("command", "route", "call_command"):
        assert _gate(
            tmp_path,
            _SALVA + "  /go:\n    action:\n"
            f"      - {verbo}: /salva\n"
            "      - set: build_state.x\n        value: 1\n",
        ) == [f"/go: {verbo} /salva seguito da set"], verbo


def test_gate_comando_chiamato_senza_scrittura_nessun_referto(tmp_path):
    assert (
        _gate(
            tmp_path,
            "  /calcola:\n    action: [{set: build_state.y, value: 2}]\n"
            "  /go:\n    action:\n"
            "      - command: /calcola\n"
            "      - set: build_state.x\n        value: 1\n",
        )
        == []
    )


def test_gate_scrittura_transitiva_e_nome_con_firma(tmp_path):
    # /go -> /mezzo -> "/salva <k>" (match sul primo token, come il runtime)
    assert _gate(
        tmp_path,
        _SALVA.replace("/salva:", "'/salva <k>':")
        + "  /mezzo:\n    action: [{route: '/salva {{ k }}'}]\n"
        "  /go:\n    action:\n"
        "      - command: /mezzo\n"
        "      - append: build_state.l\n",
    ) == ["/go: command /mezzo seguito da append"]


def test_gate_nome_esatto_prima_del_primo_token(tmp_path):
    # come il runtime: "/salva" esiste, quindi "/salva <k>" (che scrive) non
    # e' il bersaglio anche se viene prima
    assert (
        _gate(
            tmp_path,
            _SALVA.replace("/salva:", "'/salva <k>':")
            + "  /salva:\n    action: [{output: niente}]\n"
            "  /go:\n    action:\n"
            "      - command: /salva\n"
            "      - set: build_state.x\n        value: 1\n",
        )
        == []
    )


def test_gate_chiamate_cicliche_non_ricorrono(tmp_path):
    assert (
        _gate(
            tmp_path,
            "  /a:\n    action: [{command: /b}, {set: build_state.x, value: 1}]\n"
            "  /b:\n    action: [{command: /a}]\n",
        )
        == []
    )


def test_gate_ciclo_indipendente_dall_ordine(tmp_path):
    # review #588 P2: /c raggiunge /x (che scrive) passando per un ciclo;
    # il referto su /go non deve dipendere dall'ordine dei comandi
    cmds = {
        "/e": "  /e:\n    action: [{command: /x}]\n",
        "/x": "  /x:\n    action: [{command: /c}, {save_session: {key: k, value: v}}]\n",
        "/c": "  /c:\n    action: [{command: /x}]\n",
        "/go": "  /go:\n    action: [{command: /c}, {set: build_state.a, value: 1}]\n",
    }
    for ordine in (["/e", "/x", "/c", "/go"], ["/go", "/e", "/x", "/c"]):
        referti = _gate(tmp_path, "".join(cmds[n] for n in ordine))
        assert "/go: command /c seguito da set" in referti, ordine


def test_gate_bersaglio_come_il_runtime(tmp_path):
    # review #588 P3: nome tra virgolette (shlex) e command vuoto con route
    for chiamata in (
        "{command: '\"/salva\" x'}",
        "{command: '', route: /salva}",
        "{call_command: '', command: /salva}",
    ):
        assert (
            _gate(
                tmp_path,
                _SALVA + "  /go:\n    action:\n"
                f"      - {chiamata}\n"
                "      - set: build_state.x\n        value: 1\n",
            )
            != []
        ), chiamata


def test_gate_chiamante_prima_dello_scrivente(tmp_path):
    # il punto fisso ripassa: /go -> /a -> /salva, con /salva definito dopo
    assert _gate(
        tmp_path,
        "  /go:\n    action: [{command: /a}, {set: build_state.x, value: 1}]\n"
        "  /a:\n    action: [{command: /b}]\n"
        "  /b:\n    action: [{command: /salva}]\n" + _SALVA,
    ) == ["/go: command /a seguito da set"]


def test_gate_virgolette_malformate_nessun_referto(tmp_path):
    # il runtime non chiama niente (tokenizzazione_fallita): niente crash
    assert (
        _gate(
            tmp_path,
            _SALVA + "  /go:\n    action:\n"
            "      - command: '\"/salva'\n"
            "      - set: build_state.x\n        value: 1\n",
        )
        == []
    )


def test_gate_vede_le_chiamate_dei_moduli_reali(kernel: Kernel):
    # non vacuita': /loot_export_vtt chiama /export_vtt, che esporta; un set
    # aggiunto dopo la chiamata va segnalato
    from src.dsl.interpreter import _action_dopo_scrittura

    comandi = copy.deepcopy(kernel.commands)
    comandi["/loot_export_vtt"]["action"].append({"set": "build_state.x", "value": 1})
    assert "/loot_export_vtt: call_command /export_vtt seguito da set" in (
        _action_dopo_scrittura(comandi)
    )


def test_encounter_save_load_param_name(tmp_path):
    # /save_encounter e /load_encounter dichiarano il param `name`, lo stesso
    # nome del primo argomento di run_command: prima del fix TypeError
    # "got multiple values for argument 'name'" e il comando non partiva mai
    from src.dsl.store import JsonFilePort

    k = load_kernel(MODULES, only=("Encounter_Designer.txt",))
    port = JsonFilePort(tmp_path / "store.json")
    it = Interpreter(k, port=port)
    it.state["encounter_state"] = {"enemies": ["goblin"]}
    it.run_command("/save_encounter", name="cripta")
    assert port.load("enc_cripta") == {"enemies": ["goblin"]}
    it.state["encounter_state"] = {}
    it.run_command("/load_encounter", name="cripta")
    assert it.state["encounter_state"] == {"enemies": ["goblin"]}


def test_encounter_percorso_digitato_e_chiave_depth(tmp_path):
    # Review #585: il testo digitato (nodo wizard -> _dispatch_command,
    # render=False) arriva a run_command come keyword; anche `_depth=`
    # digitato non deve collidere con l'argomento interno
    from src.dsl.store import JsonFilePort

    k = load_kernel(MODULES, only=("Encounter_Designer.txt",))
    port = JsonFilePort(tmp_path / "store.json")
    it = Interpreter(k, port=port)
    it.state["encounter_state"] = {"enemies": ["orco"]}
    it._dispatch_command("/save_encounter cripta", 0, {}, render=False)
    assert port.load("enc_cripta") == {"enemies": ["orco"]}
    it._dispatch_command("/save_encounter name=torre _depth=1", 0, {}, render=False)
    assert port.load("enc_torre") == {"enemies": ["orco"]}


# ---- Seguito ADR 016: errori di I/O in lettura, dettaglio senza path ----

LETTURA = """
commands:
  /l:
    params: [nome]
    action:
      - load_session: { key: 'build_{{ nome }}', as: b }
      - if: '{{ b is not none }}'
        then: [ {output: caricata} ]
        else: [ {output: nessuna} ]
  /k:
    action:
      - list_session_keys: { prefix: build_, as: ks }
      - if: '{{ ks | length > 0 }}'
        then: [ {output: lista} ]
        else: [ {output: vuota} ]
"""


def _lette(it):
    return [e["lettura_fallita"] for e in it.events if "lettura_fallita" in e]


def test_load_store_corrotto_ferma_senza_falso_non_trovato(tmp_path):
    # censimento: i 7 load/list dei moduli hanno un ramo "nessun salvataggio";
    # proseguire con None stamperebbe quel falso esito su store illeggibile
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    port = JsonFilePort(path)  # lo store si guasta dopo l'init
    path.write_text("{non json", encoding="utf-8")
    it = Interpreter(_mini(tmp_path, LETTURA), port=port)
    it.run_command("/l", nome="Grog")  # non solleva verso l'host
    assert it.output_log == ["Lettura non riuscita (errore_io)."]
    assert _lette(it) == [
        {"verbo": "load_session", "motivo": "errore_io", "comando": "/l"}
    ]
    assert _fallite(it) == []  # una lettura non e' una scrittura fallita


def test_list_store_non_utf8_ferma_senza_falsa_lista_vuota(tmp_path):
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    port = JsonFilePort(path)  # lo store si guasta dopo l'init
    path.write_bytes(b"\xff\xfe{}")
    it = Interpreter(_mini(tmp_path, LETTURA), port=port)
    it.run_command("/k")
    assert it.output_log == ["Lettura non riuscita (errore_io)."]
    assert any(e.get("errore_io") == "build_" for e in it.events)
    assert [f["verbo"] for f in _lette(it)] == ["list_session_keys"]


class _LetturaRotta(FakePort):
    def load(self, key):
        raise PermissionError(13, "Permission denied", "/segreto/store.json")

    def list(self, prefix):
        raise PermissionError(13, "Permission denied", "/segreto/store.json")


def test_lettura_fuori_da_un_punto_d_ingresso_lega_comunque(tmp_path):
    # fuori da run_command il fermo e' no-op: il nome deve restare legato
    it = Interpreter(_mini(tmp_path, LETTURA), port=_LetturaRotta())
    it._v_load_session({"load_session": {"key": "build_x", "as": "b"}}, {}, 0)
    it._v_list_session_keys({"list_session_keys": {"prefix": "b", "as": "ks"}}, {}, 0)
    assert it.scratch["b"] is None and it.scratch["ks"] == []


def test_dettaglio_errore_io_senza_path(tmp_path):
    # review #582: str(OSError) contiene il path dello store
    it = Interpreter(_mini(tmp_path, LETTURA), port=_LetturaRotta())
    it.run_command("/l", nome="Grog")
    det = [e["dettaglio"] for e in it.events if "errore_io" in e]
    assert det == ["Permission denied"]


def test_store_non_oggetto_e_errore_io_non_attributeerror(tmp_path):
    # review #586 (P2): `[]` e' JSON valido ma non uno store; prima load/list
    # davano AttributeError grezzo verso l'host
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    path.write_text("[]", encoding="utf-8")
    it = Interpreter(_mini(tmp_path, LETTURA), port=JsonFilePort(path))
    it.run_command("/l", nome="Grog")
    assert it.output_log == ["Lettura non riuscita (errore_io)."]
    it2 = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=JsonFilePort(path))
    it2.run_command("/s", nome="Grog")  # accusa lo store, non il valore
    assert [f["motivo"] for f in _fallite(it2)] == ["errore_io"]


def test_store_annidato_troppo_e_errore_io_non_recursionerror(tmp_path):
    # ADR 016 "Rinviati" (review #586): json.loads su uno store annidato oltre
    # il limite di ricorsione dava RecursionError grezzo verso l'host
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    path.write_text('{"k": ' + "[" * 100_000 + "]" * 100_000 + "}", encoding="utf-8")
    it = Interpreter(_mini(tmp_path, LETTURA), port=JsonFilePort(path))
    it.run_command("/l", nome="Grog")
    assert it.output_log == ["Lettura non riuscita (errore_io)."]
    it2 = Interpreter(_mini(tmp_path, SAVE_FAILSTOP), port=JsonFilePort(path))
    it2.run_command("/s", nome="Grog")  # accusa lo store, non il valore
    assert [f["motivo"] for f in _fallite(it2)] == ["errore_io"]


def test_store_corrotto_prima_dell_init_non_rompe_il_costruttore(tmp_path):
    # review #586 (P2): JsonFilePort() leggeva il file nel costruttore, fuori
    # da ogni punto d'ingresso: Interpreter() sollevava su store corrotto
    from src.dsl.store import JsonFilePort

    path = tmp_path / "store.json"
    path.write_text("{non json", encoding="utf-8")
    it = Interpreter(_mini(tmp_path, LETTURA), port=JsonFilePort(path))
    it.run_command("/k")
    assert it.output_log == ["Lettura non riuscita (errore_io)."]


def test_bersaglio_errore_io_troncato(tmp_path):
    # review #586 (P3): il prefisso non ha whitelist ne' limite di lunghezza
    it = Interpreter(_mini(tmp_path, LETTURA), port=_LetturaRotta())
    it._v_list_session_keys(
        {"list_session_keys": {"prefix": "p" * 200, "as": "ks"}}, {}, 0
    )
    assert [len(e["errore_io"]) for e in it.events if "errore_io" in e] == [80]


# ---- narrative_flow: export mai eseguiti (contratto esito save, 5.2) ----


def _storia(ready=True):
    k = load_kernel(MODULES, only=("narrative_flow.txt",))
    port = FakeExportPort()
    it = Interpreter(k, export_port=port)
    it.state["story_state"] = {
        "title": "La Cripta di Vetro",
        "genre": "Fantasy",
        "tone": "Cupo",
        "premise": "Un ladro deve restituire una reliquia.",
        "protagonists": [
            {
                "nome": "Ilse",
                "ruolo": "ladra",
                "motivazione": "debito",
                "arc": {"want": "oro", "need": "fiducia", "lie": "solo io"},
            }
        ],
        "timeline": [{"atto": 1, "capitolo": 1, "evento": "Furto alla cripta"}],
        "qa": {"ready_for_export": ready},
    }
    return it, port


@pytest.mark.parametrize(
    "cmd, ext, atteso",
    [
        ("/export_bible_md", "md", "Ilse"),
        ("/export_beats_csv", "csv", "Furto alla cripta"),
        ("/export_story_md", "md", "Furto alla cripta"),
        ("/export_story_pdf", "pdf", "La Cripta di Vetro"),
    ],
)
def test_narrative_export_scrive_il_documento(cmd, ext, atteso):
    # prima: `when` ed `export` nello stesso dict, `export` non girava mai e
    # il comando stampava comunque "esportata come ..."
    it, port = _storia()
    it.run_command(cmd)
    assert list(port.files) == [f"export_1.{ext}"]
    doc = port.files[f"export_1.{ext}"]
    assert atteso in doc and "pronto" not in doc and "esportat" not in doc
    assert it.output_log[-1].endswith(f"export_1.{ext}.")


@pytest.mark.parametrize(
    "cmd",
    ["/export_bible_md", "/export_beats_csv", "/export_story_md", "/export_story_pdf"],
)
def test_narrative_export_bloccato_senza_qa(cmd):
    it, port = _storia(ready=False)
    it.run_command(cmd)
    assert port.files == {}
    assert it.output_log == ["\U0001f6ab Export bloccato: QA incompleto (/qa_story)."]


def test_narrative_export_porta_rotta_niente_successo():
    it, _ = _storia()
    it.export_port = _ExportRotto()
    it.run_command("/export_story_md")
    assert it.output_log[-1] == "Export non riuscito (errore_io)."


def test_narrative_beats_csv_virgolette_raddoppiate():
    it, port = _storia()
    it.state["story_state"]["timeline"] = [
        {"atto": 2, "capitolo": 1, "evento": 'Il "patto", rotto'}
    ]
    it.run_command("/export_beats_csv")
    assert port.files["export_1.csv"].splitlines() == [
        "atto,capitolo,evento",
        '2,1,"Il ""patto"", rotto"',
    ]


def test_narrative_bible_include_l_arco():
    # review #587 (P3): il ramo `p.arc` della bible non era esercitato
    it, port = _storia()
    it.run_command("/export_bible_md")
    assert "- Arco: want oro, need fiducia, lie solo io" in port.files["export_1.md"]


def test_narrative_storia_preferisce_la_prosa_al_beat():
    # Codex #587 (P2): `evento` e' l'etichetta del beat (Setup, Climax...),
    # `testo` la prosa della scena: la storia esporta la prosa
    it, port = _storia()
    it.state["story_state"]["timeline"] = [
        {"atto": 1, "capitolo": 1, "evento": "Setup", "testo": "Ilse entra."}
    ]
    it.run_command("/export_story_md")
    assert "Ilse entra." in port.files["export_1.md"]


# ---- meta_doc: export del documento reale (ADR 010 + ADR 016) ----


def _meta_doc_export(vuoto=False):
    """Stato seminato: /new_doc e /section sono residui separati."""
    k = load_kernel(MODULES, only=("meta_doc.txt",))
    port = FakeExportPort()
    it = Interpreter(k, export_port=port)
    if vuoto:
        it.state["doc_state"] = {}
        return it, port
    it.state["doc_state"] = {
        "title": "Guida Taverna",
        "kind": "howto",
        "module_targets": ["MinMax Builder"],
        "targets": ["Legacy Target"],
        "outline": ["Scopo", "Fonti"],
        "sections": {
            "Scopo": "Testo scopo {{pageNumber}}",
            "Fonti": ["Riga fonti"],
            "Extra": ["Primo frammento", "Secondo frammento"],
        },
        "sources": {
            "RAW": ["CRB p. 10"],
            "PFS": ["PFS p. 20"],
            "META": ["Guida meta"],
            "archivist": ["CRB p. 10", "PFS p. 20", "Solo Archivist"],
            "meta": ["Guida meta", "Solo Explain"],
        },
        "embeds": {
            "diagrams": ["NON_ESPORTARE_DIAGRAMMA"],
            "any": ["NON_ESPORTARE_EMBED"],
        },
    }
    return it, port


@pytest.mark.parametrize(
    "cmd, params, ext, annuncio",
    [
        ("/export_doc", {"format": "md"}, "md", "Export md avviato"),
        ("/export_doc_brew", {}, "brew", "Export Homebrewery pronto"),
    ],
)
def test_meta_doc_export_scrive_documento_reale_e_path(cmd, params, ext, annuncio):
    it, port = _meta_doc_export()
    it.run_command(cmd, **params)

    path = f"export_1.{ext}"
    assert list(port.files) == [path]
    doc = port.files[path]
    assert "Guida Taverna" in doc
    assert "Tipo: howto" in doc
    assert "MinMax Builder" in doc
    assert "Legacy Target" not in doc
    assert "Encounter Designer" not in doc  # esempio dei defaults, non un target
    assert annuncio not in doc
    assert "{{pageNumber}}" in doc
    assert "NON_ESPORTARE_DIAGRAMMA" not in doc
    assert "NON_ESPORTARE_EMBED" not in doc
    assert "\n\n\n" not in doc

    # Titoli e corpi seguono outline -> extra; le liste non diventano repr.
    titoli = [doc.index(f"## {nome}") for nome in ("Scopo", "Fonti", "Extra")]
    assert titoli == sorted(titoli)
    assert all(doc.count(f"## {nome}") == 1 for nome in ("Scopo", "Fonti", "Extra"))
    assert "Testo scopo" in doc
    assert "Riga fonti" in doc
    assert "['Primo frammento', 'Secondo frammento']" not in doc
    assert "Primo frammento" in doc and "Secondo frammento" in doc
    assert (
        doc.index("Testo scopo")
        < doc.index("Riga fonti")
        < doc.index("Primo frammento")
    )
    assert doc.count("Primo frammento") == 1

    # Le liste con badge precedono archivist/meta: dedup senza perdere ambito.
    assert "[RAW] CRB p. 10" in doc
    assert "[PFS] PFS p. 20" in doc
    assert "[META] Guida meta" in doc
    assert "Solo Archivist" in doc and "Solo Explain" in doc
    assert doc.count("CRB p. 10") == 1
    assert doc.count("PFS p. 20") == 1
    assert doc.count("Guida meta") == 1

    assert it.output_log[0] == doc
    assert it.output_log[-1].endswith(f"{path}.")
    assert annuncio not in it.output_log[-1]
    assert _fallite(it) == []


@pytest.mark.parametrize(
    "campo, valore, messaggio",
    [
        (
            "outline",
            [],
            "❌ Export bloccato: outline assente. Usa /import_template.",
        ),
        (
            "sources",
            {},
            "❌ Export bloccato: servono almeno 1 RAW/PFS (Archivist/Ruling).",
        ),
    ],
)
def test_meta_doc_export_doc_guardie_invariate(campo, valore, messaggio):
    it, port = _meta_doc_export()
    it.state["doc_state"][campo] = valore
    it.run_command("/export_doc", format="md")
    assert it.output_log == [messaggio]
    assert port.files == {}


@pytest.mark.parametrize(
    "params, motivo, evento",
    [
        ({}, "parametro_non_legato", "update_parziale"),
        ({"format": "exe"}, "formato_non_valido", "formato_export_non_valido"),
    ],
)
def test_meta_doc_export_doc_rifiuto_dopo_documento_senza_falso_successo(
    params, motivo, evento
):
    it, port = _meta_doc_export()
    it.run_command("/export_doc", **params)
    assert "Guida Taverna" in it.output_log[0]
    assert it.output_log[-1] == f"Export non riuscito ({motivo})."
    assert len(it.output_log) == 2  # documento + riga standard, nessun successo
    assert any(evento in e for e in it.events)
    assert [f["motivo"] for f in _fallite(it)] == [motivo]
    assert port.files == {}


@pytest.mark.parametrize(
    "cmd, params",
    [("/export_doc", {"format": "md"}), ("/export_doc_brew", {})],
)
def test_meta_doc_export_porta_rotta_niente_successo(cmd, params):
    it, _ = _meta_doc_export()
    it.export_port = _ExportRotto()
    it.run_command(cmd, **params)  # nessuna eccezione grezza verso l'host
    assert "Guida Taverna" in it.output_log[0]
    assert it.output_log[-1] == "Export non riuscito (errore_io)."
    assert len(it.output_log) == 2  # documento + riga standard, nessun successo
    assert [f["motivo"] for f in _fallite(it)] == ["errore_io"]


def test_meta_doc_export_brew_stato_vuoto_senza_nuove_guardie():
    it, port = _meta_doc_export(vuoto=True)
    it.run_command("/export_doc_brew")
    assert list(port.files) == ["export_1.brew"]
    doc = port.files["export_1.brew"]
    assert doc == ""
    assert "Encounter Designer" not in doc
    assert it.output_log[-1].endswith("export_1.brew.")
    assert _fallite(it) == []

    # Nessun dato inventato o nondeterminismo nel documento vuoto/minimo.
    it2, port2 = _meta_doc_export(vuoto=True)
    it2.run_command("/export_doc_brew")
    assert port2.files["export_1.brew"] == doc
