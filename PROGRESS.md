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

## Branch attuale
- `main` (locale, nessun commit; remote https://github.com/astraswiss/pi-hub.git)

## Prossimo passo
- Commit del core (quando Mergim lo chiede).
- Passo 2 — modulo system (/stato + job allarmi temperatura/disco).

## Idee per dopo
- Controllare che l'email trovata non sia già nel db outreach di mirdita-agent (sent/stop).
- Backup automatico di `data/*.db`.
