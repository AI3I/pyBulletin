# pyBulletin

A packet radio BBS written in Python. Supports Telnet access, AX.25/KISS TNC transport, FBB ASCII store-and-forward exchange, and a web-based sysop console.

---

## Features

- **FBB-compatible command set** — full L/S/R/K family plus RA, RP, LS, LD, LN, LR, LW, NB, NH, MV, ED, NS, ME, BB, WS, DT, X, and more
- **Telnet access** — multi-client asyncio server, configurable idle timeout and rate limits
- **AX.25 / KISS transport** — modulo-8 windowed I-frame connections over serial or TCP KISS TNC (Dire Wolf, soundmodem)
- **FBB ASCII forwarding** — outbound and inbound message exchange with BID duplicate checks and per-neighbor delivery tracking
- **White Pages (WP)** — distributed callbook with NB/NH/NL/NQ/NZ profile commands and WPS search
- **SQLite store** — single-file database with versioned schema migrations, WAL mode, and configurable retention
- **Web sysop console** — SYSOP login dashboard for message management, user admin, and live session monitoring
- **Public web interface** — optional read-only message board (disabled by default)
- **Access control** — per-user privilege levels (user/sysop), per-IP rate limiting, optional login passwords

---

## Requirements

- Python 3.10+
- No mandatory third-party dependencies (pure stdlib + optional `pyserial-asyncio` for hardware TNC)

---

## Installation

```bash
git clone https://github.com/AI3I/pyBulletin.git
cd pyBulletin
python -m pip install -e .
```

For hardware TNC support:

```bash
python -m pip install -e ".[tnc]"
```

For native Bell 202 soundcard support:

```bash
python -m pip install -e ".[audio]"
```

---

## Deployment (Linux / systemd)

The `deploy/` directory contains scripts for a production install on any systemd-based Linux distribution (Debian, Ubuntu, Fedora, Raspberry Pi OS, etc.).

```bash
# Install (run as root)
sudo bash deploy/install.sh

# Upgrade to a newer version
git pull --ff-only
sudo bash deploy/upgrade.sh

# Remove completely
sudo bash deploy/uninstall.sh
```

`install.sh` will:
- Create a dedicated `pybulletin` system user and group
- Install the application tree into `/home/pybulletin/pyBulletin`
- Install and enable systemd units:
  - `pybulletin.service` — core BBS service (Telnet + RF + forwarding)
  - `pybulletinweb.service` — web UI and sysop console
  - built-in core scheduler — scheduled TCP and AX.25 forwarding
  - `pybulletin-retention.service` / `.timer` — nightly message cleanup
- Drop a starter config at `/home/pybulletin/pyBulletin/config/pybulletin.toml`

### Upgrade path

For an existing install, update the checkout and run the upgrade helper:

```bash
cd /path/to/pyBulletin
git pull --ff-only
sudo bash deploy/upgrade.sh
sudo bash deploy/doctor.sh
```

`upgrade.sh` backs up the installed config under
`/home/pybulletin/pyBulletin/config/backups/`, syncs the application tree,
refreshes systemd/fail2ban/logrotate files, and restarts both services. It
disables the legacy `pybulletin-forward.timer` because the core service runs
the forwarding scheduler. It also migrates the old hyphenated web unit name:
`pybulletin-web.service` is
disabled and removed, and the active web unit is `pybulletinweb.service`.

After upgrading, check:

```bash
systemctl status pybulletin.service
systemctl status pybulletinweb.service
curl -fsS http://127.0.0.1:8080/api/health
```

### Additional deploy scripts

| Script | Purpose |
|--------|---------|
| `deploy/strings.sh` | Push `strings.toml` only — hot-reloads in about 30 seconds, no restart needed |
| `deploy/setup-nginx.sh` | Configure nginx as a reverse proxy for `pybulletinweb.service` (`/` and `/sysop`) |
| `deploy/doctor.sh` | Diagnose common configuration and permission problems |
| `deploy/migrate.sh` | Import LinFBB/FBB data into pyBulletin |
| `deploy/repair.sh` | Reapply packages, files, units, fail2ban/logrotate, config defaults, and service startup |
| `deploy/fail2ban/` | fail2ban filters and jails for core and web authentication failures |
| `deploy/logrotate/` | logrotate config for `/var/log/pybulletin/` |
| `deploy/udev/` | udev rules for C-Media CM108/CM119 HID GPIO access |

See [Helper Scripts](docs/helper-scripts.md) for the full deploy, maintenance,
CLI diagnostic, and environment override reference.

See [Release Readiness](docs/release-readiness.md) for the current ship/field
validation split.

### Helper scripts

| Script | Purpose |
|--------|---------|
| `scripts/bootstrap_sysop.py` | Create the initial sysop account |
| `scripts/backup.py` | Hot backup of the SQLite database |
| `scripts/cleanup_retention.py` | Manually trigger message retention cleanup |
| `scripts/migrate_fbb.py` | Import messages from a LinFBB message directory |

---

## Quick Start

```bash
# Copy the example config and edit for your node
cp config/pybulletin.toml config/pybulletin.local.toml
$EDITOR config/pybulletin.local.toml

# Run
pybulletin --config config/pybulletin.local.toml

# Or point at the default location
pybulletin
```

The BBS listens on:

| Service | Default | Config key |
|---------|---------|-----------|
| Telnet | `0.0.0.0:6300` | `[telnet] host / port` |
| Sysop web console | `127.0.0.1:8080` | `[web] host / port` |
| FBB inbound forward | `0.0.0.0:6301` | `[forward] listen_host / listen_port` |
| Public web (opt.) | same as web service, `/` | `[public_web] enabled` |

---

## Web Interfaces

pyBulletin ships two browser-based interfaces served by `pybulletinweb.service`.

Operationally, `pybulletinweb.service` is just the web/API process. Manage it
with normal systemd commands:

```bash
systemctl status pybulletinweb.service
journalctl -u pybulletinweb.service -n 100 --no-pager
systemctl restart pybulletinweb.service
```

It listens on `[web] host / port`, which defaults to `127.0.0.1:8080`. The
public BBS UI is served at `/` when `[public_web] enabled = true`, and the sysop
console is always served at `/sysop`. For remote browser access, keep the
service bound to loopback and proxy it with nginx:

```bash
sudo bash deploy/setup-nginx.sh --domain bbs.example.net --email admin@example.net
```

For operator-only or private-admin deployments, the nginx helper can also add
IP allowlists or HTTP basic auth around `/sysop`, `/api/`, and `/ws`:

```bash
sudo bash deploy/setup-nginx.sh \
  --domain bbs.example.net \
  --email admin@example.net \
  --admin-allow 192.0.2.0/24
```

### Sysop Console (`/sysop`)

A password-authenticated single-page application for node operators. Accessible at `http://127.0.0.1:8080/sysop` by default (bind to loopback and proxy via nginx for external access).

The sysop console login form expects a callsign and password. On a packaged
install, `deploy/install.sh` creates the initial `SYSOP` account and prints the
generated password. It also saves the same bootstrap note at:

```bash
/root/pybulletin-initial-sysop.txt
```

To view it later on the node:

```bash
sudo cat /root/pybulletin-initial-sysop.txt
```

After login, change the password from the sysop console. The browser receives a
temporary session token from `/api/auth/login`; operators do not need to create
or paste a token manually.

**Capabilities:**
- Message browser — read, hold, release, kill, search across all traffic
- User management — list users, set privilege (user/sysop), reset passwords, delete accounts
- White Pages — look up and edit WP entries
- Neighbor management — view configured forward neighbors and runtime stats
- Services — view core/web status and forwarding errors; change public UI, forwarding, beacons, PACTOR, and radio mode after re-entering the SYSOP password
- Node config — edit node presentation fields; the core restarts to use saved values
- Statistics dashboard — message counts, connected sessions, forwarding history
- Live session monitor — see who is connected and on which transport

In **Messages**, use **Hold** on a new or read message to keep it out of
forwarding while the SYSOP reviews it. **View held** shows those messages;
**Release** returns one to the new-message queue. An empty held view means
there are no messages waiting for review.

API authentication uses the temporary session token returned by
`/api/auth/login`. Browser requests handle this automatically after the sysop
logs in. API clients should send it as `Authorization: Bearer <token>`; every
request to `/api/*` except `/api/health` requires an authenticated session.

### Public BBS (`/`)

An optional read-only message board for non-amateur visitors. Disabled by default; enable in `[public_web]`.

**Shows:**
- Bulletin and NTS message listings
- Individual message view
- White Pages search

Enable with:

```toml
[public_web]
enabled = true
```

Proxy `[web]` through nginx (or any reverse proxy) for public internet access.
The public UI is `/`; the sysop console is `/sysop`. Personal mail is never
exposed through the public interface.

### REST API

Both interfaces are backed by a JSON REST API:

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Node health (unauthenticated) |
| `POST` | `/api/auth/login` | Obtain session token |
| `GET` | `/api/messages` | List messages |
| `GET` | `/api/messages/{id}` | Read message |
| `POST` | `/api/messages` | Send message |
| `DELETE` | `/api/messages/{id}` | Kill message |
| `POST` | `/api/messages/{id}/hold` | Hold message |
| `POST` | `/api/messages/{id}/release` | Release held message |
| `GET` | `/api/users` | List users |
| `POST` | `/api/users` | Create user |
| `POST` | `/api/users/{call}/privilege` | Set privilege |
| `POST` | `/api/users/{call}/password` | Reset password |
| `DELETE` | `/api/users/{call}` | Delete user |
| `GET` | `/api/neighbors` | List forward neighbors |
| `GET` | `/api/stats` | Extended node statistics |
| `GET` | `/api/wp` | White Pages lookup |
| `GET/POST` | `/api/config` | Read / update node config |

---

## Configuration

`config/pybulletin.toml` is the main config file. Key sections:

### `[node]`

```toml
[node]
node_call    = "AI3I-1"
owner_name   = "Your Name"
qth          = "FN20"
motd         = "Welcome to AI3I"
hierarchy    = ["WW", "NA", "US", "US-PA"]   # bulletin routing hierarchy
```

### `[telnet]`

```toml
[telnet]
host                 = "0.0.0.0"
port                 = 6300
max_clients          = 50
idle_timeout_seconds = 1800
```

### `[kiss]`

Serial TNC:

```toml
[kiss]
transport = "kiss_serial"
device = "/dev/ttyUSB0"
baud   = 9600
paclen = 236
```

TCP KISS (Dire Wolf, soundmodem):

```toml
[kiss]
transport = "kiss_tcp"
tcp_host = "127.0.0.1"
tcp_port = 8001
default_port = 0
```

### `[afsk]`

Direct Bell 202 AFSK modem path for USB soundcard-style interfaces.

```toml
[afsk]
input_device  = ""
output_device = ""
sample_rate   = 48000
port          = 0
mark_hz       = 1200
space_hz      = 2200
baud          = 1200
ptt_device    = ""   # e.g. "serial_rts:/dev/ttyUSB0"
dcd_enabled   = true
```

Select it with `transport = "afsk"` in `[kiss]`.

For multi-channel Dire Wolf setups, `[kiss].default_port` is the logical KISS
channel used for local-originated UI frames. Incoming connected sessions reply
on the channel where the remote station was heard. For native AFSK,
`[afsk].port` labels the single soundcard channel in heard-station and router
state.

Current status:
- RX and TX Bell 202 audio paths are implemented for mono 16-bit soundcard I/O via `sounddevice`
- HDLC / AX.25 frame extraction and Bell 202 waveform generation are implemented in-tree
- PTT currently supports no-op operation or serial RTS keying via `ptt_device = "serial_rts:/dev/ttyUSB0"`
- PTT also supports BCM GPIO selectors like `gpio:23` and gpiochip selectors like `gpiochip:/dev/gpiochip0:24`
- PTT also supports CM108/CM119 HID GPIO selectors like `cm108:/dev/hidraw0:3`
- DCD and more robust carrier/symbol recovery are still under development

Common interface patterns:
- Kits4Hams SHARI Pi3V and similar Pi-mounted radio nodes: start with Dire Wolf as a TCP KISS modem, then use native `afsk` only for direct modem validation
- DINAH, PAUL, Masters RA/DRA, URI/RIM, and modified CM108/CM119 fobs: start with Dire Wolf, then native `afsk` with `cm108:/dev/hidrawN:<pin>` where HID GPIO PTT is exposed
- DigiRig Mobile and similar USB audio/serial interfaces: start with Dire Wolf, then native `afsk` with VOX, `serial_rts:/dev/ttyUSB0`, or external PTT as appropriate
- SHARI native `afsk`: soundcard I/O plus `gpio:<bcm_pin>` or `gpiochip:/dev/gpiochip0:<line>` if PTT is wired to GPIO
- Masters Communications, DMK URI/RIM, and many CM108/119-based USB interfaces: soundcard I/O plus `cm108:/dev/hidrawN:<gpio_pin>`
- modified generic CM108/CM119 USB fobs belong in that same CM108/119 `hidraw` bucket
- Kits4Hams `DINAH` and `PAUL`: scope these with the CM108/CM119 USB-interface family, not the SHARI embedded-radio family
- Kits4Hams `BRIAN`: scope this with integrated radio/interface boards like SHARI, not with the CM108/119 interface family
- SignaLink-class USB interfaces: soundcard I/O plus VOX, no-op PTT, or `serial_rts:/dev/ttyUSB0` when a serial control port is available
- AllStar ARI / URI / RIM style interfaces: soundcard I/O plus whichever PTT path the interface exposes, typically CM108 HID, GPIO, or serial RTS

Full hardware matrix and setup notes:
- [Hardware Guide](docs/hardware.md)
- [External Radio Interface Families](docs/hardware/external-interface-families.md)
- [Raspberry Pi 3B+ + SHARI Pi3V + Dire Wolf](docs/hardware/direwolf-shari-pi.md)

Examples:

```toml
[kiss]
transport = "afsk"

[afsk]
input_device  = "hw:1,0"
output_device = "hw:1,0"
sample_rate   = 48000
mark_hz       = 1200
space_hz      = 2200
baud          = 1200

# C-Media CM108/119 GPIO 3 on /dev/hidraw0
ptt_device    = "cm108:/dev/hidraw0:3"

# Raspberry Pi BCM GPIO 23
# ptt_device  = "gpio:23"

# USB serial RTS
# ptt_device  = "serial_rts:/dev/ttyUSB0"
```

Diagnostics:

```bash
pybulletin --config config/pybulletin.local.toml doctor-afsk
pybulletin --config config/pybulletin.local.toml doctor-rf
pybulletin --config config/pybulletin.local.toml doctor-pactor
pybulletin --config config/pybulletin.local.toml validate-config
pybulletin --config config/pybulletin.local.toml test-ptt --duration 0.5
```

Deployment notes:
- `deploy/install.sh` now adds the service user to the `audio` group for USB soundcard and `hidraw` access
- `deploy/install.sh` installs a C-Media udev rule so CM108/CM119 `hidraw` devices are group-writable by `audio`
- `deploy/doctor.sh` reports the selected AX.25 transport plus AFSK audio/PTT setup status

### `[forward]`

```toml
[forward]
enabled      = true
listen_port  = 6301

[[forward.neighbor]]
call       = "AI3I-1"
address    = "w1bbs.example.net:6301"
protocol   = "b0"
schedule   = "0 0,2,4 * * *" # overnight, every two hours
schedule_timezone = "America/New_York"
reverse_poll_hours = 0 # 0 = skip scheduled connects when no mail is queued
categories = ["WW", "USA.NA"] # matching @ address areas; WW catches all
enabled    = true
```

### `[retention]`

```toml
[retention]
personal_mail_days = 30
bulletin_days      = 14
nts_days           = 7
killed_days        = 1
```

### `[pactor]`

```toml
[pactor]
enabled = false
device  = "/dev/ttyUSB1"
baud    = 115200
paclen  = 250
```

PACTOR support targets SCS PTC / Dragon HOST-mode modems. HOST frame
encode/decode and serial reconnect plumbing are implemented; full BBS session
bridging still requires validation against physical SCS hardware.

### `[web]` — Sysop console

```toml
[web]
host        = "127.0.0.1"
port        = 8080
```

The sysop console uses normal user credentials. The initial `SYSOP` password is
generated by `deploy/install.sh` and written to
`/root/pybulletin-initial-sysop.txt`.

### `[public_web]` — Public message board

```toml
[public_web]
enabled = true
```

The current web service serves the public UI and sysop console from `[web]`.
The legacy `host` and `port` keys may be present in config files but are not a
separate systemd service or listener.

---

## Command Reference

### Reading

| Command | Description |
|---------|-------------|
| `L` / `LA` | List messages since your message base |
| `LL [n]` | List last *n* messages (default 20) |
| `LM` / `LP` | List your personal mail |
| `LB [cat]` | List bulletins (optionally filtered by category) |
| `LT` | List NTS traffic |
| `LH` | List held messages |
| `LK` | List killed messages |
| `LF` | List forwarded messages |
| `LY` | List read messages |
| `LW` | List worldwide (WW) bulletins |
| `LN` | List messages new since last login |
| `LR [n]` | List last *n* messages in reverse order |
| `LS <text>` | Search by subject, To:, or From: |
| `LD <date>` | List messages since date (MMDD, YYMMDD, or YYYYMMDD) |
| `L> n` | List from message number *n* |
| `R n [n …]` | Read message(s) |
| `RA` | Read all new personal mail sequentially |
| `N` | Show new message summary; advance message base |

### Sending

| Command | Description |
|---------|-------------|
| `S [call[,call...]]` / `SP` | Send private mail to up to 10 recipients |
| `SB [cat]` | Send bulletin |
| `ST [call]` / `SN [call]` | Send NTS traffic |
| `SC n call[@bbs]` | Copy message to another recipient |
| `RP n` | Reply to message *n* (pre-fills To: and Re: subject) |

End a message with `/EX` or `Ctrl-Z`. Abort with `/AB`.
For multiple recipients, `S W1AAA,K9BBB@W3BBS` composes the text once and
stores a separate message and BID for each recipient. The optional `At BBS`
prompt supplies a route for recipients without their own `@BBS` suffix.

### Message Management

| Command | Description |
|---------|-------------|
| `K n [n …]` / `D` / `RM` | Kill (delete) message(s) you own |
| `K> call` / `K< call` / `K@ bbs` | Kill all to / from / at a callsign |
| `KM` | Kill all your personal mail |

### Profile / Options

| Command | Description |
|---------|-------------|
| `NH [name]` | Set display name |
| `NL [grid]` | Set Maidenhead locator (e.g. `FN20`) |
| `NQ [city]` | Set city / QTH description |
| `NZ [zip]` | Set ZIP / postal code |
| `NB [call]` | Set home BBS callsign |
| `O` | Show current options |
| `O LINES n` | Set pager line count (0 = off) |
| `O COLS n` | Set terminal column width |
| `O EXPERT ON\|OFF` | Toggle expert mode (short `>` or `#` prompt) |
| `O PW` | Change password |
| `X` | Toggle expert mode (shorthand) |

### Info / Status

| Command | Description |
|---------|-------------|
| `I [call]` / `P [call]` | Node info or White Pages lookup |
| `WS <name>` | Search White Pages by name or partial callsign |
| `W` | Show connected sessions |
| `ME` | Show your callsign, privilege, and profile |
| `DT` | Current UTC date and time |
| `NS` | Node statistics |
| `BB` | List configured neighbor nodes |
| `H` / `?` | Help (`??` for full, `?X` for command detail) |
| `V` | Version info |
| `G` / `GB` / `GE` / `Q` | Disconnect |

### Sysop Commands

| Command | Description |
|---------|-------------|
| `SH n [n …]` / `MH` | Hold message(s) |
| `SR n [n …]` / `MR` | Release held message(s) |
| `ED n` | Interactively edit subject and body of message *n* |
| `MV n call[@bbs]` | Reassign message to a different recipient / BBS |
| `F [neighbor]` | Trigger outbound forward (all neighbors or one) |
| `U [search]` | List users |

---

## Forwarding

pyBulletin supports both **outbound** (caller) and **inbound** (called) FBB ASCII
and compressed B0 forwarding sessions. Set `protocol = "b0"` for LinBPQ's
compressed FBB exchange. Existing `protocol = "b1"` or `"b2"` settings load
for upgrades but use ASCII until those modes have been verified.
For a Kantronics KPC PBBS that advertises `HM$`, use `protocol = "w0rli"`.
Its classic text exchange is separate from FBB; see the
[KPC-9612 lab record](docs/kantronics-forwarding.md) for the no-radio test
and remaining RF validation.

**Outbound** connects are triggered by the cron schedule defined per neighbor,
or manually with the `F` command. New neighbors default to midnight, 2 a.m.,
and 4 a.m. in `America/New_York`; set `schedule_timezone` to another IANA
timezone if needed. Existing schedules without a timezone remain UTC.
Invalid schedules do not initiate connections.
Scheduled connects run only when mail is queued for the neighbor. Set
`reverse_poll_hours` to a value from 1 to 168 to also check a neighbor for
incoming mail at that interval when no outbound mail is pending. The default
is `0`, which disables empty polls. Manual **Connect RF** and `F` always
initiate a session. The SYSOP message reader previews the matching route and
delivery state for each neighbor.
The SYSOP neighbor list also has a **Connect RF** action for neighbors whose
address is an AX.25 callsign. The web service sends that request to the core
service, which owns the KISS link and AX.25 router. Restart the core service
after changing neighbor settings outside the web console; web changes restart it automatically.

Outbound selection uses the message's `@` address. A private message or NTS
message takes the most specific matching neighbor route; a bulletin addressed
to a named BBS also takes one route. Area bulletins go to every matching
neighbor. `categories` contains complete hierarchical `@` suffixes such as
`USA.NA`; `WW` is the catch-all. Already visited neighbors are skipped.

**Inbound** connections are accepted on `[forward] listen_port` (default 6301). The remote node must use an FBB SID handshake and match an enabled neighbor by callsign or configured `inbound_host` source IP.

### Interoperability targets

The table below describes protocol compatibility. The local LinBPQ TCP lab has
exchanged compressed B0 mail in both directions. RF and LinFBB still need the
[BPQ/RF validation checklist](docs/forwarding-validation.md).
To rerun the isolated LinBPQ exchange and interrupted-transfer check, use
`bash scripts/linbpq_lab.sh setup` followed by `bash scripts/linbpq_lab.sh check`.

| Software | Protocol |
|----------|----------|
| LinFBB (F6FBB) | FBB ASCII; live validation pending |
| BPQ32 / LinBPQ (G8BPQ) | FBB compressed B0; LinBPQ TCP lab validated |
| Kantronics KPC-9612 PBBS | W0RLI/HM$; internal PBBS dialogue captured, RF pending |
| AEA PK-232MBX MailDrop | W0RLI/WA7MBL-style; compatibility untested |
| JNOS | FBB ASCII; live validation pending |

---

## AX.25 / KISS

With a KISS TNC configured, pyBulletin accepts direct AX.25 connections in addition to Telnet. The node callsign (`node_call`) is used as the destination address. Digipeater paths are not required but are supported.

Tested with:
- **Dire Wolf** (software TNC) via TCP KISS
- **Kantronics KPC-3** and **KPC-9612** via serial KISS
- **soundmodem** via TCP KISS

pyBulletin’s AX.25 paths are userspace KISS or userspace AFSK paths. They do
not require Linux kernel `AF_AX25`, `mkiss`, or `kissattach`; this keeps RF
operation viable as in-kernel amateur-radio protocol support moves out of
mainline Linux. Native Bell 202 AFSK includes RX/TX audio and PTT support, but
still needs real-world radio/audio tuning and stronger noisy-channel recovery.

---

## Development

```bash
# Install dev dependencies
python -m pip install -e ".[dev]"

# Run tests
python -m pytest

# Run a single test file
python -m pytest tests/test_store.py -v
```

Test files:

| File | Covers |
|------|--------|
| `tests/test_store.py` | SQLite store — messages, users, WP, prefs |
| `tests/test_ax25.py` | AX.25 framing, KISS, connection state machine |
| `tests/test_cli_rf.py` | RF diagnostics, config validation, and PTT command behavior |
| `tests/test_forward.py` | SID parsing and legacy binary helper tests |
| `tests/test_forward_integration.py` | FBB ASCII exchange, retry, delivery state, backup restore |
| `tests/test_engine.py` | Command dispatch via `FakeSession` |
| `tests/test_web_server.py` | stdlib HTTP server behavior, including `HEAD` support |

---

## Project Structure

```
src/pybulletin/
  cli.py            — entry point, asyncio server setup
  config.py         — TOML config loader / dataclasses
  strings.py        — localizable string catalog
  access_policy.py  — capability / privilege checks
  session/          — BBSSession: login, prompt loop, paging
  command/          — CommandEngine: all BBS commands
  store/            — BBSStore: SQLite, models, migrations
  forward/          — FBB forwarding: SID, protocol, scheduler
  ax25/             — AX.25 framing, KISS TNC transport
  transport/        — abstract transport layer
  web/              — stdlib HTTP/WebSocket sysop console + public web
  address.py        — hierarchical bulletin address matching
vendor/
  lzhuf.py          — experimental LZHUF helper (not advertised on the wire)
config/
  pybulletin.toml   — example configuration
  strings.toml      — message strings (localizable)
```

---

## License

GNU Affero General Public License v3.0 — see [LICENSE](LICENSE).
