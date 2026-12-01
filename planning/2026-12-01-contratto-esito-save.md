# Proposta -- Contratto unico sull'esito dei verbi che scrivono (save/export)

Variante C ratificata dall'owner il 01/12/2026; contratto unico deciso lo stesso giorno.

- **Data**: 2026-12-01
- **Revisione**: v2, rilievi di una review indipendente recepiti (wizard e
  stato corrente, contatore di annidamento, `update_parziale` sul ramo
  d'eccezione, `OSError` come cambio di contratto, gate statico).
- **Stato**: RATIFICATA (variante C, owner, 01/12/2026). Nessuna modifica al
  codice in questo documento: il codice arriva a fette, una PR per fetta.
- **Origine**: coda lavori, review Codex della PR #554 (giro 5): "il verbo e'
  onesto, il modulo mente".
- **Decisione owner gia' presa (2026-12-01)**: contratto UNICO nel DSL, non
  correzione comando per comando.
- **Numero ADR proposto**: ADR 016 (l'ultimo in `planning/decisions.md` e'
  ADR 015). Emenda ADR 009 ("evento + no-op del verbo") e ADR 010.

## 1. Problema

I verbi che scrivono su porta sono onesti: quando rifiutano, lo dicono con un
evento e non scrivono niente. Ma l'esito del verbo non ferma le action
successive del comando. Il comando prosegue e stampa la sua riga di successo.

Codice (riferimenti verificati sul ramo, base `48963f8`):

- `src/dsl/interpreter.py:1325-1343` `_v_save_session`: quattro modi di
  fallire, tutti con `return` silenzioso verso il comando:
  - chiave che legge un param non legato -> `_skip_node` (`:1315`), finisce
    in `_saltati` e diventa `update_parziale` SOLO a fine comando
    (`:804-813`), cioe' DOPO l'output di successo;
  - chiave fuori whitelist `SESSION_KEY_RE` (`:34`) -> evento
    `chiave_sessione_non_valida` (`:1318-1322`);
  - valore che legge un param non legato -> `_skip_node` (`:1330`);
  - `TypeError`/`ValueError` da `port.save` -> evento
    `valore_non_serializzabile` (`:1338-1343`).
- `src/dsl/interpreter.py:1380-1398` `_v_export`: formato saltato (`:1387`),
  formato fuori whitelist -> `formato_export_non_valido` (`:1391-1393`),
  nessun output -> `export_senza_output` (`:1394-1396`). Anche qui `return`,
  e il comando prosegue.
- `src/dsl/interpreter.py:815-819` `_run_actions`: esegue le action in
  sequenza senza alcun canale di esito.
- `src/dsl/store.py:46-65` `JsonFilePort.save`: `OSError` (disco, permessi)
  non e' catturato dal verbo e risale come eccezione grezza; un file store
  corrotto solleva `json.JSONDecodeError`, che e' sottoclasse di `ValueError`
  e quindi viene rendicontato come `valore_non_serializzabile` (motivo
  sbagliato).

Riproduzione sui moduli reali (script usa-e-getta con porta fake, kernel
`only=` per modulo; output parafrasato, le stringhe originali hanno emoji):

| Comando | Input | Output stampato | Evento | Scritto su porta |
|---|---|---|---|---|
| `/save_build` | `nome_build="../x"` | "Build '../x' salvata con successo." | `chiave_sessione_non_valida` | niente |
| `/save_build` | nome omesso | "Build '' salvata con successo." | `update_parziale` (saltati `save_session:key`) | niente |
| `/save_loot` | `nome="../x"` | "Loot salvato come '../x'." | `chiave_sessione_non_valida` | niente |
| `/save_story` | `titolo="../x"` | "Storia '../x' salvata." | `chiave_sessione_non_valida` | niente |
| `/fork_build` | `variant_id="../x"` | "Fork creato: '../x' -- usa /load_build ..." | `chiave_sessione_non_valida` | niente |
| `/fork_encounter` | `variant_id="../x"` | "Fork creato: ../x." | `chiave_sessione_non_valida` | niente |
| `/export_build` | `format="exe"` | "Export exe pronto (file: MinMax_Build.exe)." | `guard_fail`, `formato_export_non_valido` | nessun file |

Con il nome omesso il comportamento e' identico per tutti i sei comandi save
(output di successo con nome vuoto, evento `update_parziale`, porta vuota).

## 2. Censimento

### 2.1 Comandi con `save_session` (6 siti, 6 comandi)

Nota: la coda lavori citava `minmax_builder.txt:1315` come `/save_build`: e'
`/fork_build`. `/fork_encounter` mancava dall'elenco.

| File:riga (comando / verbo) | Comando | Chiave | Valore | Dopo il verbo stampa | Mente oggi |
|---|---|---|---|---|---|
| `Encounter_Designer.txt:454` / `:458` | `/save_encounter` | `enc_{{name}}` | `encounter_state` | "Encounter salvato come {{name}}." | si' (con nome omesso); vedi 5.2: con nome passato il comando non parte |
| `Encounter_Designer.txt:478` / `:486` | `/fork_encounter` | `enc_{{variant_id}}` | `forked` | "Fork creato: {{variant_id}}." | si' |
| `adventurer_ledger.txt:1252` / `:1256` | `/save_loot` | `loot_{{nome}}` | `loot_state` | "Loot salvato come '{{nome}}'." | si' |
| `minmax_builder.txt:1227` / `:1232` | `/save_build` | `build_{{nome_build}}` | `build_state` | "Build '...' salvata con successo." | si' |
| `minmax_builder.txt:1306` / `:1315` | `/fork_build` | `build_{{variant_id}}` | `forked_build` | "Fork creato: '...' -- usa /load_build ..." | si' |
| `narrative_flow.txt:235` / `:239` | `/save_story` | `story_{{titolo}}` | `story_state` | "Storia '{{titolo}}' salvata." | si' |

### 2.2 Comandi "save" senza verbo eseguibile

| File:riga | Comando | Stato |
|---|---|---|
| `Taverna_NPC.txt:1259` | `/save_npc [nome]` | nessun `action:` (solo `when`, `validators`, `rate_limit`, `behavior`): l'interprete non esegue nulla. Verificato con `k.commands[...]`. |
| `Taverna_NPC.txt:1495` | `/save_hub` | nessun `action:` (solo `validators`, `rate_limit`). Stessa verifica. |
| `narrative_flow.txt:250` | `/save_character` | `append` su `story_state.protagonists` + "Personaggio salvato": e' un merge di stato (ADR 008), non persistenza. |

Il contratto non puo' coprire `/save_npc` e `/save_hub`: non c'e' verbo da
far fallire. Vedi sezione 5.

### 2.3 Altri comandi che stampano successo dopo un verbo che puo' fallire

`export` (ADR 010) ha la stessa forma: verbo che rifiuta a evento, comando che
prosegue. Comandi con `export` seguito da una riga di successo (righe da
`grep`, lette):

| File:riga | Comando | Dopo `export` stampa |
|---|---|---|
| `Encounter_Designer.txt:419` (`:432`, `:436`) | `/export_encounter` | "Export VTT: ..." / "Export: ..." |
| `adventurer_ledger.txt:1100` (`:1104`) | `/export_pg_sheet` | "Export Scheda PG completato." |
| `adventurer_ledger.txt:1107` (`:1115`) | `/export_pg_sheet_json` | "Export Scheda PG (JSON binding) completato." |
| `adventurer_ledger.txt:1118` (`:1126`) | `/sources_sync_archivist` | "Sync verso Archivist pronto." |
| `adventurer_ledger.txt:1168` (`:1178`) | `/export_loot` | "Export completato ({{format}})." |
| `adventurer_ledger.txt:1191` (`:1198`) | `/export_slots` | "Export slot view completato." |
| `adventurer_ledger.txt:1201` (`:1211`) | `/export_vtt` | "Export VTT completato." |
| `minmax_builder.txt:1251` (`:1259`) | `/export_build` | "Export {{format}} pronto (file: ...)." -- riprodotto sopra |
| `minmax_builder.txt:1262` (`:1269`) | `/export_vtt` | "Export VTT completato (file: ...)." |

Comandi con `export` come ULTIMA action (nessuna riga dopo, quindi nessuna
menzogna "dopo"; il contratto li copre comunque perche' rende visibile il
fallimento): `meta_doc.txt:440` `/export_doc` (`:457`), `meta_doc.txt:477` `/doc_pack`
(`:486`), `meta_doc.txt:500` `/export_doc_brew` (`:504`). In questi tre la
riga di successo e' stampata PRIMA del verbo: vedi limiti in 5.

`load_session` / `list_session_keys`: con chiave o prefisso rifiutati
restituiscono `None` / `[]` e il modulo stampa "non trovato" / "nessun
salvataggio". E' un messaggio impreciso, non un falso successo: fuori dal
contratto (5.3).

## 3. Il contratto

### 3.1 Criterio di scelta

Una sola domanda separa le varianti: **con un modulo NON modificato e un verbo
fallito, cosa c'e' in `output_log`?** Il buco va chiuso per costruzione, non
per disciplina di authoring.

### 3.2 Variante A -- esito in scratch, consultato dal modulo

Il verbo scrive `scratch["esito_scrittura"] = {"stato": "ok"|"fallito",
"motivo": ...}`; il modulo racchiude l'output in
`if: '{{ esito_scrittura.stato == "ok" }}'`.

- Pro: piccolo nell'interprete (una riga per ramo di fallimento); il modulo
  puo' scrivere un messaggio di fallimento suo.
- Contro: opt-in. Con modulo non modificato la riga di successo resta in
  `output_log`: il buco non si chiude. Richiede di riscrivere 6 comandi save
  + 9 export (rituale moduli completo) e un gate statico nuovo (G3) per
  impedire che il prossimo comando dimentichi l'`if`. Lo scratch e' per-comando
  (MEDIA-8): un esito di un comando annidato non arriva al chiamante.

### 3.3 Variante B -- blocchi `on_ok` / `on_fail` sul verbo

`save_session: {key, value, on_ok: [...], on_fail: [...]}`; la riga di
successo si sposta dentro `on_ok`.

- Pro: l'esito e' locale al verbo, leggibile nel YAML.
- Contro: stesso difetto di A (opt-in, modulo non modificato = menzogna
  intatta, serve un gate statico). In piu' `on_fail` e' gia' chiave
  STRUCTURAL con un altro significato (stringa messaggio in `guard_all` e
  nelle guardie wizard, `interpreter.py:333`, `:645`, `:1300`): sovraccarico.
  Annida action dentro un verbo: nuova forma da insegnare a loader, G2
  (`_collect_verbs`) e G3.

### 3.4 Variante C -- fallimento che ferma il comando (fail-stop) -- RACCOMANDATA

Un verbo che scrive su porta e fallisce **interrompe il comando**: nessuna
action successiva gira, quindi nessuna riga di successo puo' uscire. L'
interprete aggiunge una riga di fallimento standard a `output_log` e un evento.

Regole:

1. **Verbi coperti**: solo quelli che persistono su porta: `save_session` ed
   `export`. I verbi che mutano stato (`set`, `append`, `update_dict`, ...)
   restano ADR 008: l'update parziale e' un merge che prosegue. Non regredisce.
2. **Esiti**: due, `ok` | `fallito(motivo)`. Niente `parziale`:
   `_v_save_session` scrive tutto o niente (una chiave, un valore, un
   `port.save` atomico), quindi uno stato parziale non e' raggiungibile e non
   entra nel contratto.
3. **Motivi** (chiusi, uno per ramo): `parametro_non_legato` (chiave, valore o
   formato saltati da ADR 008), `chiave_non_valida`, `valore_non_serializzabile`,
   `formato_non_valido`, `nessun_output`, `errore_io` (`OSError`; file store
   corrotto, oggi rendicontato male, vedi 1).
4. **Eventi esistenti invariati**: `chiave_sessione_non_valida`,
   `valore_non_serializzabile`, `formato_export_non_valido`,
   `export_senza_output` restano; `update_parziale` resta emesso anche quando
   il comando si ferma (il test `test_save_con_param_omesso_non_fabbrica_chiave`,
   `tests/test_dsl_interpreter.py:932`, deve restare verde). In piu' un
   evento nuovo `scrittura_fallita: {verbo, motivo, comando}`.
5. **Output**: una riga standard, es. "Salvataggio non riuscito (<motivo>)."
   per `save_session`, "Export non riuscito (<motivo>)." per `export`. Testo
   ASCII-safe, nessun dato utente non validato oltre al motivo.
6. **Annidamento**: il fermo risale fino al punto d'ingresso. Un comando
   chiamato via `command:` / `call_command:` / `route:` che fallisce ferma
   anche il chiamante: altrimenti il chiamante stamperebbe il suo successo.
   Punti d'ingresso che eseguono action e devono convertire il fermo in
   riga+evento: `run_command` al livello piu' esterno (contatore di
   annidamento sull'istanza, non `_depth`: `run_input` chiama
   `_dispatch_command` con depth 0 e il comando parte a depth 1; il
   contatore si incrementa all'ingresso e si decrementa nel `finally`,
   cosi' un `DslAbort` o qualunque altra eccezione non lo lascia sporco e il
   comando successivo sulla stessa istanza torna a essere "il piu' esterno";
   anche `run_input` incrementa lo stesso contatore, altrimenti un
   `command:` dentro le action di un nodo sarebbe "il piu' esterno", si
   fermerebbe da solo e le action successive del nodo girerebbero) e
   `run_input` (actions di nodo, `_advance`, `goto_state` action-only girano
   fuori da `run_command`). `route_input` / `router.py` non eseguono verbi che
   scrivono su porta (applicano solo `set` dei decorator e impostano
   `runtime.route_to`, `router.py:62`, `:136`, `:201`): nessun punto da coprire.
7. **Meccanica** (ponytail): un'eccezione interna privata (es.
   `_ScritturaFallita(verbo, motivo)`), sollevata dal verbo DOPO aver
   appendato il suo evento abituale; catturata solo ai punti d'ingresso del
   punto 6. Non e' `DslAbort`: `DslAbort` oggi significa difetto del modulo
   o del comando (comando sconosciuto, template mancante, ricorsione) e
   risale all'host; un nome non valido digitato dall'utente non deve diventare
   un'eccezione per l'host. Il `finally` di `run_command` (`:795-802`)
   ripristina scratch e frame (`_saltati`, `_unbound`, `_guards`). Oggi
   `saltati = self._saltati` sta dentro il `try` (`:794`): sul ramo
   d'eccezione l'aggregato `update_parziale` andrebbe perso. Regola: OGNI
   frame attraversato dal fermo emette il proprio `update_parziale` (con i
   `saltati` e i `param_non_legati` di quel frame) PRIMA che il `finally`
   ripristini il frame del chiamante; poi l'eccezione prosegue verso l'alto.
   L'ordine degli eventi resta interno -> esterno, come oggi per i comandi
   annidati che terminano normalmente.
8. **Wizard e stato corrente**: la premessa "il nodo non avanza" non basta,
   perche' lo stato corrente viene scritto PRIMA delle action del nodo
   d'arrivo: `_advance` fa `set_path(runtime.current_state, target)` a
   `:694` e solo dopo esegue le action (`:700` per i nodi `end`, `:704` per
   gli action-only); `_v_goto_state` scrive a `:1025` e esegue le action a
   `:1036`. Un fermo dentro quelle action lascerebbe `current_state` sul
   nodo che ha fallito, e in un nodo `end` salterebbe il ritorno a `IDLE`
   (`:701`). Comportamento scelto:
   - **ogni punto d'ingresso** (`run_command` piu' esterno, `run_input`)
     fotografa `runtime.current_state` all'ingresso e, sul fermo, lo
     **ripristina** al valore fotografato. Regola unica: un input che
     fallisce una scrittura lascia il wizard dove l'utente lo aveva
     trovato, come una guardia fallita (`:643-646`), e l'utente puo'
     riprovare con lo stesso input;
   - **nodo `end`**: nessun caso speciale nel codice, ma va scritto: il
     ritorno a `IDLE` NON avviene e lo stato torna al nodo di partenza
     dell'input. Il wizard non si chiude su un salvataggio finale fallito;
   - **`goto_state` da comando** (es. `/chase_start`): stesso ripristino,
     fatto dal `run_command` piu' esterno; se lo stato di partenza era
     assente, la chiave viene rimossa con un `pop` esplicito sul dict
     `runtime` (`set_path` non cancella, e `None` non equivale all'assenza);
   - il ripristino tocca SOLO `runtime.current_state`: le altre mutazioni
     restano (niente rollback, vedi 5.1). E' l'unica eccezione al "nessun
     rollback", da scrivere nell'ADR: annulla anche un cambio di
     `current_state` fatto di proposito (da un `set` o da un nodo `end`)
     PRIMA del verbo fallito nello stesso comando.

**Come il modulo consulta l'esito**: non lo consulta, ed e' voluto. Il
contratto e' "una riga dopo un verbo che scrive gira solo se il verbo ha
scritto". Il modulo non ha niente da dimenticare. Un messaggio di fallimento
personalizzato per modulo (es. riuso di una chiave `on_fail:` stringa sul
verbo, come gia' in `guard_all`) e' un'estensione possibile, non necessaria:
YAGNI finche' nessuno la chiede.

**Cosa succede se il modulo "non lo consulta"**: e' il caso di default ed e'
sicuro per costruzione.

- Pro: zero moduli toccati (nessun rituale YAML/RAG per la correzione);
  chiude i 6 save e i 9 export in un colpo, e ogni comando futuro; il cambio
  e' circoscritto a due verbi, un'eccezione e due punti di cattura
  (stima: 30-50 righe di produzione).
- Contro: le action dopo il verbo fallito non girano neanche quando sarebbero
  innocue (oggi nessun comando censito ha action utili dopo il save/export:
  solo l'output). Le mutazioni di stato fatte PRIMA del verbo restano (niente
  rollback; es. `/fork_build` ha gia' scritto `forked_build.variant_id`).
  Messaggio di fallimento generico, non nella voce del modulo.

### 3.5 Raccomandazione

**Variante C.** E' l'unica in cui, con modulo non modificato e verbo fallito,
`output_log` non contiene la riga di successo. A e B sono opt-in e
richiederebbero comunque un gate statico per diventare sicure: piu' codice,
stessa garanzia ottenuta peggio.

## 4. Piano a fette

Rituale per ogni fetta (AGENTS.md): test verdi con output mostrato
(`pytest tests/test_dsl_interpreter.py`, poi la verifica completa indicata in
AGENTS.md); `tools/legal_filter.py` a 0 violazioni prima del commit; commit con
trailer ADR-0011. **Nessuna fetta tocca `src/modules/`**: validita' YAML e
reindice RAG non servono (si dichiara nel PR). `tools/check_instruction_guards.py`
cerca le frasi "mai silenzioso" e "mai competenza finta" in `interpreter.py`:
non vanno rimosse.

### Fetta 1 -- fail-stop su `save_session`

- **RED** (`tests/test_dsl_interpreter.py`, mini-modulo con `save_session` +
  `output: salvato`):
  1. chiave rifiutata (`nome="../x"`): `"salvato"` non in `output_log`;
     eventi contengono `chiave_sessione_non_valida` e `scrittura_fallita`
     con motivo `chiave_non_valida`; porta vuota;
  2. nome omesso: `"salvato"` non in `output_log`; `update_parziale` ancora
     presente; motivo `parametro_non_legato`;
  3. caso ok: `"salvato"` in `output_log`, nessun `scrittura_fallita`;
  4. pin moduli reali: `minmax_builder.txt` `/save_build nome_build="../x"`
     non stampa "salvata con successo"; `adventurer_ledger.txt`
     `/save_loot nome="../x"` non stampa "salvato"; `narrative_flow.txt`
     `/save_story titolo="../x"` non stampa "salvata" (kernel `only=` per
     modulo, porta fake).
- **Codice**: `_v_save_session`, `_session_key` (oggi restituisce None: il
  verbo solleva), `run_command` (cattura al livello esterno, `update_parziale`
  anche sul ramo d'eccezione).
- **Moduli**: nessuno.
- **Stima**: circa 1,5 ore di lavoro + giri di review (non stimabili: la
  storia ES2 mostra da 2 a 10 giri Codex per PR).

### Fetta 2 -- fail-stop su `export`

- **RED**: mini-modulo `output: doc` + `export: '{{format}}'` + `output:
  completato`, con `format="exe"` -> nessun "completato", evento
  `formato_export_non_valido` + `scrittura_fallita(formato_non_valido)`;
  `export` senza output -> `nessun_output`; pin reale `minmax_builder.txt`
  `/export_build format=exe` non stampa "pronto". I cinque test export
  esistenti (da `:1033` a `:1112`) restano verdi.
- **Gate sui moduli reali**: nella stessa fetta si eseguono anche
  `test_copertura_comandi` (`tests/test_dsl_interpreter.py:114`) e
  `test_g3_statico` (`:152`) sul kernel pieno, piu' un test che esegue un
  export fallito su un modulo reale (`/export_build format=exe`) e verifica
  che la copertura e G3 restino invariati e che non esca eccezione.
- **Codice**: `_v_export`.
- **Moduli**: nessuno.
- **Stima**: circa 45 minuti.

### Fetta 3 -- annidamento e wizard

- **RED**:
  - (a) `/esterno` con `command: '/interno ...'` poi `output: ok`;
    `/interno` fallisce il save -> nessun "ok", una sola riga di
    fallimento, un solo `scrittura_fallita`.
  - (b1) wizard: nodo prompt `T.a` con `next: b`, `b` action-only con save
    che fallisce e `next: c` (prompt). Con `current_state == "GameMode.T.a"`,
    `run_input("x")` -> `current_state == "GameMode.T.a"` (NON `T.b`, NON
    `T.c`), prompt di `c` non in `output_log`, riga di fallimento presente.
  - (b2) stesso schema con `b` nodo `end: true` -> `current_state ==
    "GameMode.T.a"` (NON `IDLE`, NON `T.b`).
  - (b3) `/vai` con `goto_state: GameMode.T.b` (b action-only con save che
    fallisce), `current_state` iniziale `"IDLE"` -> dopo il comando
    `current_state == "IDLE"`; con `current_state` iniziale assente -> la
    chiave resta assente.
  - (b4) nodo con action `command: '/interno'` (save che fallisce) seguita da
    `output: dopo` -> "dopo" non in `output_log` (il contatore conta anche
    `run_input`).
  - (c) `run_input` con `/comando` che fallisce -> riga di fallimento,
    nessuna eccezione verso il chiamante.
  - (d) contatore pulito: `/rotto` con `abort:` -> `pytest.raises(DslAbort)`;
    poi, sulla STESSA istanza, `/save nome="../x"` -> riga di fallimento,
    `scrittura_fallita`, nessuna eccezione.
  - (e) `update_parziale` sul ramo d'eccezione: `/esterno` chiama
    `/interno` omettendo un param dichiarato letto da un `set` (saltato),
    poi `/interno` fallisce il save -> eventi contengono `update_parziale`
    con `comando: /interno` e quel `set` tra i `saltati`, e
    `scrittura_fallita`; ordine interno prima di esterno.
- **Codice**: contatore di annidamento (incremento in ingresso, decremento in
  `finally`) condiviso da `run_command` e `run_input`; fotografia e
  ripristino di `runtime.current_state` ai punti d'ingresso; emissione di
  `update_parziale` per frame sul ramo d'eccezione.
- **Moduli**: nessuno.
- **Stima**: circa 2 ore.

### Fetta 4 -- errori di I/O della porta

- **Cambio di contratto verso l'host (da scrivere nell'ADR 016)**: oggi un
  `OSError` della porta esce GREZZO da `run_command`, anche da un comando non
  annidato: `_v_save_session` cattura solo `TypeError`/`ValueError`
  (`:1338`) e `_v_export` non cattura nulla (`:1397`). Dopo questa fetta
  l'host non ricevera' piu' l'eccezione: ricevera' riga di fallimento +
  evento `scrittura_fallita(errore_io)`. E' un comportamento rimosso, non
  solo aggiunto: l'ADR lo dichiara come tale.
- **RED**: porta fake il cui `save` solleva `OSError` -> motivo `errore_io`,
  nessun successo; test che pinna il comportamento RIMOSSO: lo stesso
  `run_command` (comando non annidato) NON solleva piu' `OSError` (oggi lo
  solleva: il test e' rosso prima del fix); `JsonFilePort` su file store
  corrotto -> motivo `errore_io`, NON `valore_non_serializzabile`; stessa cosa
  per `ExportDirPort.write` che solleva `OSError`.
- **Codice**: `_v_save_session` (separare `json.JSONDecodeError` / `OSError`
  da `TypeError` di serializzazione), `_v_export`.
- **Moduli**: nessuno.
- **Stima**: circa 45 minuti.

### Fetta 5 -- documentazione

- ADR 016 in `planning/` + voce in `planning/decisions.md`; emendamento in
  coda ad ADR 009 e ADR 010 ("il verbo fallito ferma il comando");
  glossario `CONTEXT.md` (*esito di scrittura*, *fail-stop*). L'ADR contiene
  anche: il ripristino di `runtime.current_state` (3.4 punto 8), la regola di
  authoring "dopo un verbo che scrive solo `output`/`output_template`", e il
  cambio di contratto `OSError` -> `errore_io` (fetta 4) come comportamento
  rimosso verso l'host.
- **Test**: nessun oracolo (prosa): dichiarato. Si puo' fondere con la fetta 1.
- **Stima**: circa 30 minuti.

### Fetta 6 -- controllo statico sulle action dopo un verbo che scrive (P3)

- **Scopo**: rendere verificabile la regola di authoring di 5.1. Controllo
  in stile G3: nella stessa lista di action, dopo un `save_session` o un
  `export`, ogni action diversa da `output` / `output_template` e' un
  referto ("action che con il fail-stop non girerebbe").
- **RED** (`tests/test_dsl_interpreter.py`): mini-modulo con `save_session`
  seguito da `set:` -> un referto che nomina comando e action; mini-modulo
  con `save_session` seguito solo da `output` -> nessun referto; kernel pieno
  sui moduli reali -> zero referti (atteso dal censimento 2.1 e 2.3, da
  confermare quando il test gira).
- **Codice**: `Kernel.static_check` (stesso posto di G3) o un test dedicato
  che percorre `commands`, ricorsivo su `then`/`else`/`do`/`actions`/`cases`
  come `_collect_verbs`.
- **Moduli**: nessuno (se il kernel pieno desse referti, la correzione dei
  moduli e' una fetta separata con rituale completo).
- **Stima**: circa 45 minuti.

Ordine: 1 -> 2 -> 3 -> 4 -> 6, la 5 con la 1. Le fette 1-2 chiudono il buco
segnalato; 3 lo chiude anche attraverso `command:` e wizard; 4 chiude il
motivo sbagliato e l'eccezione grezza; 6 impedisce che un comando futuro
metta logica dopo il verbo. Totale stima: circa 6 ore di lavoro escluse le
review.

## 5. Rischi e cosa NON fa

### 5.1 Rischi

- **Action dopo il verbo saltate**: oggi nessun comando censito ne ha di
  utili, ma un comando futuro potrebbe mettere logica dopo un save. Il
  contratto va scritto nell'ADR come regola di authoring: "dopo un verbo che
  scrive, solo cio' che deve accadere SE ha scritto".
- **Catene esistenti**: unica catena action reale verso un comando censito e'
  `adventurer_ledger.txt:1343` `/loot_export_vtt` -> `call_command: /export_vtt`
  (alias, nessuna action dopo): comportamento invariato salvo la riga di
  fallimento. Le altre occorrenze `command: /save_* | /fork_* | /export_*`
  nei moduli sono, a lettura del contesto, metadati CTA (bottoni suggeriti)
  e non action eseguite (grep su `command:|call_command:|route:` nei `.txt`).
  NON VERIFICATO: non ho controllato che nessun percorso dell'interprete
  esegua quei blocchi CTA.
- **Nessun rollback**: le mutazioni di stato fatte prima del verbo fallito
  restano.
- **Riga di fallimento in `output_log`**: diventa l'"ultimo output" che un
  `export` successivo persisterebbe se quel comando non rende prima un suo
  template. Nei moduli censiti ogni `export` e' preceduto da un
  `output_template`/`output` nello stesso comando, quindi oggi non accade.
- **Host**: l'eccezione interna non deve mai uscire dall'interprete. Un test
  di fetta 3 lo pinna.

### 5.2 Difetti trovati ma fuori scope (da accodare)

- **`/save_encounter` e `/load_encounter` non partono**: il param si chiama
  `name` e collide con il primo argomento di `Interpreter.run_command(self,
  name, ...)`. Riprodotto: `TypeError: run_command() got multiple values for
  argument 'name'`, sia con `run_command(..., name=...)` sia via
  `_dispatch_command("/save_encounter x")`. Fix candidato a parte: argomento
  positional-only (`def run_command(self, name, /, _depth=0, **params)`), con
  test RED che chiama `/save_encounter` per nome.
- **Export di `narrative_flow` mai eseguiti**: `/export_bible_md`,
  `/export_beats_csv`, `/export_story_md`, `/export_story_pdf` (`:432-470`)
  mettono `when:` ed `export:` nello stesso dict; `_dispatch` prende la prima
  chiave nota, `when`, che non ha `do` -> `export` non gira mai. Riprodotto:
  `/export_story_md` con QA pronto stampa "Export narrative_story.md pronto."
  e non scrive file. In piu' la forma dict di `export` (`format`/`filename`)
  non e' supportata e `csv` non e' in whitelist. Il contratto C non lo
  cattura: il verbo non viene mai invocato.
- **Successo stampato PRIMA del verbo**: `meta_doc.txt` `/export_doc` ("avviato"),
  `/export_doc_brew` ("pronto"), e le righe "pronto" di `narrative_flow`.
  Nessun contratto sull'esito puo' ritirare una riga gia' stampata. Inoltre
  `export` persiste l'ULTIMO output (ADR 010): in `/export_doc` e
  `/export_doc_brew` il file conterrebbe la riga di annuncio, non il
  documento (da lettura del codice, non eseguito). Correzione di authoring nei
  moduli, con rituale completo.
- **`guard_all` non blocca**: emette solo `guard_fail` (`:1297-1300`);
  `/export_build` esporta e stampa "pronto" anche a gate QA fallito (con
  formato valido). Stessa meccanica di C applicabile, ma e' una decisione
  diversa (gate QA, non esito di scrittura).
- **Successo senza alcun verbo**: `meta_doc.txt:435` `/doc_export` stampa
  "Manuale breve esportato." e non ha `export`; idem lo stub di
  `Taverna_NPC.txt` "(stub) Export generato". Fuori dalla portata di
  qualunque contratto sull'esito: e' authoring.
- **Eccezioni grezze in altri export** (non menzogne, ma crash): `/export_vtt`
  di `minmax_builder` solleva `TypeError` (`LenientUndefined` non
  serializzabile) a stato vuoto; `/export_encounter` solleva `ImportError`
  (`time` non in whitelist import) dall'helper `export_filename`.

### 5.3 Fuori scope per scelta

- `/save_npc`, `/save_hub` (Taverna_NPC): senza `action:` non c'e' verbo da
  far fallire. Prima vanno resi eseguibili (decisione separata).
- `load_session` / `list_session_keys` con chiave rifiutata: messaggio
  "non trovato" impreciso, non falso successo.
- `/save_character`: merge di stato, ADR 008.
- Messaggi di fallimento personalizzati per modulo.
- Rollback transazionale dello stato.

## 6. Non verificato

- La verifica completa del repo indicata in AGENTS.md non e' stata eseguita:
  eseguito solo `pytest tests/test_dsl_interpreter.py` (126 passed) e lo
  script di riproduzione.
- Nessun consumatore di `output_log`/`events` fuori dai test e dai tool e'
  stato trovato in `src/` (grep su import di `src.dsl`): l'effetto su un host
  futuro e' dedotto, non osservato.
- Il contenuto del file prodotto da `/export_doc` (riga di annuncio al posto
  del documento) e' dedotto dal codice di ADR 010, non eseguito.
- Stime di tempo: non misurate, marcate "stima"/"circa".
- Che i blocchi CTA (`command:` dentro `cta`/`ui_templates`) non vengano mai
  eseguiti dall'interprete: dedotto dal contesto YAML, non verificato.
- Che il kernel pieno dia zero referti alla fetta 6: atteso dal censimento,
  non eseguito.
- Il comportamento di ripristino di `runtime.current_state` (3.4 punto 8) e'
  una scelta di design: le righe citate sono verificate, l'effetto sui wizard
  reali (OnboardingTheme, KingdomTurn, MassCombat) non e' stato provato; oggi
  nessun nodo wizard dei moduli contiene `save_session` o `export` (grep:
  nessun `save_session` in Taverna_NPC).
