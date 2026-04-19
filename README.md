# tg_session_checker

Bulk checker for Telegram accounts — both `.session` files (Telethon / Pyrogram) and Desktop `tdata` folders. Sorts them into buckets, writes a card per account and an overall summary.

## What it does

- `.session` — Telethon and Pyrogram, mixed together in one pile
- `tdata` — any Telegram Desktop folder, including 5.x (which breaks opentele out of the box, see below)
- collects from live accounts: user_id, username, phone, premium, Stars balance, gifts (with a detailed list — id, title, stars, slug, pinned/hidden/converted/refunded), dialogs count, how many chats you're admin in, whether 2FA is set, dc_id
- buckets: `valid`, `valid_prem`, `valid_gifts`, `invalid`, `errors`
- SOCKS5 / SOCKS4 / HTTP proxies, round-robin rotation
- `rich`-based TUI dashboard — progress, speed, ETA, bucket counters

## Install

Needs **Python 3.11 or 3.12**.

```
pip install -r requirements.txt
```

## Config

`.env` next to `main.py`:

```
TG_API_ID=12345
TG_API_HASH=abcdef...
```

Get the keys at https://my.telegram.org -> API development tools.

Proxies live in `proxies.txt`, one per line. Accepted formats:

```
host:port
host:port:user:pass
socks5://host:port:user:pass
http://host:port
```

`#` starts a comment, blank lines are fine.

## Input layout

```
input/
├── account_A.session           # a .session in the root is ok
├── whatever_folder/
│   └── sub.session             # found recursively
├── 12345678/
│   └── tdata/                  # tdata inside a named folder — this is the expected shape
│       ├── key_datas
│       ├── D877F783D5D3EF8C/
│       └── ...
└── another_account/tdata/
```

Account name = the folder that contains `tdata` (or `stem` of a `.session`). That name ends up in the report and in `results/<bucket>/`.

## Run

```
py -3.11 main.py
```

Defaults:
- `input/` — account sources
- `results/` — output
- `proxies.txt` — proxies
- `5` threads (Telegram throttles >5–10 per IP)

Useful flags:

```
py -3.11 main.py --threads 3 --move -v
```

- `--move` — move artifacts (tdata/session) into `results/` instead of copying
- `-v` — verbose logs
- `--input`, `--output`, `--proxies` — override paths

## Output

```
results/
├── valid/
│   ├── account_A/              # copy of tdata
│   ├── account_A.info.txt      # per-account card
│   └── ...
├── valid_prem/
├── valid_gifts/
├── invalid/
├── errors/
├── summary.txt                 # human-readable summary
├── summary.csv                 # for Excel / grep
└── summary.json                # the full thing, including the gift list
```

Example card:

```
name:       12345678
kind:       tdata
bucket:     valid_gifts
status:     ok
user_id:    987654321
username:   @somebody
phone:      +7999...
premium:    True
stars:      450
gifts:      3
gifts_list:
    1. 🎁 Plush Pepe UNIQUE #142 plushpepe-142 1000 stars -> 800 [pinned]
    2. 🌹 Heart limited 50 stars -> 40
    3. 🦄 UNIQUE #7 id=5783281234567890
dialogs:    142
admin_in:   4
2fa:        True
dc_id:      2
```

## About Telegram Desktop 5.x tdata

5.x added new `lskType` values to `map.bin` that `opentele 1.15.1` doesn't know about. On an unknown key (e.g. 25) `MapData.read()` blows up, `readMtpData()` never gets called, `Account.isLoaded` stays `False`, and the whole tdata ends up in `invalid` with `No account has been loaded`.

Fix lives in `src/checker.py` — a monkey-patch on `StorageAccount.readMapWith`: swallow the map parser failure (we don't need anything out of the map — it's drafts and settings) and call `readMtpData()` anyway. That one reads the MTP keys and flips `isLoaded` to `True`.

If you need to figure out why a specific tdata refuses to load — there's `diag_tdata.py` next to `main.py`:

```
py -3.11 diag_tdata.py input/12345678/tdata
```

It replaces `__loadFromTData` with a verbose version and prints exactly where parsing dies.

## Why banned / invalid

Readable `reason` values in the report:

- `not_authorized` — session exists but the account has been logged out
- `AuthKeyUnregisteredError` / `SessionRevokedError` — key killed from the other side
- `banned:...` — `UserDeactivatedBanError`, `PhoneNumberBannedError`, etc.
- `tdata_convert:...` — opentele couldn't parse the tdata (corrupted / passcode-protected)
- `connect:...` — network / proxy didn't make it
- `details:...` — we're authorized, but couldn't pull full info (Stars/Gifts/dialogs)

## What it does NOT do

- doesn't log in by phone number / doesn't enter 2FA — live sessions only. If a session asks for the password, it's still treated as alive and dropped into `valid`
- doesn't send messages
- doesn't terminate sessions on Telegram's side

## Troubleshooting

**"Need --api-id and --api-hash"** — `.env` isn't set up, or the variable names differ from `TG_API_ID` / `TG_API_HASH`.

**Duplicated panels in the terminal** — something is writing straight to stdout. Run with `--verbose` to see who, or redirect the log: `py -3.11 main.py 2> run.log`.

**`coroutine ignored GeneratorExit`** — Telethon's `_recv_loop` sometimes complains on a hard `disconnect()`. Doesn't affect results, silenced in `main.py` via `sys.unraisablehook`.

**All tdata goes to invalid with `No account has been loaded`** — opentele version < 1.15.1 or the patch didn't apply. Make sure `src/checker.py` has `_patch_opentele_for_desktop5` and that `_tdata_to_session` calls it first.
