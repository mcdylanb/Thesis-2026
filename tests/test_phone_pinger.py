"""Tests for scripts/phone_pinger.py: the schedule and the ICMP packets.

No packets are sent: the ping call and the clock are fakes. scripts/ isn't an
installed package, so the module is loaded from its file path.
"""

from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

import pytest

_SCRIPT_PATH = Path(__file__).parent.parent / "scripts" / "phone_pinger.py"
_spec = importlib.util.spec_from_file_location("phone_pinger", _SCRIPT_PATH)
phone_pinger = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = phone_pinger
_spec.loader.exec_module(phone_pinger)


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def _pinger(clock, rtt=0.005, replies=True):
    sent_at = []

    def ping():
        sent_at.append(clock.t)
        clock.t += rtt
        return replies(len(sent_at)) if callable(replies) else replies

    return ping, sent_at


def test_pings_on_a_fixed_20_hz_schedule():
    clock = FakeClock()
    ping, sent_at = _pinger(clock)

    stats = phone_pinger.run(ping, 20.0, 1.0, clock=clock, sleep=clock.sleep)

    assert stats.sent == 20 and stats.replied == 20 and stats.skipped == 0
    assert sent_at == pytest.approx([i * 0.05 for i in range(20)])


def test_slow_reply_skips_slots_instead_of_bursting():
    clock = FakeClock()
    rtts = iter([0.005, 0.12] + [0.005] * 100)   # the 2nd reply takes 120 ms

    def ping():
        clock.t += next(rtts)
        return True

    stats = phone_pinger.run(ping, 20.0, 1.0, clock=clock, sleep=clock.sleep)

    # Slot 1 ends at 0.17 s, so slots 2 and 3 (0.10, 0.15) are skipped.
    assert stats.skipped == 2
    assert stats.sent == 18
    assert all(s > 0 for s in clock.sleeps)       # never sends early


def test_counts_missing_replies_and_reports():
    clock = FakeClock()
    ping, _ = _pinger(clock, replies=lambda n: n % 2 == 0)
    reports = []

    stats = phone_pinger.run(ping, 20.0, 10.0, every_s=5.0,
                             report=lambda s, e: reports.append((s.sent, round(e))),
                             clock=clock, sleep=clock.sleep)

    assert (stats.sent, stats.replied) == (200, 100)
    assert reports == [(101, 5)]                   # the last ping is at 9.95 s
    assert "replied=100 (50 %)" in phone_pinger.format_report(stats, 10.0)


def test_echo_request_has_a_valid_checksum():
    packet = phone_pinger.echo_request(7)
    assert packet[0] == 8 and struct.unpack_from("!H", packet, 6)[0] == 7
    assert phone_pinger._checksum(packet) == 0     # a valid packet sums to zero


def _reply(seq: int, with_ip_header: bool) -> bytes:
    icmp = struct.pack("!BBHHH", 0, 0, 0, 0, seq) + phone_pinger.PAYLOAD
    if not with_ip_header:
        return icmp
    return bytes([0x45]) + bytes(19) + icmp        # IPv4, IHL 5


@pytest.mark.parametrize("with_ip_header", [False, True])
def test_echo_reply_matching(with_ip_header):
    assert phone_pinger.is_echo_reply(_reply(3, with_ip_header), 3)
    assert not phone_pinger.is_echo_reply(_reply(2, with_ip_header), 3)
    assert not phone_pinger.is_echo_reply(phone_pinger.echo_request(3), 3)


def test_rejects_a_host_name_and_a_bad_rate():
    with pytest.raises(OSError):
        phone_pinger.make_pinger("my-phone.local", 40)
    with pytest.raises(SystemExit):
        phone_pinger.main(["192.168.0.10", "--rate", "0"])
