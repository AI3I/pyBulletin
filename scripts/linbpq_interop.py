#!/usr/bin/env python3
"""Run a disposable, real LinBPQ B0 forwarding check inside a network namespace.

Invoke through ``bash scripts/linbpq_lab.sh check`` after ``setup``. The caller
owns the isolated network namespace; this script never binds a public port.
"""
from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pybulletin.config import AppConfig, ForwardNeighborConfig
from pybulletin.forward.binary import encode_fa
from pybulletin.forward.session import ForwardSession
from pybulletin.store.models import Message, MSG_BULLETIN
from pybulletin.store.store import BBSStore


BPQ_CFG = """SIMPLE
LOCATOR=FN20
NODECALL=N0CALL-7
NODEALIAS=BPQLAB
BBS=1
NODE=1
PACLEN=236
IDINTERVAL=0
BTINTERVAL=0
NODESINTERVAL=0

PORT
 PORTNUM=1
 ID=Loopback Telnet
 DRIVER=Telnet
 QUALITY=0
 CONFIG
 LOGGING=0
 DisconnectOnClose=1
 SECURETELNET=1
 TCPPORT=18010
 FBBPORT=18011
 HTTPPORT=18080
 IPV4=1
 LOGINPROMPT=user:
 PASSWORDPROMPT=password:
 MAXSESSIONS=8
 USER=lab,labpass,N1CALL,BBS,SYSOP
 USER=sender,sendpass,N2USER,BBS
ENDPORT

APPLICATION 1,BBS,,N0CALL-11,BPQLAB,255
LINMAIL
"""

async def _wait_for_port(port: int, process: subprocess.Popen) -> None:
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(f"LinBPQ exited with status {process.returncode}")
        try:
            _, writer = await asyncio.open_connection("127.0.0.1", port)
        except OSError:
            await asyncio.sleep(0.1)
        else:
            writer.close()
            await writer.wait_closed()
            return
    raise TimeoutError(f"LinBPQ port {port} did not open")


async def _read_until(reader: asyncio.StreamReader, marker: bytes) -> bytes:
    return await asyncio.wait_for(reader.readuntil(marker), 5)


async def _post_private_message() -> str:
    """Create one real BPQ-originated message through its BBS Telnet port."""
    reader, writer = await asyncio.open_connection("127.0.0.1", 18010)
    try:
        await _read_until(reader, b"user:")
        writer.write(b"sender\r\n")
        await writer.drain()
        await _read_until(reader, b"password:")
        writer.write(b"sendpass\r\n")
        await writer.drain()
        greeting = await _read_until(reader, b">")
        if b"Please enter your Name" not in greeting:
            raise AssertionError(f"unexpected BPQ sender greeting: {greeting[-200:]!r}")
        writer.write(b"Test Sender\r\n")
        await writer.drain()
        await _read_until(reader, b"de N0CALL>")
        writer.write(b"SP W1AW @ N1CALL\r\n")
        await writer.drain()
        await _read_until(reader, b"Enter Title (only):")
        writer.write(b"Return B0\r\n")
        await writer.drain()
        await _read_until(reader, b"Enter Message Text (end with /ex or ctrl/z)")
        writer.write(b"Hello from real LinBPQ\r\n/EX\r\n")
        await writer.drain()
        result = await _read_until(reader, b"de N0CALL>")
        bid = re.search(rb"Bid:\s+(\S+)", result)
        if bid is None:
            raise AssertionError(f"BPQ did not accept return message: {result!r}")
        return bid.group(1).decode("ascii")
    finally:
        writer.close()
        await writer.wait_closed()


def _bpq_message_bodies(lab: Path) -> list[bytes]:
    return [path.read_bytes() for path in (lab / "Mail").glob("m_*.mes")]


async def _run(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="pybulletin-linbpq-") as root:
        lab = Path(root)
        (lab / "bpq32.cfg").write_text(BPQ_CFG, encoding="ascii")
        mail_fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/linbpq/linmail.cfg"
        (lab / "linmail.cfg").write_bytes(mail_fixture.read_bytes())
        (lab / "Mail").mkdir()
        with (lab / "linbpq.log").open("wb") as log:
            process = subprocess.Popen([str(binary), "mail"], cwd=lab, stdout=log,
                                       stderr=subprocess.STDOUT, start_new_session=True)
            try:
                await _wait_for_port(18011, process)
                cfg = AppConfig()
                cfg.node.node_call = "N1CALL"
                neighbor = ForwardNeighborConfig(
                    call="N0CALL", address="127.0.0.1:18011",
                    login_user="lab", login_password="labpass", protocol="b0",
                )
                cfg.forward.neighbors = [neighbor]
                store = BBSStore(str(lab / "pybulletin.db"))
                try:
                    bulletin = Message(msg_type=MSG_BULLETIN, from_call="N1CALL",
                                       to_call="WW", at_bbs="WW", subject="Interop B0",
                                       body="LinBPQ TCP interoperability check")
                    await store.insert_message(bulletin)
                    first = await asyncio.wait_for(
                        ForwardSession(cfg, store, neighbor).run_outgoing(), 20)
                    if first[0] != 1:
                        raise AssertionError(f"expected one outbound bulletin, got {first}")
                    if bulletin.id not in await store.delivered_message_ids("N0CALL"):
                        raise AssertionError("outbound bulletin not marked delivered")
                    if sum(b"LinBPQ TCP interoperability check\r\n" in body
                           for body in _bpq_message_bodies(lab)) != 1:
                        raise AssertionError("LinBPQ did not store the outbound bulletin exactly once")

                    bpq_bid = await _post_private_message()
                    second = await asyncio.wait_for(
                        ForwardSession(cfg, store, neighbor).run_outgoing(), 20)
                    if second != (0, 1):
                        raise AssertionError(f"expected one return message and no duplicate outbound: {second}")
                    returns = [msg for msg in await store.list_messages() if msg.bid == bpq_bid]
                    if len(returns) != 1 or returns[0].subject != "Return B0" or not returns[0].body.endswith("Hello from real LinBPQ"):
                        raise AssertionError(f"LinBPQ return message changed: {returns}")

                    stored_before_retry = len(_bpq_message_bodies(lab))
                    retry = Message(msg_type=MSG_BULLETIN, from_call="N1CALL",
                                    to_call="WW", at_bbs="WW", subject="Retry B0",
                                    body="\n".join(f"Packet {i:04d} {i * 7919:08x}" for i in range(250)))
                    await store.insert_message(retry)
                    interrupted = ForwardSession(cfg, store, neighbor)

                    async def cut_transfer(msg: Message) -> None:
                        frame = encode_fa(msg.subject, msg.body)
                        interrupted._writer.write(frame[:len(frame) // 2])
                        await interrupted._writer.drain()
                        interrupted._writer.close()
                        raise ConnectionError("intentional mid-body disconnect")

                    interrupted._send_message = cut_transfer
                    try:
                        await asyncio.wait_for(interrupted.run_outgoing(), 20)
                    except (ConnectionError, OSError) as exc:
                        if "intentional mid-body disconnect" not in str(exc):
                            raise
                    else:
                        raise AssertionError("partial transfer unexpectedly succeeded")
                    if retry.id in await store.delivered_message_ids("N0CALL"):
                        raise AssertionError("partial transfer marked delivered")
                    if len(_bpq_message_bodies(lab)) != stored_before_retry:
                        raise AssertionError("LinBPQ stored an incomplete message")

                    third = await asyncio.wait_for(
                        ForwardSession(cfg, store, neighbor).run_outgoing(), 20)
                    if third != (1, 0):
                        raise AssertionError(f"retry did not transfer exactly one bulletin: {third}")
                    if retry.id not in await store.delivered_message_ids("N0CALL"):
                        raise AssertionError("retry bulletin not marked delivered")
                    bpq_bodies = _bpq_message_bodies(lab)
                    if len(bpq_bodies) != stored_before_retry + 1 or sum(b"Packet 0249" in body for body in bpq_bodies) != 1:
                        raise AssertionError("LinBPQ did not store the retried bulletin once")

                    fourth = await asyncio.wait_for(
                        ForwardSession(cfg, store, neighbor).run_outgoing(), 20)
                    if fourth != (0, 0) or len([m for m in await store.list_messages() if m.bid == bpq_bid]) != 1:
                        raise AssertionError(f"duplicate message after retry: {fourth}")
                    print("PASS LinBPQ B0: both directions, BID/body, interrupted retry, no duplicate")
                finally:
                    await store.close()
            except Exception:
                log.flush()
                print((lab / "linbpq.log").read_text(errors="replace")[-4000:], file=sys.stderr)
                raise
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    args = parser.parse_args()
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    asyncio.run(_run(args.binary.resolve()))


if __name__ == "__main__":
    main()
