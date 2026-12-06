# ADR 016 — Esito dei verbi che scrivono: il fallimento ferma il comando

Data: 2026-12-03
Stato: accettata (variante C ratificata dall'owner il 2026-12-01; codice
nelle fette 1-4: PR #579, #580, #581, #582)
Contesto: proposta `planning/2026-12-01-contratto-esito-save.md` (v2),
origine review Codex della PR #554 (giro 5): "il verbo e' onesto, il modulo
mente".
Emenda: ADR 009 (archivio sessione) e ADR 010 (verbo `export`).

## Contesto

I verbi che scrivono su porta (`save_session`, `export`) erano onesti:
quando rifiutavano, emettevano un evento e non scrivevano niente (ADR 009,
ADR 010: "evento + no-op del verbo"). Ma l'esito non fermava il comando: le
action successive giravano e il comando stampava la sua riga di successo
anche quando non aveva salvato niente. Esempio riprodotto:
`/save_build nome_build="../x"` stampava il successo con chiave rifiutata.

Censimento (proposta, sezione 2): 6 comandi con `save_session` e 9 con
`export`; in nessuno le action dopo il verbo fanno altro che stampare
l'esito.

## Decisione

Variante C della proposta: **un verbo che scrive su porta e fallisce
interrompe il comando** (fail-stop). Nessuna action successiva gira, quindi
nessuna riga di successo puo' uscire.

1. **Verbi coperti**: solo `save_session` ed `export`. I verbi che mutano
   stato (`set`, `append`, `update_dict`, ...) restano ADR 008: l'update
   parziale e' un merge che prosegue.
2. **Esiti**: `ok` oppure `fallito(motivo)`. Nessun esito parziale: il
   verbo scrive tutto o niente.
3. **Motivi** (insieme chiuso): `parametro_non_legato`, `chiave_non_valida`,
   `valore_non_serializzabile`, `formato_non_valido`, `nessun_output`,
   `errore_io`.
4. **Eventi**: quelli gia' esistenti restano invariati
   (`chiave_sessione_non_valida`, `valore_non_serializzabile`,
   `formato_export_non_valido`, `export_senza_output`, `update_parziale`).
   Si aggiungono `scrittura_fallita: {verbo, motivo, comando}` e
   `{errore_io: <chiave o formato>, dettaglio}`.
5. **Output**: una riga standard, "Salvataggio non riuscito (<motivo>)." per
   `save_session`, "Export non riuscito (<motivo>)." per `export`. Nessun
   dato utente oltre al motivo.
6. **Annidamento**: il fermo risale fino al punto d'ingresso. Un comando
   chiamato via `command:` / `call_command:` / `route:` che fallisce ferma
   anche il chiamante. I punti d'ingresso sono `run_command` piu' esterno e
   `run_input`; condividono un contatore di annidamento sull'istanza,
   rimesso a posto nel `finally`. `scrittura_fallita.comando` nomina il
   comando piu' esterno, non quello annidato che ha fallito: sotto
   `run_command` e' il comando digitato; sotto `run_input` e' il comando
   piu' esterno chiamato dal nodo oppure, se il verbo e' nelle action del
   nodo senza comando intermedio, lo stato (nodo wizard) di partenza.
   Ogni frame attraversato che ha action saltate emette il proprio
   `update_parziale` prima di risalire.
7. **Meccanica**: eccezione interna privata `_ScritturaFallita(verbo,
   motivo)`, sollevata dal verbo dopo il suo evento abituale e catturata
   solo ai punti d'ingresso. Non e' `DslAbort` (che segnala un difetto del
   modulo e risale all'host). Fuori da un punto d'ingresso il verbo resta
   evento + no-op: nessuna eccezione verso l'host, nessuna riga di
   fallimento e nessun evento `scrittura_fallita`, solo l'evento abituale
   del verbo.
8. **Stato corrente del wizard**: ogni punto d'ingresso fotografa
   `runtime.current_state` all'ingresso e, sul fermo, lo ripristina (con
   `pop` se era assente). Un input che fallisce una scrittura lascia il
   wizard dove l'utente lo aveva trovato e l'utente puo' riprovare con lo
   stesso input. In un nodo `end` il ritorno a `IDLE` non avviene: il
   wizard non si chiude su un salvataggio finale fallito.
9. **Prompt non ristampato**: dopo un fermo in `run_input` il prompt del
   nodo non viene ristampato; l'utente vede solo la riga di fallimento.
10. **Errori di I/O della porta**: `OSError` della porta (disco, permessi),
    store JSON illeggibile (`JSONDecodeError`, `UnicodeDecodeError`) e,
    per `export`, contenuto non codificabile in UTF-8
    (`UnicodeEncodeError`) diventano motivo `errore_io`. Le porte non
    lasciano file `.tmp` orfani quando la scrittura fallisce.

### Regola di authoring

Dopo un verbo che scrive, solo cio' che deve accadere SE ha scritto:
`output` / `output_template`. Ogni altra action dopo il verbo non girera'
quando il verbo fallisce. La verifica il gate statico
`Kernel.static_check()["dopo_scrittura"]` (fetta 6). Il gate risolve il
verbo come il runtime (prima chiave nota), segue la scrittura anche fuori dal
ramo che la contiene e ammette un contenitore (`if`, `when`, ...) che contiene
solo esiti. Segue anche le chiamate (`command:` / `route:` / `call_command:`,
emendamento 2026-12-03): una chiamata a un comando che scrive, anche per via
transitiva, conta come scrittura. Limiti: guarda solo i `commands` (non le
action dei nodi wizard, oggi nessuno scrive) e non risolve un nome di comando
scritto con un template (`{{ x }}`). Anche `output_template` puo' fallire
(template mancante -> `DslAbort`): il gate lo ammette comunque come esito.

## Comportamenti cambiati verso l'host

- **Comportamento rimosso**: prima un `OSError` della porta usciva grezzo
  da `run_command`, anche da un comando non annidato. Ora l'host non riceve
  l'eccezione: riceve la riga di fallimento e gli eventi `errore_io` e
  `scrittura_fallita`. Un host che contava su quell'eccezione deve leggere
  gli eventi.
- Uno store JSON corrotto prima finiva nel motivo
  `valore_non_serializzabile`, che accusa il valore; ora e' `errore_io`.

## Conseguenze

- Zero moduli toccati: il contratto chiude i 6 save e i 9 export censiti e
  ogni comando futuro.
- **Nessun rollback**: le mutazioni di stato fatte prima del verbo fallito
  restano. Unica eccezione: il ripristino di `runtime.current_state`
  (punto 8), che annulla anche un cambio di stato corrente fatto di
  proposito (da un `set` o da un nodo `end`) prima del verbo fallito nello
  stesso comando.
- Le action dopo il verbo fallito non girano neanche quando sarebbero
  innocue; oggi nessun comando censito ne ha.
- La riga di fallimento entra in `output_log`: diventa l'"ultimo output"
  che un `export` successivo persisterebbe se quel comando non rende prima
  un suo template (nei moduli censiti non accade).
- Messaggio di fallimento generico, non nella voce del modulo.

## Rinviati

- ~~Uno store annidato in modo patologico (`RecursionError` di `json.loads`)
  esce ancora grezzo (review della PR #586).~~ Chiuso il 2026-12-06:
  `JsonFilePort._leggi` lo tratta come store corrotto (`JSONDecodeError`),
  quindi errore_io come il JSON malformato. Si annulla con il revert del
  commit.
- ~~Il verbo `parse_json` ha lo stesso `RecursionError` su un input annidato
  in modo patologico.~~ Chiuso il 2026-12-06: lo store e `parse_json` usano
  lo stesso `store.loads`, che lo tratta come JSON malformato
  (`JSONDecodeError`, che oggi esce verso l'host come per ogni input
  malformato). Si annulla con il revert del commit.
- Difetti dei moduli trovati durante il censimento (proposta, sezione 5.2):
  restano accodati, il contratto non li corregge.

## Emendamento 2026-12-03: letture e dettaglio senza percorso

Chiude i due rinviati della review della PR #582.

- **Letture**: anche `load_session` e `list_session_keys` fermano il comando
  quando la porta da' un errore di I/O (stesse eccezioni del punto 10), con
  motivo `errore_io`. Censimento: tutti e 7 gli usi nei moduli hanno un ramo
  "nessun salvataggio" / "nessuna storia"; proseguire con `None` o `[]`
  stamperebbe quel falso esito su uno store illeggibile. Evento
  `lettura_fallita: {verbo, motivo, comando}` (non `scrittura_fallita`), riga
  "Lettura non riuscita (errore_io).". Fuori da un punto d'ingresso il verbo
  lega comunque `None` / `[]`. Gli altri casi (chiave non valida, prefisso
  non stringa) restano come prima: `None` / `[]` senza fermo. Il gate
  statico (`dopo_scrittura`) non riguarda le letture.
- **Comportamento rimosso verso l'host**: prima l'errore di I/O di una
  lettura usciva grezzo da `run_command`.
- **Store corrotto**: anche JSON valido che non e' un oggetto (`[]`,
  `null`) conta come store illeggibile (`errore_io`), in lettura e in
  scrittura. `JsonFilePort` non legge piu' il file nel costruttore: un store
  corrotto non fa fallire `Interpreter()`, emerge al primo verbo.
- **`dettaglio` di `errore_io`**: per un `OSError` e' `strerror` (es.
  "Permission denied"), senza il percorso del file; per gli altri errori resta
  `str(exc)`, che non contiene percorsi (al piu' un byte o un carattere
  del contenuto). Il bersaglio dell'evento e' troncato a 80 caratteri.
- **Come si annulla**: togliere i due `try` nei verbi di lettura e il ramo
  `_VERBI_LETTURA` in `_chiudi_fermo`; i test `test_load_store_corrotto_*`,
  `test_list_store_*` e `test_lettura_*` lo segnalano.

## Alternative scartate

- **A -- esito in scratch consultato dal modulo**: opt-in; un modulo che
  dimentica di consultarlo stampa ancora il falso successo.
- **B -- blocchi `on_ok` / `on_fail` sul verbo**: opt-in come A, e tocca
  tutti i moduli.
- **Riuso di `DslAbort`**: un nome non valido digitato dall'utente
  diventerebbe un'eccezione per l'host.
- **Rollback transazionale dello stato**: costo alto, nessun caso censito
  che lo richieda.

## Emendamento 2026-12-03: il gate segue le chiamate

Chiude il limite del gate statico sui comandi chiamati.

- **Regola**: per `dopo_scrittura` una chiamata `command:` / `route:` /
  `call_command:` a un comando che scrive (anche attraverso altre chiamate)
  conta come scrittura. Il referto nomina la chiamata, es.
  `/go: command /salva seguito da set`.
- **Risoluzione del bersaglio**: come il runtime. La spec segue lo stesso
  fallback di chiavi (`command` -> `route` -> `call_command`; `call_command`
  -> `command`), la testa si legge con `shlex` (virgolette tolte; quoting
  malformato: nessuna chiamata), poi nome esatto e primo token
  (`/salva <k>`). Un nome con template non si risolve: nessun referto.
- **Cicli e ordine**: chi scrive si calcola come punto fisso (si ripassa
  finche' nessun comando nuovo risulta scrivente). Il risultato non dipende
  dall'ordine dei comandi ne' dai cicli (review della PR #588).
- **Moduli reali**: nessun referto. Un solo comando chiama un comando che
  scrive (`/loot_export_vtt` -> `/export_vtt`) e dopo la chiamata non ha
  action.
- **Come si annulla**: togliere il ramo `_CHIAMATE` in
  `_action_dopo_scrittura`; i test `test_gate_segue_*`,
  `test_gate_scrittura_transitiva_*` e
  `test_gate_vede_le_chiamate_dei_moduli_reali` lo segnalano.
