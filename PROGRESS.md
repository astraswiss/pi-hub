# PROGRESS — pi-hub

## Cosa è fatto
- 2026-12-01: piano approvato; creati CLAUDE.md, PROGRESS.md, docs/SPEC_ORIGINALE.md.
  Lista comuni radar estesa a tutto l'Oberwallis (6 distretti, ~60 comuni).
- 2026-12-01: **Passo 1 — core FATTO** ✅ — scritto e provato da Mergim su Telegram (PC):
  avvio, /help, /ping + pulsante, avviso errori, estraneo bloccato, crashtest isolato,
  modulo spento non caricato. Tutto ok.
  - `git init` (branch `main`) + remote `origin`. Nessun commit ancora.
  - `core/`: config, logger, db, auth, notify, context, loader; `main.py`.
  - Filtro ALLOWED_ID a due livelli: "cancello" che blocca ogni update estraneo prima di
    tutti gli handler (anche quelli messi direttamente su `app`) + controllo in ogni handler.
    Bloccati anche i messaggi dell'utente giusto se scritti in un gruppo.
  - Loader: un modulo che fallisce in `register` non lascia nulla (comandi/pulsanti/job
    vengono aggiunti solo se `register` riesce); avviso all'avvio; comandi doppi rifiutati.
  - Extra rispetto alla spec: `ctx.callback_data(action, id)` (controlla i 64 byte);
    risposta "Comando sconosciuto" e "Pulsante non più attivo"; avvisi identici entro 5 min
    inviati una volta sola.
  - Moduli di prova: `demo` (/ping con pulsante, /demo_errore) e `crashtest` (spento).
  - `config.yaml` con system/radar già presenti ma `enabled: false`.
  - `.env.example`, `.gitignore`, `requirements.txt`, README provvisorio.
  - `tests/test_core.py`: 28 test verdi (`python -m pytest`).

- 2026-12-01: **Passo 2 — modulo system FATTO** ✅ (temperatura da verificare sul Pi).
  - Prova manuale sul PC: ok. La parte soglia/riavvio/ritorno è stata verificata da Claude
    con 3 riavvii veri e Telegram simulato (1 avviso, nessun doppione, 1 "tornato normale").
  - `modules/system/` (`/stato` + controllo ogni 5 min, primo controllo 15 s dopo l'avvio),
    acceso in `config.yaml`; dipendenza `psutil`.
  - Avviso solo al cambio di stato, salvato in `data/system.db`. Se l'avviso non parte
    (Telegram giù) lo stato non cambia e si riprova al controllo successivo.
  - Allarme solo se il valore **supera** la soglia (uguale = normale).
  - Corretto un commento in `core/context.py`: `run_repeating` senza `first` parte dopo un
    intervallo, non subito.
  - Test: 49 verdi. Su Windows la temperatura non è leggibile: si verifica sul Pi (passo 4).

## Branch attuale
- `main` — commit del core su GitHub (https://github.com/astraswiss/pi-hub.git).
  Passo 2 non ancora in commit.

## Prossimo passo
- Commit del passo 2 (quando Mergim lo chiede).
- Passo 3 — modulo radar (punti critici: IMAP, schema db, firma → valutare `/model opus`).

## Idee per dopo
- Controllare che l'email trovata non sia già nel db outreach di mirdita-agent (sent/stop).
- Backup automatico di `data/*.db`.
- system: margine di rientro (es. "tornato normale" solo 3 °C sotto la soglia), per evitare
  avvisi a ripetizione se il valore oscilla intorno al limite.
