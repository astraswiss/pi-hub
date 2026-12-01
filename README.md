# pi-hub

Servizio sempre acceso sul Raspberry Pi 5 con un bot Telegram privato e moduli plugin.
Architettura e regole: [CLAUDE.md](CLAUDE.md). Stato del lavoro: [PROGRESS.md](PROGRESS.md).

> README provvisorio (passo 1 — core). La guida completa per il Pi arriva al passo 4.

## Avvio in locale (per provare il core)

Serve Python 3.13+.

```bash
python -m venv venv
# Linux/Pi:  source venv/bin/activate      Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env      # poi compila TELEGRAM_TOKEN e ALLOWED_ID
python main.py
```

- `TELEGRAM_TOKEN`: da @BotFather. **Usa un bot che non sia già in uso altrove**: due
  programmi in long polling con lo stesso token si bloccano a vicenda (errore "Conflict").
- `ALLOWED_ID`: il tuo ID Telegram numerico (es. da @userinfobot).

Fermare: `Ctrl+C`.

## Test automatici

```bash
python -m pytest
```

## Moduli

Si accendono e spengono in `config.yaml` (`enabled: true/false`) + riavvio.
Come aggiungerne uno nuovo: vedi "Aggiungere un nuovo modulo" in CLAUDE.md.
