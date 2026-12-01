# Specifica originale (2026-12-01)

Testo originale così come è stato dato, senza modifiche. In fondo: risposte alle domande
successive. Dove questo file e CLAUDE.md non coincidono, vale CLAUDE.md.

---

Progetto: "pi-hub" — piattaforma modulare in Python 3.13 per il mio Raspberry Pi 5
(Raspberry Pi OS Lite 64-bit, Debian Trixie, utente "zerokater", sempre acceso).
Codice e commenti in inglese, messaggi Telegram in italiano.
Per ora costruiamo SOLO: core + modulo "system" + modulo "radar". In futuro
aggiungerò altri moduli (es. Google Ads, bot clip), quindi l'architettura deve
permettere di aggiungerli senza toccare quelli esistenti e senza mischiarli.

ARCHITETTURA
- Un solo servizio con UN bot Telegram (python-telegram-bot, long polling) e uno
  scheduler interno (job_queue) per i compiti programmati. Fuso orario Europe/Zurich.
- Moduli come plugin: ogni modulo sta in modules/<nome>/ ed espone register(app, ctx)
  che registra comandi, pulsanti (callback con prefisso del modulo, es.
  "radar:used:123") e job programmati.
- core/: config + .env, logger, SQLite (un database per modulo in data/<modulo>.db),
  controllo autorizzazione, notifica errori su Telegram. I moduli usano solo il core
  e NON si importano tra loro.
- config.yaml: elenco dei moduli attivi e loro impostazioni. Un modulo disattivato
  non viene caricato. Se un modulo fallisce all'avvio, viene loggato, mi avvisa su
  Telegram e gli altri continuano a funzionare.
- Il bot risponde SOLO al mio ID Telegram (ALLOWED_ID). Menu comandi
  (set_my_commands) e /help generati automaticamente dai moduli attivi.

MODULO 1: system
- /stato: temperatura CPU, uso CPU, RAM, disco, uptime del Raspberry.
- Job ogni 5 minuti: se la temperatura supera 75 °C o il disco supera il 90%, mi
  avvisa una volta (non a ogni controllo) e mi avvisa di nuovo quando torna normale.

MODULO 2: radar (Mirdita Reinigung, Naters — impresa di pulizie, mirdita.ch)
- Ogni giorno alle 07:30 trova UNA azienda nell'Oberwallis (Brig-Glis, Naters, Visp e
  dintorni, ~30 km; lista comuni in config.yaml) che potrebbe aver bisogno di pulizie
  di uffici/locali, e mi manda su Telegram una bozza di email da inviare A MANO.
  Il sistema non invia MAI email da solo.
- Fonte v1: FUSC/SHAB, nuove iscrizioni nel registro di commercio, Canton VS, tramite
  l'API pubblica di amtsblattportal.ch (verifica endpoint e parametri nella
  documentazione ufficiale). Ogni fonte è un sotto-modulo con interfaccia comune, per
  aggiungerne altre in futuro (es. domande di costruzione, annunci di lavoro).
- SQLite: aziende (uid, nome, sede, scopo, data, fonte, stato:
  nuova/proposta/usata/saltata). Mai riproporre la stessa azienda. Se oggi non ci sono
  candidate nuove, usa le migliori non ancora proposte.
- Claude API (modello claude-sonnet-5-5):
  1) sceglie la migliore del giorno per Mirdita, con motivazione di 1 riga;
  2) con lo strumento web_search cerca sito, email e persona di contatto — senza
     inventare: se non trova qualcosa, lo dice;
  3) scrive la bozza in tedesco (oggetto + testo), breve e personalizzata
     sull'azienda, nel tono di questo esempio reale:
     "Mein Name ist Mergim, ich führe die Mirdita Reinigung in Naters …"
     Sobrio, cortese, offerta condizionale, chiusura "Vielen Dank für Ihre Zeit."
     Niente toni da marketing né superlativi.
- Messaggio Telegram: azienda, sede, perché, contatti trovati, oggetto e testo.
  Pulsanti "✅ Usata" / "⏭ Salta" che aggiornano lo stato e modificano il messaggio.
- Comandi: /radar (esegue subito, per test), /storico (ultime 10 con stato).

REQUISITI
- Segreti in .env (TELEGRAM_TOKEN, ALLOWED_ID, ANTHROPIC_API_KEY), mai nel codice
  né su Git (.gitignore). Fornisci .env.example.
- venv in ./venv, requirements.txt.
- deploy/pi-hub.service per systemd (Restart=always, After=network-online.target).
- Timeout di rete generosi (30 s); se un'API non risponde, avvisami su Telegram invece
  di fallire in silenzio.
- README in italiano: installazione sul Pi partendo da git clone, come
  attivare/disattivare un modulo e come aggiungerne uno nuovo.
- Crea un file CLAUDE.md nella radice del repository con le regole dell'architettura:
  struttura a moduli, interfaccia register(app, ctx), un database per modulo, i moduli
  non si importano tra loro, segreti solo in .env, e la procedura per aggiungere un
  nuovo modulo senza modificare gli altri.

Prima di scrivere codice mostrami il piano (cartelle, interfaccia dei moduli, schema
del database) e aspetta il mio ok. Poi costruisci nell'ordine: core → system → radar,
fermandoti dopo ciascuno per farmelo provare.

---

## Risposte successive (stessa sessione)

1. **Formato delle email:** uguale a quelle del repo https://github.com/astraswiss/mirdita-agent
   (firma con foto, logo ecc.). La formattazione della firma deve restare identica a com'è ora.
2. **Giorni:** lunedì–venerdì. "Io confermo l'invio".
3. **Primo avvio:** caricare le iscrizioni degli ultimi 30 giorni → sì.
4. **Repository:** https://github.com/astraswiss/pi-hub.git
5. **Come arriva la mail:** scelta lasciata a Claude → bozza nella cartella Bozze di
   info@mirdita.ch via IMAP; l'utente la apre e preme Invia lui stesso.
