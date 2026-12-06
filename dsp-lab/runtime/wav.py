"""Minimal little-endian RIFF WAVE I/O for PCM16, PCM24 and IEEE float32."""
import math
from pathlib import Path
import struct

from .instance import RATE


def read(path):
    return decode(Path(path).read_bytes())


def decode(data):
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("expected RIFF WAVE")
    end = struct.unpack_from("<I", data, 4)[0] + 8
    if end != len(data):
        raise ValueError("invalid RIFF length")
    chunks = {}
    cursor = 12
    while cursor + 8 <= end:
        name, size = struct.unpack_from("<4sI", data, cursor)
        cursor += 8
        if cursor + size + (size & 1) > end:
            raise ValueError("truncated WAVE chunk")
        if name in {b"fmt ", b"data"}:
            if name in chunks:
                raise ValueError("duplicate WAVE format or data chunk")
            chunks[name] = memoryview(data)[cursor:cursor + size]
        cursor += size + (size & 1)
    if cursor != end or b"fmt " not in chunks or b"data" not in chunks or len(chunks[b"fmt "]) < 16:
        raise ValueError("missing or invalid WAVE chunks")
    kind, channels, rate, byte_rate, align, bits = struct.unpack_from("<HHIIHH", chunks[b"fmt "])
    if kind == 0xFFFE:
        fmt = chunks[b"fmt "]
        if len(fmt) < 40:
            raise ValueError("truncated WAVE extensible format")
        extension, valid_bits, _, subtag, guid_tail = struct.unpack_from("<HHII12s", fmt, 16)
        if (extension < 22 or len(fmt) < 18 + extension or valid_bits != bits
                or guid_tail != bytes.fromhex("00001000800000aa00389b71")):
            raise ValueError("unsupported WAVE extensible subtype or valid bits")
        kind = subtag
    if rate != RATE or channels not in (1, 2):
        raise ValueError("expected mono/stereo at 44100 Hz")
    if (kind, bits) not in {(1, 16), (1, 24), (3, 32)}:
        raise ValueError("expected PCM16, PCM24 or IEEE float32")
    frames = chunks[b"data"]
    if align != channels * (bits // 8) or byte_rate != rate * align or len(frames) % align:
        raise ValueError("invalid WAVE frame alignment")
    if kind == 3:
        values = [row[0] for row in struct.iter_unpack("<f", frames)]
    elif bits == 16:
        values = [row[0] / 32768 for row in struct.iter_unpack("<h", frames)]
    else:
        values = [int.from_bytes(frames[i:i + 3], "little", signed=True) / 8388608
                  for i in range(0, len(frames), 3)]
    if not all(map(math.isfinite, values)):
        raise ValueError("nonfinite WAVE input")
    if channels == 1:
        values = [channel for sample in values for channel in (sample, sample)]
    return values, channels


def encode(values, format="float32"):
    if len(values) % 2 or not all(map(math.isfinite, values)):
        raise ValueError("expected finite interleaved stereo output")
    clipped = 0
    if format == "float32":
        payload = struct.pack(f"<{len(values)}f", *values)
        kind, bits = 3, 32
    elif format == "pcm24":
        payload = bytearray()
        for sample in values:
            integer = round(sample * 8388608)
            limited = min(8388607, max(-8388608, integer))
            clipped += integer != limited
            payload.extend(limited.to_bytes(3, "little", signed=True))
        kind, bits = 1, 24
    else:
        raise ValueError("expected float32 or pcm24")
    align = 2 * (bits // 8)
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, kind, 2, RATE, RATE * align, align, bits)
    fact = struct.pack("<4sII", b"fact", 4, len(values) // 2) if kind == 3 else b""
    body = b"WAVE" + fmt + fact + struct.pack("<4sI", b"data", len(payload)) + payload
    return b"RIFF" + struct.pack("<I", len(body)) + body, clipped
