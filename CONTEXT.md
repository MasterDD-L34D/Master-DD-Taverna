# CONTEXT.md — Glossario del dominio

Solo vocabolario: niente dettagli di implementazione (quelli vivono nei
piani in `planning/` e negli ADR in `planning/decisions.md`).

## DSL dei moduli

- **Modulo**: file YAML in `src/modules/*.txt` che dichiara comandi, helper,
  template e dati di un dominio (build, taverna, encounter, …).
- **Comando**: unità eseguiva del DSL; dichiara i propri **params** e una
  lista di action (verbi).
- **Param dichiarato**: nome elencato in `params` del comando.
- **Param non legato**: param dichiarato ma assente nella chiamata del
  comando. Con la semantica merge (ADR 008) rende no-op il verbo mutante che
  lo legge: l'update è parziale e conserva lo stato esistente.
- **Update parziale**: esecuzione di un comando con uno o più params non
  legati; lo stato conserva i valori dei campi non passati. Segnalato
  dall'evento `update_parziale`.
- **Binding**: associazione tra params dichiarati e valori passati. I params
  non passati valgono `None` nelle condizioni (guardia), ma non vengono
  scritti nello stato.
- **Esito di scrittura**: risultato di un verbo che scrive su porta
  (`save_session`, `export`): `ok` oppure `fallito(motivo)`, con motivo da
  un insieme chiuso. Non esiste un esito parziale (ADR 016).
- **Fail-stop**: regola per cui un esito di scrittura fallito ferma il
  comando in corso, e anche i comandi che lo hanno chiamato: nessuna action
  successiva gira e al posto della riga di successo esce una riga di
  fallimento (ADR 016). Vale anche per una lettura (`load_session`,
  `list_session_keys`) con errore di I/O (emendamento di ADR 016).
