# pi-hub — CLAUDE.md

Specifica originale: [docs/SPEC_ORIGINALE.md](docs/SPEC_ORIGINALE.md). Dove non coincide, vale questo file.

## Prodotto
pi-hub è un servizio unico, sempre acceso sul Raspberry Pi 5 di casa, con un bot Telegram
privato (solo ALLOWED_ID) e compiti programmati. Ogni funzione è un **modulo plugin** isolato.
I primi due moduli: `system` (salute del Pi) e `radar` (ogni giorno feriale propone un'azienda
dell'Oberwallis a cui Mirdita Reinigung può offrire pulizie, con bozza email pronta).
**Principio guida:** moduli isolati che si aggiungono senza toccare gli altri; il sistema non
invia mai email da solo — l'invio lo fa sempre Mergim, a mano.

## Stack
- Raspberry Pi 5, Raspberry Pi OS Lite 64-bit (Debian Trixie), utente `zerokater`
- Python 3.13, venv in `./venv`, `requirements.txt`
- `python-telegram-bot[job-queue]` (long polling + job_queue), fuso `Europe/Zurich`
- SQLite con `sqlite3` della stdlib (nessun ORM), un file per modulo in `data/<modulo>.db`
- `httpx` (async) per HTTP, `anthropic` SDK (async), `imapclient` per IMAP, `psutil`, `PyYAML`, `python-dotenv`
- systemd: `deploy/pi-hub.service`
- Lingue: codice e commenti in **inglese**, messaggi Telegram in **italiano**, email in **tedesco**

## Architettura (regole fisse)

### Cartelle
```
pi-hub/
├── main.py                 # entry point: config → logger → loader → run_polling
├── config.yaml             # moduli attivi + impostazioni (MAI segreti)
├── .env / .env.example     # segreti (.env è in .gitignore)
├── requirements.txt  README.md  CLAUDE.md  PROGRESS.md  docs/
├── core/
│   ├── config.py           # carica .env + config.yaml
│   ├── logger.py           # logging su console (journald) + logs/pi-hub.log a rotazione
│   ├── db.py               # open_db(module_name) -> data/<module>.db
│   ├── auth.py             # filtro ALLOWED_ID per comandi e callback
│   ├── notify.py           # avvisi su Telegram (errori, API giù)
│   ├── context.py          # ModuleContext
│   └── loader.py           # importa i moduli attivi, isola i fallimenti
├── modules/
│   ├── system/  __init__.py · metrics.py
│   └── radar/   __init__.py · storage.py · ai.py · ui.py · mail.py · signature.py · assets/
│                sources/ base.py · shab.py
├── tests/
├── data/  logs/            # in .gitignore
└── deploy/pi-hub.service
```

### Interfaccia di un modulo
Ogni modulo è un package `modules/<name>/` il cui `__init__.py` espone:

```python
def register(app: Application, ctx: ModuleContext) -> None: ...
```

`ModuleContext` (creato dal core, uno per modulo):

| membro | cosa fa |
|---|---|
| `ctx.name` | nome del modulo (= nome cartella = chiave in config.yaml) |
| `ctx.settings` | dict della sezione del modulo in `config.yaml` |
| `ctx.db` | connessione SQLite a `data/<name>.db` (il modulo crea le sue tabelle) |
| `ctx.log` | logger `pi-hub.<name>` |
| `ctx.tz` | `ZoneInfo("Europe/Zurich")` |
| `ctx.secret(key)` | legge una variabile da `.env`; errore chiaro se manca |
| `ctx.notify(text)` | messaggio a ALLOWED_ID, prefissato col nome del modulo |
| `ctx.add_command(cmd, description, handler)` | comando protetto da ALLOWED_ID; finisce in `/help` e in `set_my_commands` |
| `ctx.add_callback(handler)` | riceve SOLO i callback `"<name>:..."` (protetti da ALLOWED_ID) |
| `ctx.run_daily(cb, time, days)` / `ctx.run_repeating(cb, interval)` | job programmati; un'eccezione viene loggata e notificata, non uccide nulla |

Regole:
1. I moduli registrano comandi, pulsanti e job **solo tramite `ctx`** (così autorizzazione,
   help e gestione errori sono automatici). `app` si usa solo per casi speciali, motivati.
2. **I moduli non si importano tra loro.** Possono importare solo `core` e librerie esterne.
3. **Un database per modulo** (`data/<name>.db`). Nessun modulo apre il db di un altro.
4. **Callback data** sempre `"<name>:<azione>:<id>"` (max 64 byte, limite Telegram).
5. **Segreti solo in `.env`**, mai nel codice, in config.yaml o su Git. Ogni nuovo segreto va
   aggiunto anche a `.env.example` (vuoto).
6. Comandi riservati al core: `/start`, `/help`. Un modulo non può riusarli.

### Loader
- Legge `modules:` in config.yaml; carica solo quelli con `enabled: true`.
- Per ciascuno: `importlib.import_module(f"modules.{name}")` + `register(app, ctx)` dentro
  try/except. Se fallisce: log con traceback + avviso Telegram dopo l'avvio; gli altri
  moduli partono comunque. Un modulo mezzo registrato viene scartato (handler rimossi).
- Dopo l'avvio: `set_my_commands` con i comandi raccolti + messaggio "pi-hub avviato:
  moduli attivi X, falliti Y".
- Error handler globale dell'Application → log + `notify`.

### config.yaml (forma)
```yaml
timezone: Europe/Zurich
modules:
  system:
    enabled: true
    check_interval_min: 5
    temp_max_c: 75
    disk_max_pct: 90
  radar:
    enabled: true
    run_time: "07:30"
    run_days: [mon, tue, wed, thu, fri]
    backfill_days: 30          # solo al primo avvio (db vuoto)
    candidates_per_pick: 20
    model: claude-sonnet-5-5
    imap_drafts_folder: Drafts # da verificare su Hostpoint (vedi Punti critici)
    # Tutto l'Oberwallis (decisione di Mergim: "più comuni possibili", non solo ~30 km).
    # Nomi da verificare con l'elenco ufficiale UST/BFS dei comuni VS quando si scrive
    # la fonte SHAB (eventuali fusioni recenti). Confronto senza maiuscole/accenti.
    communes:
      # Bezirk Brig
      [Brig-Glis, Naters, Ried-Brig, Termen, Eggerberg, Simplon, Zwischbergen,
      # Bezirk Visp
       Visp, Baltschieder, Lalden, Visperterminen, Zeneggen, Stalden, Staldenried, Eisten,
       Embd, Törbel, Grächen, St. Niklaus, Randa, Täsch, Zermatt,
       Saas-Fee, Saas-Grund, Saas-Almagell, Saas-Balen,
      # Bezirk Östlich Raron
       Bitsch, Mörel-Filet, Riederalp, Bettmeralp, Bister, Grengiols,
      # Bezirk Westlich Raron
       Raron, Ausserberg, Bürchen, Unterbäch, Eischoll, Niedergesteln, Steg-Hohtenn,
       Ferden, Kippel, Wiler (Lötschen), Blatten,
      # Bezirk Leuk
       Leuk, Gampel-Bratsch, Turtmann-Unterems, Agarn, Ergisch, Oberems, Guttet-Feschel,
       Albinen, Leukerbad, Inden, Salgesch, Varen,
      # Bezirk Goms
       Fiesch, Fieschertal, Lax, Ernen, Binn, Bellwald, Goms, Obergoms]
```

### Segreti (.env)
`TELEGRAM_TOKEN`, `ALLOWED_ID`, `ANTHROPIC_API_KEY`, `IMAP_HOST` (mail.hostpoint.ch),
`IMAP_PORT` (993), `IMAP_USERNAME` (info@mirdita.ch), `IMAP_PASSWORD`.
Nomi identici a mirdita-agent. **Nessuna credenziale SMTP: pi-hub non invia email.**

### Rete
- Timeout 30 s per tutte le chiamate HTTP/IMAP/Telegram.
- Eccezione: chiamate Claude con `web_search` → timeout 120 s (la ricerca dura più di 30 s).
- Se un'API non risponde: niente fallimento silenzioso → `ctx.notify("⚠️ ... non risponde")`.

### Aggiungere un nuovo modulo (senza toccare gli altri)
1. Crea `modules/<nome>/__init__.py` con `register(app, ctx)`.
2. Registra comandi/pulsanti/job solo via `ctx`; callback con prefisso `"<nome>:"`.
3. Tabelle nel suo `ctx.db` (`data/<nome>.db`), create con `CREATE TABLE IF NOT EXISTS`.
4. Aggiungi la sezione `<nome>:` con `enabled: true` in `config.yaml`.
5. Eventuali segreti in `.env` + `.env.example`; dipendenze in `requirements.txt`.
6. Riavvia il servizio (`sudo systemctl restart pi-hub`). `/help` e il menu si aggiornano da soli.
Disattivare un modulo = `enabled: false` + riavvio.

## Database (2 tabelle in tutto → niente DATABASE.md)

**data/system.db**
```sql
CREATE TABLE IF NOT EXISTS alert_state (
  key    TEXT PRIMARY KEY,         -- 'cpu_temp' | 'disk'
  active INTEGER NOT NULL DEFAULT 0, -- 1 = allarme in corso, già notificato
  since  TEXT                      -- ISO datetime di inizio allarme
);
```
Avviso solo al cambio di stato (0→1 "⚠️ ..." e 1→0 "✅ tornato normale"). Sopravvive ai riavvii.

**data/radar.db**
```sql
CREATE TABLE IF NOT EXISTS companies (
  uid            TEXT PRIMARY KEY,   -- CHE-xxx.xxx.xxx: impedisce i doppioni
  name           TEXT NOT NULL,
  seat           TEXT,               -- sede (comune)
  purpose        TEXT,               -- scopo dal registro
  registered_on  TEXT,               -- data pubblicazione SHAB (ISO)
  source         TEXT NOT NULL,      -- 'shab'
  source_ref     TEXT,               -- id pubblicazione
  status         TEXT NOT NULL DEFAULT 'new'
                 CHECK (status IN ('new','proposed','used','skipped')),
  reason         TEXT,               -- motivazione di 1 riga (Claude)
  website        TEXT,
  email          TEXT,
  contact_person TEXT,
  draft_subject  TEXT,
  draft_body     TEXT,               -- solo corpo; la firma si aggiunge alla creazione bozza
  tg_message_id  INTEGER,
  created_at     TEXT NOT NULL,
  proposed_at    TEXT,
  drafted_at     TEXT,               -- quando la bozza è stata messa in IMAP
  decided_at     TEXT
);
```
Stati mostrati su Telegram: new=nuova, proposed=proposta, used=usata, skipped=saltata.
Si propongono **solo** righe `status='new'` → un'azienda già proposta non torna mai.

## Modulo system
- `/stato`: temperatura CPU (`/sys/class/thermal/thermal_zone0/temp`), CPU %, RAM, disco `/`, uptime.
- Job ogni 5 min: soglie 75 °C e 90% disco, con `alert_state` (vedi sopra).

## Modulo radar
**Flusso giornaliero (lun–ven 07:30, e con `/radar`):**
1. **Fonti** (`sources/`): ogni fonte implementa l'interfaccia comune
   `class Source: name: str; async def fetch(since: date) -> list[Candidate]`.
   v1 = `shab.py`: nuove iscrizioni registro di commercio (HR01) Canton VS dall'API di
   amtsblattportal.ch — **endpoint e parametri da verificare nella documentazione ufficiale
   prima di scrivere il codice**. Si tengono solo le sedi in `communes`. Inserimento con
   `INSERT OR IGNORE` (uid). Al primo avvio: ultimi `backfill_days` giorni.
2. **Scelta** (Claude, senza strumenti): tra le ultime `candidates_per_pick` aziende `new`
   (anche di giorni precedenti) sceglie la più adatta a Mirdita + motivazione di 1 riga.
   Se non ce ne sono: messaggio "nessuna candidata oggi".
3. **Ricerca + bozza** (Claude con tool `web_search`, verificare nome/versione del tool
   con la skill claude-api): sito, email, persona di contatto — se non trovati, "nicht
   gefunden", mai inventati. Bozza in tedesco: oggetto + corpo.
4. **Telegram:** azienda, sede, perché, contatti, oggetto, testo. Pulsanti:
   `📝 Crea bozza` (`radar:draft:<uid>`), `✅ Usata` (`radar:used:<uid>`), `⏭ Salta` (`radar:skip:<uid>`).
   Usata/Salta aggiornano lo stato e modificano il messaggio (pulsanti rimossi, stato in fondo).
5. **Crea bozza:** costruisce la mail HTML+testo con firma e la salva via IMAP APPEND nella
   cartella Bozze di info@mirdita.ch con flag `\Draft`. Destinatario = email trovata (vuoto
   se non trovata). Mergim apre la bozza nella sua app di posta e preme Invia lui.

**Formato email — deve restare IDENTICO a mirdita-agent:**
- Copiare 1:1 da `astraswiss/mirdita-agent` (commit `5ab73b7`), `src/mirdita_agent/email/composer.py`:
  `signature_html`, `signature_text`, `body_to_html`, `build_html_body`, `build_text_body`,
  `strip_closing` e costanti (nome, telefono, sito, link recensioni Google), più gli asset
  `email/assets/signature_photo.jpg` e `signature_logo.png` (immagini incorporate via `cid:`,
  `multipart/related`, come in `smtp_client._build_message`, ma senza invio SMTP).
- Copiare anche `tests/test_composer.py` (confronto carattere per carattere con la firma di riferimento).
- Regole del testo (da `templates.py`, tipo "outreach"): prima persona, breve, niente
  marketing/superlativi, niente "Sehr geehrte Damen und Herren", niente elenchi, **nessuna
  formula di saluto e nessun nome alla fine** (li mette la firma), mai prezzi inventati.
  Ultima frase del corpo: "Vielen Dank für Ihre Zeit." Tenere la frase con cui l'azienda può
  dire che non vuole essere contattata.
- Tono di riferimento: il testo outreach di default di mirdita-agent
  ("Mein Name ist Mergim Berisha, ich führe Mirdita Reinigung in Naters. …").
- Dopo la generazione: `strip_closing()` sul corpo, come in mirdita-agent.

**Comandi:** `/radar` (esegue subito), `/storico` (ultime 10 con stato).

## Scope bloccato dell'MVP
1. core (config, logger, db, auth, notify, context, loader, main.py, /start, /help)
2. modulo system (/stato + job allarmi)
3. modulo radar (fonte SHAB, scelta+ricerca+bozza con Claude, Telegram con 3 pulsanti,
   bozza IMAP con firma identica, /radar, /storico)
4. File di supporto: `.env.example`, `.gitignore`, `requirements.txt`, `config.yaml`,
   `deploy/pi-hub.service` (Restart=always, After/Wants=network-online.target,
   User=zerokater, WorkingDirectory=/home/zerokater/pi-hub), README in italiano.

## Definizione di "fatto"
- **core:** con un modulo di prova: `/help` lista i suoi comandi; un ID diverso da ALLOWED_ID
  non riceve risposta (solo log); un modulo che lancia eccezione in `register` → avviso
  Telegram e gli altri funzionano; `enabled: false` → il modulo non è caricato.
- **system:** `/stato` mostra i 5 valori; abbassando la soglia in config arriva UN avviso e,
  rialzandola, UN "tornato normale"; nessun doppio avviso dopo un riavvio.
- **radar:** `/radar` porta un messaggio con azienda reale di un comune in lista; contatti
  non trovati scritti come non trovati; `📝 Crea bozza` fa apparire la mail nelle Bozze di
  info@mirdita.ch con firma visivamente identica a una mail di mirdita-agent (verifica a occhio
  su telefono e PC + `test_composer.py` verde); Usata/Salta aggiornano stato e messaggio;
  la stessa azienda non viene riproposta; job lun–ven 07:30 parte da solo; API giù → avviso.
- **deploy:** installazione da `git clone` seguendo il README su Pi pulito; il servizio
  riparte da solo dopo `sudo reboot`.

## Ordine di lavoro
1. core → **stop, Mergim prova**
2. system → **stop, Mergim prova**
3. radar → **stop, Mergim prova**
4. deploy sul Pi + README completo

## Fuori scope (ora)
- Invio di email (SMTP) di qualsiasi tipo
- Altre fonti radar (domande di costruzione, annunci di lavoro)
- Moduli Google Ads, bot clip
- Web UI / dashboard, multi-utente
- Sincronizzazione con il database outreach di mirdita-agent

## Punti critici (→ Opus / attenzione extra)
- `core/auth.py` e loader: nessun handler deve sfuggire al filtro ALLOWED_ID.
- Schema dei db e regola "mai riproporre".
- Accesso IMAP alla casella reale info@mirdita.ch: solo APPEND nella cartella Bozze, mai
  cancellare/spostare/leggere altro. Verificare il nome reale della cartella Bozze su Hostpoint
  (LIST con flag SPECIAL-USE `\Drafts`) prima del primo uso.
- Firma email: deve essere byte-per-byte quella di mirdita-agent.
- Prompt Claude: niente dati inventati (contatti), niente prezzi.

## Decisioni già prese
- Un solo processo, un solo bot, long polling (niente webhook).
- Plugin = package in `modules/`, attivati da config.yaml; interfaccia `register(app, ctx)`.
- SQLite stdlib, un file per modulo; niente ORM, niente migrazioni complesse (`CREATE TABLE IF NOT EXISTS`).
- Email: bozza IMAP nella casella dell'utente, mai invio automatico. Nessuna credenziale SMTP.
- Firma e regole del testo copiate da mirdita-agent (non importate: pi-hub non dipende da quel repo).
- Radar: due chiamate Claude (scelta senza tool, poi ricerca+bozza con web_search), modello `claude-sonnet-5-5`.
- Radar gira lun–ven 07:30; backfill 30 giorni al primo avvio.
- Repository: https://github.com/astraswiss/pi-hub.git

## Roadmap dopo l'MVP
- Fase 2: altre fonti radar (domande di costruzione, annunci di lavoro) come nuovi file in `sources/`.
- Fase 3: modulo Google Ads.
- Fase 4: modulo bot clip.

### Idee per dopo
- Controllare che l'email trovata non sia già nel db outreach di mirdita-agent (stato sent/stop) prima di proporla.
- Backup automatico di `data/*.db`.

## Regole di lavoro
- Costruire solo la fase attuale dell'"Ordine di lavoro"; fermarsi alla fine di ogni passo.
- Idee nuove → "Idee per dopo" in PROGRESS.md, non costruirle.
- A fine task aggiornare PROGRESS.md.
- Commit/push solo su richiesta di Mergim.
