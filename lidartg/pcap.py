"""Minimal streaming libpcap reader (no external dependency).

Supports classic pcap (microsecond and nanosecond magic, both endiannesses)
with Ethernet link type, IPv4 and UDP. Packets are yielded one at a time so the
1 GB capture is never loaded into RAM.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterator

MAGICS = {
    b"\xd4\xc3\xb2\xa1": ("<", 1e-6),
    b"\xa1\xb2\xc3\xd4": (">", 1e-6),
    b"\x4d\x3c\xb2\xa1": ("<", 1e-9),
    b"\xa1\xb2\x3c\x4d": (">", 1e-9),
}
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"
GZIP_MAGIC = b"\x1f\x8b"


def sniff_format(path: Path) -> str:
    with open(path, "rb") as f:
        m = f.read(4)
    if m in MAGICS:
        return "pcap"
    if m == ZSTD_MAGIC:
        return "zstd"
    if m == PCAPNG_MAGIC:
        return "pcapng"
    if m[:2] == GZIP_MAGIC:
        return "gzip"
    return "unknown"


@dataclass
class GlobalHeader:
    endian: str
    ts_res: float
    version: tuple
    snaplen: int
    linktype: int


@dataclass
class UdpPacket:
    ts: float          # capture timestamp (s, epoch)
    src: str
    dst: str
    sport: int
    dport: int
    payload: bytes


def read_global_header(f: BinaryIO) -> GlobalHeader:
    gh = f.read(24)
    if len(gh) < 24 or gh[:4] not in MAGICS:
        raise ValueError("not a classic pcap file")
    e, res = MAGICS[gh[:4]]
    _, vmaj, vmin, _, _, snap, link = struct.unpack(e + "IHHiIII", gh)
    return GlobalHeader(e, res, (vmaj, vmin), snap, link)


def iter_records(path: Path) -> Iterator[tuple[float, bytes, int]]:
    """Yield (timestamp, frame_bytes, orig_len) for every record."""
    with open(path, "rb", buffering=1 << 22) as f:
        gh = read_global_header(f)
        hdr = struct.Struct(gh.endian + "IIII")
        while True:
            h = f.read(16)
            if len(h) < 16:
                return
            s, frac, incl, orig = hdr.unpack(h)
            data = f.read(incl)
            if len(data) < incl:
                return  # truncated tail
            yield s + frac * gh.ts_res, data, orig


def parse_udp(ts: float, frame: bytes) -> UdpPacket | None:
    """Parse Ethernet/IPv4/UDP. Returns None for anything else."""
    if len(frame) < 42:
        return None
    eth = struct.unpack_from("!H", frame, 12)[0]
    off = 14
    if eth == 0x8100:  # VLAN
        eth = struct.unpack_from("!H", frame, 16)[0]
        off = 18
    if eth != 0x0800:
        return None
    ihl = (frame[off] & 0x0F) * 4
    if frame[off + 9] != 17:
        return None
    src = ".".join(map(str, frame[off + 12:off + 16]))
    dst = ".".join(map(str, frame[off + 16:off + 20]))
    u = off + ihl
    sport, dport, ulen = struct.unpack_from("!HHH", frame, u)
    return UdpPacket(ts, src, dst, sport, dport, frame[u + 8:u + ulen])


def iter_udp(path: Path) -> Iterator[UdpPacket]:
    for ts, fr, _ in iter_records(path):
        p = parse_udp(ts, fr)
        if p is not None:
            yield p
