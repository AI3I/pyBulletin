from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
import fcntl
import os
import sys
import tempfile

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # type: ignore[no-redef]


# ---------------------------------------------------------------------------
# Sub-configs
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class NodeConfig:
    node_call: str = "NOCALL"
    node_alias: str = "NOCALL"
    owner_name: str = "BBS Sysop"
    qth: str = "Unknown"
    node_locator: str = ""
    motd: str = "Welcome to pyBulletin"
    branding_name: str = "pyBulletin"
    welcome_title: str = "Welcome"
    welcome_body: str = ""
    login_tip: str = "Type H for help, B to disconnect."
    show_status_after_login: bool = True
    require_password: bool = True
    support_contact: str = ""
    website_url: str = ""
    # Hierarchy position for bulletin routing, most-specific last
    # e.g. ["WW", "NA", "US", "US-PA"]
    hierarchy: list[str] = field(default_factory=lambda: ["WW"])


@dataclass(slots=True)
class TelnetConfig:
    host: str = "0.0.0.0"
    port: int = 6300
    # Additional listen ports (e.g. a raw TCP port alongside telnet)
    ports: tuple[int, ...] = ()
    max_clients: int = 50
    idle_timeout_seconds: int = 1800
    max_line_length: int = 256


@dataclass(slots=True)
class WebConfig:
    host: str = "127.0.0.1"
    port: int = 8080


@dataclass(slots=True)
class PublicWebConfig:
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 8081
    static_dir: str = ""


@dataclass(slots=True)
class StoreConfig:
    sqlite_path: str = "./data/pybulletin.db"
    files_path: str = "./data/files"


@dataclass(slots=True)
class RetentionConfig:
    personal_mail_days: int = 30
    bulletin_days: int = 14
    nts_days: int = 7
    # How long to keep killed messages before purging
    killed_days: int = 1


@dataclass(slots=True)
class KissConfig:
    # Explicit AX.25 transport selection:
    #   "disabled", "kiss_serial", "kiss_tcp", "afsk"
    transport: str = "disabled"
    # Serial KISS TNC
    device: str = ""
    baud: int = 9600
    # Maximum packet length in bytes (PACLEN)
    paclen: int = 236
    # KISS over TCP (Dire Wolf, soundmodem, etc.)
    tcp_host: str = ""
    tcp_port: int = 8001
    # Default outbound KISS port/channel for beacons and local-originated UI.
    default_port: int = 0
    # Commands sent to a hardware TNC before switching to KISS mode.
    # Kantronics KPC-3/9612: ["INTFACE KISS", "RESET"]
    # TAPR TNC-2 / MFJ:      ["KISS ON"]
    # Leave empty if TNC is already in KISS mode (Dire Wolf, soundmodem).
    init_cmds: list[str] = field(default_factory=list)
    # Milliseconds to wait between init commands (and after the last one)
    init_delay_ms: int = 500


@dataclass(slots=True)
class AfskConfig:
    enabled: bool = False
    # ALSA / PortAudio-style input and output device selectors.
    input_device: str = ""
    output_device: str = ""
    # Bell 202 defaults for 1200-baud VHF/UHF packet.
    sample_rate: int = 48000
    # Logical RF channel/port label reported to the AX.25 router.
    port: int = 0
    mark_hz: int = 1200
    space_hz: int = 2200
    baud: int = 1200
    # Future GPIO / serial PTT selector.
    ptt_device: str = ""
    # If true, key TX on carrier/squelch transitions when implemented.
    dcd_enabled: bool = True


@dataclass(slots=True)
class BeaconConfig:
    enabled: bool = False
    # {node_call} and {version} are substituted at runtime
    text: str = "pyBulletin BBS {node_call} - {version}"
    interval_seconds: int = 600
    # KISS/AFSK logical port/channel for outbound beacons.
    port: int = 0
    # Digipeater path, e.g. "WIDE1-1" or "" for no digipeat
    path: str = ""


@dataclass(slots=True)
class RateLimitConfig:
    max_connections_per_ip: int = 5
    max_messages_per_session_per_hour: int = 20
    # Maximum message body size in bytes
    max_message_body_bytes: int = 32768


@dataclass(slots=True)
class PactorConfig:
    """PACTOR TNC transport configuration.

    PACTOR-I/II/III/IV are proprietary SCS protocols and require SCS-licensed
    hardware (PTC-IIusb, PTC-IIIusb, PTC-IVex, Dragon, etc.).

    pyBulletin connects to the TNC via the WA8DED / HOST mode serial interface
    that SCS modems support.  Set ``device`` to the serial port attached to
    your SCS modem.

    Supported devices (tested or documented):
      SCS PTC-IIusb, PTC-IIIusb, PTC-IVex, Dragon  — HOST mode via USB/serial
    """
    enabled: bool = False
    device: str = ""
    baud: int = 115200
    # Maximum frame size in bytes (PACTOR default is 250)
    paclen: int = 250


@dataclass(slots=True)
class ForwardNeighborConfig:
    call: str = ""
    # TCP address as "host:port", or AX.25 callsign for RF connect
    address: str = ""
    # Optional credentials for a BPQ-style TCP FBBPORT login.
    login_user: str = ""
    login_password: str = ""
    # Exact source IP accepted for inbound peers whose SID omits their callsign.
    inbound_host: str = ""
    # Active wire format. Legacy b1/b2 values are read but ASCII is used.
    protocol: str = "ascii"
    # Default outbound window: midnight to 6 a.m. Eastern, every two hours.
    schedule: str = "0 0,2,4 * * *"
    schedule_timezone: str = "America/New_York"
    # Allow an occasional empty connect to collect mail from a passive peer.
    # 0 means scheduled connects require outbound mail.
    reverse_poll_hours: int = 0
    # Bulletin address prefixes accepted from/sent to this neighbor
    categories: list[str] = field(default_factory=lambda: ["WW"])
    bin_mode: bool = False
    enabled: bool = True


@dataclass(slots=True)
class ForwardConfig:
    enabled: bool = True
    # TCP port to listen on for inbound forwarding connections (0 = disabled)
    listen_port: int = 6301
    listen_host: str = "0.0.0.0"
    allow_unknown_peers: bool = False
    neighbors: list[ForwardNeighborConfig] = field(default_factory=list)


@dataclass(slots=True)
class AppConfig:
    source_path: str = "config/pybulletin.toml"
    node: NodeConfig = field(default_factory=NodeConfig)
    telnet: TelnetConfig = field(default_factory=TelnetConfig)
    web: WebConfig = field(default_factory=WebConfig)
    public_web: PublicWebConfig = field(default_factory=PublicWebConfig)
    store: StoreConfig = field(default_factory=StoreConfig)
    retention: RetentionConfig = field(default_factory=RetentionConfig)
    kiss: KissConfig = field(default_factory=KissConfig)
    afsk: AfskConfig = field(default_factory=AfskConfig)
    beacon: BeaconConfig = field(default_factory=BeaconConfig)
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)
    forward: ForwardConfig = field(default_factory=ForwardConfig)
    pactor: PactorConfig = field(default_factory=PactorConfig)


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------

def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base (non-destructive copy)."""
    result = dict(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = val
    return result


def _build_node(d: dict) -> NodeConfig:
    c = NodeConfig()
    for k in ("node_call", "node_alias", "owner_name", "qth", "node_locator",
              "motd", "branding_name", "welcome_title", "welcome_body",
              "login_tip", "support_contact", "website_url"):
        if k in d:
            object.__setattr__(c, k, str(d[k]))
    for k in ("show_status_after_login", "require_password"):
        if k in d:
            object.__setattr__(c, k, bool(d[k]))
    if "hierarchy" in d:
        object.__setattr__(c, "hierarchy", [str(x) for x in d["hierarchy"]])
    return c


def _build_telnet(d: dict) -> TelnetConfig:
    c = TelnetConfig()
    if "host" in d:
        object.__setattr__(c, "host", str(d["host"]))
    if "port" in d:
        object.__setattr__(c, "port", int(d["port"]))
    if "ports" in d:
        object.__setattr__(c, "ports", tuple(int(p) for p in d["ports"]))
    if "max_clients" in d:
        object.__setattr__(c, "max_clients", int(d["max_clients"]))
    if "idle_timeout_seconds" in d:
        object.__setattr__(c, "idle_timeout_seconds", int(d["idle_timeout_seconds"]))
    if "max_line_length" in d:
        object.__setattr__(c, "max_line_length", int(d["max_line_length"]))
    return c


def _build_web(d: dict) -> WebConfig:
    c = WebConfig()
    if "host" in d:
        object.__setattr__(c, "host", str(d["host"]))
    if "port" in d:
        object.__setattr__(c, "port", int(d["port"]))
    return c


def _build_public_web(d: dict) -> PublicWebConfig:
    c = PublicWebConfig()
    if "enabled" in d:
        object.__setattr__(c, "enabled", bool(d["enabled"]))
    if "host" in d:
        object.__setattr__(c, "host", str(d["host"]))
    if "port" in d:
        object.__setattr__(c, "port", int(d["port"]))
    if "static_dir" in d:
        object.__setattr__(c, "static_dir", str(d["static_dir"]))
    return c


def _build_store(d: dict) -> StoreConfig:
    c = StoreConfig()
    if "sqlite_path" in d:
        object.__setattr__(c, "sqlite_path", str(d["sqlite_path"]))
    if "files_path" in d:
        object.__setattr__(c, "files_path", str(d["files_path"]))
    return c


def _build_retention(d: dict) -> RetentionConfig:
    c = RetentionConfig()
    for k in ("personal_mail_days", "bulletin_days", "nts_days", "killed_days"):
        if k in d:
            object.__setattr__(c, k, int(d[k]))
    return c


def _build_kiss(d: dict) -> KissConfig:
    c = KissConfig()
    if "transport" in d:
        object.__setattr__(c, "transport", str(d["transport"]).lower())
    if "device" in d:
        object.__setattr__(c, "device", str(d["device"]))
    if "baud" in d:
        object.__setattr__(c, "baud", int(d["baud"]))
    if "paclen" in d:
        object.__setattr__(c, "paclen", int(d["paclen"]))
    if "tcp_host" in d:
        object.__setattr__(c, "tcp_host", str(d["tcp_host"]))
    if "tcp_port" in d:
        object.__setattr__(c, "tcp_port", int(d["tcp_port"]))
    if "default_port" in d:
        object.__setattr__(c, "default_port", int(d["default_port"]))
    if "init_cmds" in d:
        object.__setattr__(c, "init_cmds", [str(x) for x in d["init_cmds"]])
    if "init_delay_ms" in d:
        object.__setattr__(c, "init_delay_ms", int(d["init_delay_ms"]))
    return c


def _build_afsk(d: dict) -> AfskConfig:
    c = AfskConfig()
    for k in ("enabled", "dcd_enabled"):
        if k in d:
            object.__setattr__(c, k, bool(d[k]))
    for k in ("input_device", "output_device", "ptt_device"):
        if k in d:
            object.__setattr__(c, k, str(d[k]))
    for k in ("sample_rate", "port", "mark_hz", "space_hz", "baud"):
        if k in d:
            object.__setattr__(c, k, int(d[k]))
    return c


def _build_beacon(d: dict) -> BeaconConfig:
    c = BeaconConfig()
    if "enabled" in d:
        object.__setattr__(c, "enabled", bool(d["enabled"]))
    if "text" in d:
        object.__setattr__(c, "text", str(d["text"]))
    if "interval_seconds" in d:
        object.__setattr__(c, "interval_seconds", int(d["interval_seconds"]))
    if "port" in d:
        object.__setattr__(c, "port", int(d["port"]))
    if "path" in d:
        object.__setattr__(c, "path", str(d["path"]))
    return c


def _build_rate_limit(d: dict) -> RateLimitConfig:
    c = RateLimitConfig()
    for k in ("max_connections_per_ip", "max_messages_per_session_per_hour",
              "max_message_body_bytes"):
        if k in d:
            object.__setattr__(c, k, int(d[k]))
    return c


def _build_pactor(d: dict) -> PactorConfig:
    c = PactorConfig()
    if "enabled" in d:
        object.__setattr__(c, "enabled", bool(d["enabled"]))
    if "device" in d:
        object.__setattr__(c, "device", str(d["device"]))
    if "baud" in d:
        object.__setattr__(c, "baud", int(d["baud"]))
    if "paclen" in d:
        object.__setattr__(c, "paclen", int(d["paclen"]))
    return c


def _build_neighbor(d: dict) -> ForwardNeighborConfig:
    c = ForwardNeighborConfig()
    if "call" in d:
        object.__setattr__(c, "call", str(d["call"]).upper())
    if "address" in d:
        object.__setattr__(c, "address", str(d["address"]))
    if "login_user" in d:
        object.__setattr__(c, "login_user", str(d["login_user"]))
    if "login_password" in d:
        object.__setattr__(c, "login_password", str(d["login_password"]))
    if "inbound_host" in d:
        object.__setattr__(c, "inbound_host", str(d["inbound_host"]))
    if "protocol" in d:
        object.__setattr__(c, "protocol", str(d["protocol"]).lower())
    if "schedule" in d:
        object.__setattr__(c, "schedule", str(d["schedule"]))
    if "schedule_timezone" in d:
        object.__setattr__(c, "schedule_timezone", str(d["schedule_timezone"]))
    elif "schedule" in d:
        # Schedules saved before timezone support were always interpreted as UTC.
        object.__setattr__(c, "schedule_timezone", "UTC")
    if "reverse_poll_hours" in d:
        object.__setattr__(c, "reverse_poll_hours", max(0, int(d["reverse_poll_hours"])))
    if "categories" in d:
        object.__setattr__(c, "categories", [str(x).upper() for x in d["categories"]])
    if "bin_mode" in d:
        object.__setattr__(c, "bin_mode", bool(d["bin_mode"]))
    if "enabled" in d:
        object.__setattr__(c, "enabled", bool(d["enabled"]))
    return c


def _build_forward(d: dict) -> ForwardConfig:
    c = ForwardConfig()
    if "enabled" in d:
        object.__setattr__(c, "enabled", bool(d["enabled"]))
    if "listen_port" in d:
        object.__setattr__(c, "listen_port", int(d["listen_port"]))
    if "listen_host" in d:
        object.__setattr__(c, "listen_host", str(d["listen_host"]))
    if "allow_unknown_peers" in d:
        object.__setattr__(c, "allow_unknown_peers", bool(d["allow_unknown_peers"]))
    neighbors = [_build_neighbor(n) for n in d.get("neighbor", [])]
    object.__setattr__(c, "neighbors", neighbors)
    return c


def _build_config(data: dict) -> AppConfig:
    return AppConfig(
        node=_build_node(data.get("node", {})),
        telnet=_build_telnet(data.get("telnet", {})),
        web=_build_web(data.get("web", {})),
        public_web=_build_public_web(data.get("public_web", {})),
        store=_build_store(data.get("store", {})),
        retention=_build_retention(data.get("retention", {})),
        kiss=_build_kiss(data.get("kiss", {})),
        afsk=_build_afsk(data.get("afsk", {})),
        beacon=_build_beacon(data.get("beacon", {})),
        rate_limit=_build_rate_limit(data.get("rate_limit", {})),
        forward=_build_forward(data.get("forward", {})),
        pactor=_build_pactor(data.get("pactor", {})),
    )


def load_config(path: str) -> AppConfig:
    """Load config from *path*, merging an adjacent *.local.toml* if present."""
    p = Path(path)
    with p.open("rb") as f:
        data = tomllib.load(f)

    local = p.with_suffix("").with_suffix(".local.toml")
    if local.exists():
        with local.open("rb") as f:
            data = _deep_merge(data, tomllib.load(f))

    config = _build_config(data)
    config.source_path = str(p)
    return config


def save_config(config: AppConfig, path: str) -> None:
    """Persist runtime-editable fields to the local override file."""
    p = Path(path)
    local = p.with_suffix("").with_suffix(".local.toml")

    try:
        if sys.version_info >= (3, 11):
            import tomllib as _tl
        else:
            import tomli as _tl  # type: ignore[no-redef]
        with local.open("rb") as f:
            existing: dict = _tl.load(f)
    except FileNotFoundError:
        existing = {}

    # Node presentation fields
    existing.setdefault("node", {})
    for k in ("node_call", "node_alias", "owner_name", "qth", "node_locator",
              "motd", "branding_name", "welcome_title", "welcome_body",
              "login_tip", "support_contact", "website_url"):
        existing["node"][k] = getattr(config.node, k)

    # Write scalar sections (everything except forward.neighbor which is AoT)
    fwd_scalars = {
        "enabled": config.forward.enabled,
        "listen_host": config.forward.listen_host,
        "listen_port": config.forward.listen_port,
        "allow_unknown_peers": config.forward.allow_unknown_peers,
    }
    for section, key, value in (
        ("public_web", "enabled", config.public_web.enabled),
        ("beacon", "enabled", config.beacon.enabled),
        ("pactor", "enabled", config.pactor.enabled),
        ("kiss", "transport", config.kiss.transport),
    ):
        existing.setdefault(section, {})[key] = value
    non_fwd = {k: v for k, v in existing.items() if k != "forward"}

    lines = ["# pyBulletin local config overrides — managed by sysop console\n"]
    lines += _dict_to_toml(non_fwd)

    # Forward section header + enabled flag
    lines.append("\n[forward]\n")
    lines.append(f"enabled = {'true' if fwd_scalars['enabled'] else 'false'}\n")
    lines.append(f'listen_host = "{fwd_scalars["listen_host"]}"\n')
    lines.append(f'listen_port = {fwd_scalars["listen_port"]}\n')
    lines.append(f"allow_unknown_peers = {'true' if fwd_scalars['allow_unknown_peers'] else 'false'}\n")

    # Forward neighbors as TOML array of tables ([[forward.neighbor]])
    for n in config.forward.neighbors:
        lines.append("\n[[forward.neighbor]]\n")
        lines.append(f'call       = "{n.call}"\n')
        escaped_addr = n.address.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'address    = "{escaped_addr}"\n')
        escaped_user = n.login_user.replace("\\", "\\\\").replace('"', '\\"')
        escaped_password = n.login_password.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'login_user = "{escaped_user}"\n')
        lines.append(f'login_password = "{escaped_password}"\n')
        lines.append(f'inbound_host = "{n.inbound_host}"\n')
        lines.append(f'protocol   = "{n.protocol}"\n')
        lines.append(f'schedule   = "{n.schedule}"\n')
        lines.append(f'schedule_timezone = "{n.schedule_timezone}"\n')
        lines.append(f'reverse_poll_hours = {n.reverse_poll_hours}\n')
        cats = ", ".join(f'"{c}"' for c in n.categories)
        lines.append(f'categories = [{cats}]\n')
        lines.append(f'bin_mode   = {"true" if n.bin_mode else "false"}\n')
        lines.append(f'enabled    = {"true" if n.enabled else "false"}\n')

    # TCP peer passwords are stored here, so restrict the override file even
    # when an older installation created it with a permissive mode.
    fd, temp_name = tempfile.mkstemp(prefix=f".{local.name}.", dir=local.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            output.write("".join(lines))
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp_name, local)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def update_config(path: str, change: Callable[[AppConfig], None]) -> AppConfig:
    """Apply one change to the latest config while other services wait."""
    with Path(path).open("rb") as base:
        fcntl.flock(base, fcntl.LOCK_EX)
        try:
            config = load_config(path)
            change(config)
            save_config(config, path)
            return config
        finally:
            fcntl.flock(base, fcntl.LOCK_UN)


def _dict_to_toml(d: dict, prefix: str = "") -> list[str]:
    """Minimal TOML serialiser for string/bool/int/list scalars (no arrays of tables)."""
    lines: list[str] = []
    scalars: list[tuple[str, object]] = []
    tables: list[tuple[str, dict]] = []

    for k, v in d.items():
        if isinstance(v, dict):
            tables.append((k, v))
        else:
            scalars.append((k, v))

    for k, v in scalars:
        if isinstance(v, bool):
            lines.append(f"{k} = {'true' if v else 'false'}\n")
        elif isinstance(v, int):
            lines.append(f"{k} = {v}\n")
        elif isinstance(v, list):
            items = ", ".join(f'"{x}"' if isinstance(x, str) else str(x) for x in v)
            lines.append(f"{k} = [{items}]\n")
        else:
            escaped = str(v).replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{k} = "{escaped}"\n')

    for k, v in tables:
        section = f"{prefix}.{k}" if prefix else k
        lines.append(f"\n[{section}]\n")
        lines += _dict_to_toml(v, section)

    return lines
