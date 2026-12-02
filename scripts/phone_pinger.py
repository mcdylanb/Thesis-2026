"""Make a phone send steady Wi-Fi frames: ping it about 20 times a second.

    python scripts/phone_pinger.py <phone-ip> [--rate 20] [--duration 300]

For the cross-device Trial (ADR-0003) the phone joins its own network on
2.4 GHz channel 11, not the trial AP. Each echo request goes from that
network's router to the phone, and the phone's reply goes back over the air
as an OFDM data frame from the phone's MAC. Those replies are what the
Anchors capture. See docs/wireless-capture-runbook.md section 7.

The `ping` that comes with Windows can't go faster than once a second, and a
raw ICMP socket needs admin rights. So on Windows this calls `IcmpSendEcho`
from iphlpapi.dll, the same call `ping.exe` uses, which needs no admin
rights. On other systems it uses an unprivileged ICMP datagram socket (macOS,
and Linux when `net.ipv4.ping_group_range` allows it).

Requests follow a fixed schedule, like the Beacon's, so the rate doesn't
drift. If a reply is slow the slots it covered are skipped, not sent in a
burst. Every --every seconds it prints how many requests went out and how
many came back in time. A low reply share usually means the phone is in Wi-Fi
power save: keep its screen on and plug it in. On Windows a request that gets
no reply can block for about 0.5 s whatever --timeout-ms says. That shows up
as a climbing `skipped` count and a rate well under 20/s.
"""

from __future__ import annotations

import argparse
import ctypes
import socket
import struct
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional

PAYLOAD = b"thesis-phone-ping"


@dataclass
class Stats:
    sent: int = 0
    replied: int = 0
    skipped: int = 0     # slots missed because a slow reply overran them


def _windows_pinger(ip: str, timeout_ms: int) -> Callable[[], bool]:
    iphlpapi = ctypes.WinDLL("iphlpapi")
    iphlpapi.IcmpCreateFile.restype = ctypes.c_void_p
    iphlpapi.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
    iphlpapi.IcmpSendEcho.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint16,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
    ]
    iphlpapi.IcmpSendEcho.restype = ctypes.c_uint32

    handle = iphlpapi.IcmpCreateFile()
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError("IcmpCreateFile failed")
    # IPAddr is the address in network byte order, as inet_addr returns it.
    dest = ctypes.c_uint32.from_buffer_copy(socket.inet_aton(ip)).value
    request = ctypes.create_string_buffer(PAYLOAD, len(PAYLOAD))
    # Room for one ICMP_ECHO_REPLY (40 bytes on 64-bit), the echoed data and
    # an ICMP error message, with margin.
    reply = ctypes.create_string_buffer(128 + len(PAYLOAD))

    def ping() -> bool:
        n = iphlpapi.IcmpSendEcho(handle, dest, request, len(PAYLOAD), None,
                                  reply, len(reply), timeout_ms)
        # ICMP_ECHO_REPLY.Status (offset 4) is IP_SUCCESS (0) for a real reply.
        return n > 0 and struct.unpack_from("<I", reply.raw, 4)[0] == 0

    return ping


def _checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\0"
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    total = (total >> 16) + (total & 0xFFFF)
    total += total >> 16
    return ~total & 0xFFFF


def echo_request(seq: int) -> bytes:
    header = struct.pack("!BBHHH", 8, 0, 0, 0, seq & 0xFFFF)
    body = header + PAYLOAD
    return struct.pack("!BBHHH", 8, 0, _checksum(body), 0, seq & 0xFFFF) + PAYLOAD


def is_echo_reply(data: bytes, seq: int) -> bool:
    """True if `data` is the echo reply to `seq`. macOS hands back the IP
    header too, Linux doesn't."""
    if len(data) >= 20 and data[0] >> 4 == 4:
        data = data[(data[0] & 0x0F) * 4:]
    return (len(data) >= 8 and data[0] == 0
            and struct.unpack_from("!H", data, 6)[0] == seq & 0xFFFF)


def _socket_pinger(ip: str, timeout_ms: int) -> Callable[[], bool]:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
    except PermissionError:
        raise SystemExit("this system doesn't allow unprivileged ICMP sockets; "
                         f"run `sudo ping -i 0.05 {ip}` instead")
    seq = 0

    def ping() -> bool:
        nonlocal seq
        seq += 1
        sock.sendto(echo_request(seq), (ip, 0))
        deadline = time.monotonic() + timeout_ms / 1000
        while (left := deadline - time.monotonic()) > 0:
            sock.settimeout(left)
            try:
                data = sock.recv(1024)
            except socket.timeout:
                return False
            if is_echo_reply(data, seq):
                return True
        return False

    return ping


def make_pinger(ip: str, timeout_ms: int) -> Callable[[], bool]:
    socket.inet_aton(ip)    # an IPv4 address, not a host name
    if sys.platform == "win32":
        return _windows_pinger(ip, timeout_ms)
    return _socket_pinger(ip, timeout_ms)


def run(
    ping: Callable[[], bool],
    rate_hz: float,
    duration_s: Optional[float],
    every_s: float = 5.0,
    report: Callable[[Stats, float], None] = lambda stats, elapsed: None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Stats:
    """Ping on a fixed schedule of `rate_hz` until `duration_s` passes (None:
    until interrupted). Slots a slow reply overran are skipped."""
    period = 1.0 / rate_hz
    stats = Stats()
    start = clock()
    slot, next_report = 0, every_s
    while duration_s is None or slot * period < duration_s:
        wait = start + slot * period - clock()
        if wait > 0:
            sleep(wait)
        stats.sent += 1
        stats.replied += bool(ping())
        elapsed = clock() - start
        # The next slot that hasn't already gone by.
        nxt = max(slot + 1, int(elapsed / period) + 1)
        stats.skipped += nxt - slot - 1
        slot = nxt
        if elapsed >= next_report:
            report(stats, elapsed)
            next_report += every_s
    return stats


def format_report(stats: Stats, elapsed: float) -> str:
    share = 100 * stats.replied / stats.sent if stats.sent else 0.0
    return (f"{elapsed:6.0f} s  sent={stats.sent}  replied={stats.replied} "
            f"({share:.0f} %)  rate={stats.sent / elapsed:.1f}/s  "
            f"skipped={stats.skipped}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="phone_pinger", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("ip", help="the phone's IPv4 address (from the router's client list)")
    ap.add_argument("--rate", type=float, default=20.0, help="pings per second (default 20)")
    ap.add_argument("--duration", type=float, default=None,
                    help="seconds to run (default: until Ctrl+C)")
    ap.add_argument("--timeout-ms", type=int, default=None,
                    help="wait per reply (default: 80 %% of the ping period)")
    ap.add_argument("--every", type=float, default=5.0, help="seconds between reports")
    args = ap.parse_args(argv)
    if args.rate <= 0:
        ap.error("--rate must be positive")

    timeout_ms = args.timeout_ms or max(1, int(800 / args.rate))
    ping = make_pinger(args.ip, timeout_ms)
    print(f"pinging {args.ip} at {args.rate:g}/s (timeout {timeout_ms} ms); Ctrl+C stops")
    try:
        stats = run(ping, args.rate, args.duration, args.every,
                    report=lambda s, e: print(format_report(s, e), flush=True))
    except KeyboardInterrupt:
        return 0
    if stats.sent and stats.replied == 0:
        print("no replies: is the laptop on the phone's network, and the phone's "
              "IP right?", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
