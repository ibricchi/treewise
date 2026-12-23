# Treewise

A simple shared-expense splitting website. Ledgers can still be opened by their
5-word id, while creating a ledger requires a user account. Data is stored as
plain JSON / JSON Lines files.

## Run

The project uses the existing virtualenv in `.env`:

```bash
.env/bin/python app.py
```

Then open `http://localhost:5000`. Environment variables:

- `PORT` — port to listen on (default `5000`)
- `HOST` — bind address (default `0.0.0.0`)
- `TREEWISE_DATA_DIR` — data directory (default `./data`)

## Docker

Build and run with a persistent volume for `/data`:

```bash
docker build -t treewise .
docker run -d --name treewise \
  -p 8000:8000 \
  -v treewise-data:/data \
  --restart unless-stopped \
  treewise
```

Open `http://localhost:8000`. On platforms like Railway, deploy the repo and
attach a volume mounted at `/data`; `PORT` is picked up automatically.

The container runs Gunicorn with one worker and four threads. Keep it to one
worker because the JSON storage layer uses an in-process lock. The app needs
outbound network access at startup to fetch the supported currency list, and
for currency conversions.

## Data layout

Each ledger is stored in its own UUID folder under `data/ledgers/` with a
friendly 5-word, dash-separated ID:

```text
data/
  .secret_key
  users.json           user accounts (hashed passwords and roles)
  ledgers/
    <uuid>/
      config.json        ledger ID, name, allowed currencies, people, password hash
      transactions.jsonl one expense or conversion event per line
```

Ordinary expenses go into `transactions.jsonl` as `"type": "expense"` records.
Converting currencies fetches a live rate table and appends a
`"type": "conversion"` record containing the rates used, so settlement always
replays deterministically.

## Accounts & Admin

On first run, visit `/#/setup` to create the first admin account. Admins can
open the **Admin** tab to create/edit/delete users and see a list of all
ledgers. Normal users can open **My ledgers** to see the ledgers they created.
Every ledger is recorded with its owner, and the old `/admin` address redirects
to the in-app admin page (`/#/admin`). Both lists include each ledger's id,
people, currencies, creation time, password status, plus **Clear password** and
**Delete** actions. All users have a **Settings** page to change their own
username and password.

## Mobile & PWA

The frontend is mobile-first, uses safe-area insets for notched phones, and
includes a web app manifest plus a network-first service worker so it can be
installed with **Add to Home Screen** on Android/iOS. Static assets are cached
for offline opening; API calls always go straight to the network.

## Features

- Landing page with **Open ledger** for everyone and **New ledger** for logged-in users (a **Log in** button takes its place when signed out).
- Optional ledger password protection (signed, HttpOnly session cookie).
- People, plus **joint users** with weighted members (for example 3:7). Joint
  users can pay or owe in transactions, while settlement is always calculated
  per individual.
- Expenses with payer, participants, and optional per-person share weights.
  Tap an existing expense to edit it; settlement updates automatically.
- Per-ledger allowed currency list configured in Settings; leaving it empty allows every currency (new ledgers start this way).
- Currency list loaded from `currencies.txt` at startup; conversion events use live rates from the free `open.er-api.com` service.
- Per-currency individual balances and suggested settlement transfers.
- UI translations in English, Spanish, and French toggled from the flag button; each language lives in `web/i18n/<code>.json` with its own flag emoji.

## Tests

```bash
.env/bin/python -m unittest discover -s tests -v
```
