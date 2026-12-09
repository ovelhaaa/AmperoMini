#!/usr/bin/env python3
"""Host-side validation for the STM32H743 AMP overlay firmware.

The tool builds the same deterministic block sequence as the lab's Unicorn
harness, optionally computes reference outputs by executing the relocated
overlay in Unicorn, talks to the board over USART1 (115200 8N1), compares the
returned float32 samples bit-exactly, and writes a JSON report.

Third-party dependencies are optional:

* ``pyserial`` is needed only for a hardware run (``--port``).
* ``unicorn`` (and the rest of ``dsp-lab/runtime``) is needed only to compute
  reference outputs; a previously saved ``--reference`` JSON can be used
  without it.

``--self-test`` exercises CRC-32, frame encode/decode, parser resync and the
block generator without any hardware or optional package.  It never invents a
hardware run; ``physical_execution`` is true only when ``--port`` is used.

Usage examples:
  python -B dsp-lab/tools/validate_stm32.py --self-test
  python -B dsp-lab/tools/validate_stm32.py --amp 0 --blocks 8 \\
      --reference dsp-lab/targets/stm32h743/build/reference_AMP_0.json
  python -B dsp-lab/tools/validate_stm32.py --port COM5 --amp 0 --blocks 8 \\
      --reference dsp-lab/targets/stm32h743/build/reference_AMP_0.json \\
      --json dsp-lab/targets/stm32h743/build/validation_AMP_0.json
"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import math
import struct
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "dsp-lab"

# Protocol constants mirrored from include/protocol.h.
MAGIC = 0x314D5041
VERSION = 1
HEADER_SIZE = 20
MAX_PAYLOAD = 8192
BLOCK_BYTES = 512
FRAMES = 64
SCALARS = 128

MSG_PING = 0x01
MSG_INFO = 0x02
MSG_LOAD = 0x03
MSG_INIT = 0x04
MSG_PROCESS = 0x05
MSG_PARAMS = 0x06
MSG_RESET = 0x07
MSG_UNLOAD = 0x08
MSG_GET_FAULT = 0x09
MSG_SET_CONTROL = 0x0A
MSG_DIAG = 0x0B
MSG_SELFTEST = 0x0C
MSG_GET_PARAM = 0x0D
MSG_PING_REPLY = 0x81
MSG_INFO_REPLY = 0x82
MSG_LOAD_REPLY = 0x83
MSG_INIT_REPLY = 0x84
MSG_PROCESS_REPLY = 0x85
MSG_PARAMS_REPLY = 0x86
MSG_RESET_REPLY = 0x87
MSG_UNLOAD_REPLY = 0x88
MSG_FAULT_REPLY = 0x89
MSG_FAULT_EVENT = 0x8A
MSG_CONTROL_REPLY = 0x8B
MSG_DIAG_REPLY = 0x8C
MSG_SELFTEST_REPLY = 0x8D
MSG_PARAM_REPLY = 0x8E
MSG_ERROR_REPLY = 0x8F

# Explicit request -> reply table, mirrored from include/protocol.h.
# The M1.6 additions do NOT follow request|0x80: 0x8A is reserved for the
# asynchronous fault event, so SET_CONTROL/DIAG/SELFTEST/GET_PARAM reply with
# 0x8B/0x8C/0x8D/0x8E.  Unknown requests and pre-dispatch failures use 0x8F.
REQUEST_REPLIES = {
    MSG_PING: MSG_PING_REPLY,
    MSG_INFO: MSG_INFO_REPLY,
    MSG_LOAD: MSG_LOAD_REPLY,
    MSG_INIT: MSG_INIT_REPLY,
    MSG_PROCESS: MSG_PROCESS_REPLY,
    MSG_PARAMS: MSG_PARAMS_REPLY,
    MSG_RESET: MSG_RESET_REPLY,
    MSG_UNLOAD: MSG_UNLOAD_REPLY,
    MSG_GET_FAULT: MSG_FAULT_REPLY,
    MSG_SET_CONTROL: MSG_CONTROL_REPLY,
    MSG_DIAG: MSG_DIAG_REPLY,
    MSG_SELFTEST: MSG_SELFTEST_REPLY,
    MSG_GET_PARAM: MSG_PARAM_REPLY,
}


def reply_type_for(request_type: int) -> int:
    return REQUEST_REPLIES.get(request_type, MSG_ERROR_REPLY)

STATUS_NAMES = {
    0: "OK", 1: "UNKNOWN_CMD", 2: "BAD_LENGTH", 3: "UNKNOWN_MODEL",
    4: "BAD_PAYLOAD", 5: "NOT_LOADED", 6: "NOT_READY", 7: "CRC",
    8: "BUSY", 9: "FAULT", 10: "TIMEOUT", 11: "VERSION", 12: "INTERNAL",
    13: "BAD_PARAM",
}

PHASE_NAMES = {
    0: "boot", 1: "idle", 2: "load", 3: "init", 4: "process",
    5: "params", 6: "reset", 7: "unload", 8: "service",
}
FAULT_KIND_NAMES = {
    0: "none", 1: "hardfault", 2: "memmanage", 3: "busfault",
    4: "usagefault", 5: "default",
}

CLOCK_FLAGS = {
    0: "fallback", 1: "pll_locked", 2: "overdrive", 3: "readback",
    4: "ldo", 5: "hsi", 6: "rev_gated", 7: "conservative",
    8: "hse", 9: "vos_ok",
}
STATUS_FLAGS = {0: "dwt_ok", 1: "uart_ready", 2: "fault_latched",
                3: "assets_present", 4: "stack_ok"}

CFSR_BITS = [
    (0, "IACCVIOL"), (1, "DACCVIOL"), (3, "MUNSTKERR"), (4, "MSTKERR"),
    (5, "MLSPERR"), (7, "MMARVALID"),
    (8, "IBUSERR"), (9, "PRECISERR"), (10, "IMPRECISERR"), (11, "UNSTKERR"),
    (12, "STKERR"), (13, "LSPERR"), (15, "BFARVALID"),
    (16, "UNDEFINSTR"), (17, "INVSTATE"), (18, "INVPC"), (19, "NOCP"),
    (20, "UNALIGNED"), (24, "DIVBYZERO"),
]


class ProtocolError(Exception):
    pass


class DeviceTimeout(TimeoutError):
    pass


class DeviceError(Exception):
    def __init__(self, status: int, detail: int = 0, message: str = ""):
        self.status = status
        self.detail = detail
        self.message = message
        super().__init__(f"device status {status} ({STATUS_NAMES.get(status, '?')}): "
                         f"{message} (detail={detail})")


class DeviceFault(Exception):
    def __init__(self, frame: dict):
        self.frame = frame
        self.fault = decode_fault(frame["payload"])
        super().__init__("device reported a fault: "
                         f"{FAULT_KIND_NAMES.get(self.fault.get('kind', 0), '?')} "
                         f"pc={self.fault.get('pc', 0):#x} phase={self.fault.get('phase_name')}")


# ---------------------------------------------------------------------------
# CRC, framing, parsing
# ---------------------------------------------------------------------------
def crc32(data: bytes) -> int:
    return binascii.crc32(data) & 0xFFFFFFFF


def encode_frame(message_type: int, sequence: int, payload: bytes = b"",
                 status: int = 0) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ProtocolError(f"payload too large: {len(payload)}")
    header = struct.pack("<IBBBBIHH", MAGIC, VERSION, message_type, status, 0,
                         sequence & 0xFFFFFFFF, len(payload), 0)
    frame = header + struct.pack("<I", crc32(header + payload)) + payload
    return frame


def decode_frame(data: bytes) -> dict:
    if len(data) < HEADER_SIZE:
        raise ProtocolError("short frame")
    magic, version, message_type, status, flags, sequence, length, reserved = \
        struct.unpack_from("<IBBBBIHH", data, 0)
    if magic != MAGIC:
        raise ProtocolError("bad magic")
    if version != VERSION:
        raise ProtocolError(f"bad version {version}")
    if len(data) != HEADER_SIZE + length:
        raise ProtocolError("length mismatch")
    stored = struct.unpack_from("<I", data, 16)[0]
    computed = crc32(data[:16] + data[20:])
    if stored != computed:
        raise ProtocolError("CRC mismatch")
    return dict(version=version, type=message_type, status=status, flags=flags,
                seq=sequence, length=length, payload=bytes(data[20:20 + length]),
                raw=bytes(data))


class FrameParser:
    """Byte-stream parser with magic resynchronisation and CRC rejection."""

    def __init__(self):
        self.buffer = bytearray()
        self.bad_frames = 0

    def reset(self):
        self.buffer.clear()

    def feed(self, data: bytes) -> list[dict]:
        self.buffer.extend(data)
        frames = []
        while True:
            if len(self.buffer) < 4:
                break
            if struct.unpack_from("<I", self.buffer, 0)[0] != MAGIC:
                del self.buffer[0]
                continue
            if len(self.buffer) < HEADER_SIZE:
                break
            version = self.buffer[4]
            length = struct.unpack_from("<H", self.buffer, 12)[0]
            if version != VERSION or length > MAX_PAYLOAD:
                del self.buffer[0]
                continue
            total = HEADER_SIZE + length
            if len(self.buffer) < total:
                break
            raw = bytes(self.buffer[:total])
            del self.buffer[:total]
            try:
                frames.append(decode_frame(raw))
            except ProtocolError:
                self.bad_frames += 1
        return frames


def decode_error(payload: bytes) -> tuple[int, str]:
    if len(payload) < 4:
        return 0, ""
    detail = struct.unpack_from("<I", payload, 0)[0]
    message = payload[4:32].split(b"\x00", 1)[0].decode("ascii", "replace")
    return detail, message


def decode_ping(payload: bytes) -> dict:
    if len(payload) != 8:
        raise ProtocolError("PING reply length")
    uptime, protocol = struct.unpack_from("<II", payload, 0)
    return dict(uptime_ms=uptime, protocol=protocol)


def decode_info(payload: bytes) -> dict:
    if len(payload) != 160:
        raise ProtocolError(f"INFO reply length {len(payload)}")
    if struct.unpack_from("<I", payload, 0)[0] != 0x4F464E49:
        raise ProtocolError("INFO magic")
    info = dict(
        protocol=struct.unpack_from("<H", payload, 4)[0],
        firmware=struct.unpack_from("<H", payload, 6)[0],
        build_crc=struct.unpack_from("<I", payload, 8)[0],
        build_id=payload[12:32].split(b"\x00", 1)[0].decode("ascii", "replace"),
        asset_id=payload[32:52].split(b"\x00", 1)[0].decode("ascii", "replace"),
        sysclk_hz=struct.unpack_from("<I", payload, 52)[0],
        hclk_hz=struct.unpack_from("<I", payload, 56)[0],
        pclk2_hz=struct.unpack_from("<I", payload, 60)[0],
        clock_flags=struct.unpack_from("<I", payload, 64)[0],
        state_base=struct.unpack_from("<I", payload, 68)[0],
        state_size=struct.unpack_from("<I", payload, 72)[0],
        overlay_base=struct.unpack_from("<I", payload, 76)[0],
        overlay_size=struct.unpack_from("<I", payload, 80)[0],
        loaded_model=struct.unpack_from("<H", payload, 84)[0],
        asset_count=struct.unpack_from("<H", payload, 86)[0],
        uptime_ms=struct.unpack_from("<I", payload, 88)[0],
        init_total=struct.unpack_from("<I", payload, 92)[0],
        process_total=struct.unpack_from("<I", payload, 96)[0],
        init_min=struct.unpack_from("<I", payload, 100)[0],
        init_median=struct.unpack_from("<I", payload, 104)[0],
        init_p95=struct.unpack_from("<I", payload, 108)[0],
        init_p99=struct.unpack_from("<I", payload, 112)[0],
        init_max=struct.unpack_from("<I", payload, 116)[0],
        process_min=struct.unpack_from("<I", payload, 120)[0],
        process_median=struct.unpack_from("<I", payload, 124)[0],
        process_p95=struct.unpack_from("<I", payload, 128)[0],
        process_p99=struct.unpack_from("<I", payload, 132)[0],
        process_max=struct.unpack_from("<I", payload, 136)[0],
        process_cycles_per_frame=struct.unpack_from("<I", payload, 140)[0],
        fault_valid=struct.unpack_from("<I", payload, 144)[0],
        fault_kind=struct.unpack_from("<I", payload, 148)[0],
        reset_count=struct.unpack_from("<I", payload, 152)[0],
        status_flags=struct.unpack_from("<I", payload, 156)[0],
    )
    info["clock_flag_names"] = [name for bit, name in CLOCK_FLAGS.items()
                                if info["clock_flags"] & (1 << bit)]
    info["status_flag_names"] = [name for bit, name in STATUS_FLAGS.items()
                                 if info["status_flags"] & (1 << bit)]
    info["clock_fallback"] = bool(info["clock_flags"] & 1)
    info["dwt_ok"] = bool(info["status_flags"] & 1)
    info["loaded_model_name"] = None
    return info


def decode_load(payload: bytes) -> dict:
    if len(payload) != 64:
        raise ProtocolError("LOAD reply length")
    return dict(
        model_id=struct.unpack_from("<H", payload, 0)[0],
        parameter_count=struct.unpack_from("<H", payload, 2)[0],
        size=struct.unpack_from("<I", payload, 4)[0],
        crc32=struct.unpack_from("<I", payload, 8)[0],
        sha256=payload[12:44].hex(),
        init=struct.unpack_from("<I", payload, 44)[0],
        process=struct.unpack_from("<I", payload, 48)[0],
        patches=struct.unpack_from("<I", payload, 52)[0],
        descriptor_magic=struct.unpack_from("<I", payload, 56)[0],
        original_size=struct.unpack_from("<I", payload, 60)[0],
    )


def decode_init(payload: bytes) -> dict:
    if len(payload) != 8:
        raise ProtocolError("INIT reply length")
    cycles, state = struct.unpack_from("<II", payload, 0)
    return dict(init_cycles=cycles, state_base=state)


def decode_params(payload: bytes) -> dict:
    if len(payload) != 8:
        raise ProtocolError("PARAMS reply length")
    cycles, state = struct.unpack_from("<II", payload, 0)
    return dict(update_cycles=cycles, state_base=state)


def decode_diag(payload: bytes) -> dict:
    if len(payload) != 288:
        raise ProtocolError(f"DIAG reply length {len(payload)}")
    if struct.unpack_from("<I", payload, 0)[0] != 0x47414944:
        raise ProtocolError("DIAG magic")
    keys = (
        "rev_id", "dev_id", "sysclk_hz", "hclk_hz", "pclk1_hz", "pclk2_hz",
        "pclk4_hz", "clock_flags", "fallback_reason", "pll_m", "pll_n",
        "pll_p", "pll_q", "pll_r", "pll_ref_hz", "pll_vco_hz",
        "flash_latency", "flash_wrhighfreq", "vos_configured", "vos_actual",
        "overdrive", "mpu_regions", "stack_size", "stack_high_water",
        "stack_free", "stack_ok", "boot_checks", "boot_failures",
        "boot_flags", "dwt_ok", "asset_count", "loaded_model",
        "initialized", "param_generation", "control_generation",
        "state_crc32", "last_init_cycles", "last_process_cycles",
        "last_update_cycles", "uptime_ms", "reset_count", "heap_bytes",
        "overlay_base", "overlay_size", "state_base", "state_size",
    )
    values = struct.unpack_from(f"<{len(keys)}I", payload, 8)
    diag = dict(zip(keys, values))
    diag["build_id"] = payload[192:224].split(b"\x00", 1)[0].decode(
        "ascii", "replace")
    diag["asset_id"] = payload[224:256].split(b"\x00", 1)[0].decode(
        "ascii", "replace")
    diag["cache_ccr"] = struct.unpack_from("<I", payload, 256)[0]
    diag["cache_enabled"] = bool(struct.unpack_from("<I", payload, 260)[0])
    diag["cpacr"] = struct.unpack_from("<I", payload, 264)[0]
    diag["fpu_ok"] = bool(struct.unpack_from("<I", payload, 268)[0])
    diag["dwt_ok_confirm"] = bool(struct.unpack_from("<I", payload, 272)[0])
    diag["iwdg_ok"] = bool(struct.unpack_from("<I", payload, 276)[0])
    diag["performance_clock"] = bool(struct.unpack_from("<I", payload, 280)[0])
    diag["clock_readback_ok"] = bool(struct.unpack_from("<I", payload, 284)[0])
    diag["clock_flag_names"] = [name for bit, name in CLOCK_FLAGS.items()
                                if diag["clock_flags"] & (1 << bit)]
    diag["physical_execution_claimed"] = False
    return diag


def decode_selftest(payload: bytes) -> dict:
    if len(payload) != 128:
        raise ProtocolError(f"SELFTEST reply length {len(payload)}")
    magic, checks, failures, flags, cycles = struct.unpack_from("<5I", payload, 0)
    if magic != 0x54534554:
        raise ProtocolError("SELFTEST magic")
    details = list(struct.unpack_from("<27I", payload, 20))
    return dict(magic=magic, checks=checks, failures=failures, flags=flags,
                cycles=cycles, details=details, passed=failures == 0)


def decode_param(payload: bytes) -> dict:
    if len(payload) != 40:
        raise ProtocolError("PARAM reply length")
    model_id, index, maximum, default, flags = struct.unpack_from("<HHHHI", payload, 0)
    return dict(model_id=model_id, index=index, max=maximum, default=default,
                flags=flags,
                name=payload[12:40].split(b"\x00", 1)[0].decode("ascii", "replace"))


def decode_fault(payload: bytes) -> dict:
    if len(payload) not in (64, 72):
        raise ProtocolError("fault payload length")
    names = ("valid", "kind", "pc", "lr", "sp", "xpsr", "cfsr", "hfsr",
             "mmfar", "bfar", "active_model", "phase", "first", "exc_return",
             "fault_count", "frame_pointer", "frame_valid", "frame_extended")
    count = len(payload) // 4
    values = list(struct.unpack_from(f"<{count}I", payload, 0))
    fault = dict(zip(names[:count], values))
    fault.setdefault("frame_valid", None)
    fault.setdefault("frame_extended", None)
    fault["kind_name"] = FAULT_KIND_NAMES.get(fault["kind"], "?")
    fault["phase_name"] = PHASE_NAMES.get(fault["phase"], "?")
    fault["cfsr_flags"] = [name for bit, name in CFSR_BITS
                           if fault["cfsr"] & (1 << bit)]
    fault["hardfault_forced"] = bool(fault["hfsr"] & (1 << 30))
    return fault


def decode_process(payload: bytes) -> dict:
    if len(payload) < 8:
        raise ProtocolError("PROCESS reply short")
    blocks, reserved, output_crc = struct.unpack_from("<HHI", payload, 0)
    expected = 8 + blocks * (4 + BLOCK_BYTES)
    if len(payload) != expected:
        raise ProtocolError(f"PROCESS reply length {len(payload)} != {expected}")
    samples = []
    cycles = []
    for index in range(blocks):
        offset = 8 + index * (4 + BLOCK_BYTES)
        cycles.append(struct.unpack_from("<I", payload, offset)[0])
        samples.append(payload[offset + 4:offset + 4 + BLOCK_BYTES])
    return dict(blocks=blocks, output_crc32=output_crc, cycles=cycles,
                samples=samples)


# ---------------------------------------------------------------------------
# Transports and device client
# ---------------------------------------------------------------------------
class SerialTransport:
    def __init__(self, port: str, baud: int, read_timeout: float = 0.05):
        try:
            import serial  # type: ignore
        except ImportError as error:
            raise RuntimeError(
                "pyserial is not installed; install it with "
                "`python -m pip install pyserial` or run --self-test") from error
        self.serial = serial.Serial(port=port, baudrate=baud,
                                    timeout=read_timeout, write_timeout=2.0)
        self.serial.reset_input_buffer()

    def write(self, data: bytes):
        self.serial.write(data)
        self.serial.flush()

    def read(self) -> bytes:
        waiting = self.serial.in_waiting
        if waiting == 0:
            return b""
        return self.serial.read(min(waiting, 8192))

    def reset_input_buffer(self):
        self.serial.reset_input_buffer()

    def close(self):
        self.serial.close()


class DeviceClient:
    def __init__(self, transport, timeout: float = 15.0, retries: int = 3):
        self.transport = transport
        self.parser = FrameParser()
        self.sequence = 0
        self.fault_events: list[dict] = []
        self.timeout = timeout
        self.retries = retries

    def next_sequence(self) -> int:
        self.sequence = (self.sequence % 0xFFFFFFFF) + 1
        return self.sequence

    def transact(self, message_type: int, payload: bytes = b"",
                 timeout: float | None = None, retries: int | None = None,
                 reply_type: int | None = None) -> dict:
        timeout = self.timeout if timeout is None else timeout
        retries = self.retries if retries is None else retries
        sequence = self.next_sequence()
        request = encode_frame(message_type, sequence, payload)
        reply_type = reply_type_for(message_type) if reply_type is None else reply_type
        last_error: Exception | None = None
        for attempt in range(max(1, retries)):
            if attempt:
                self.transport.reset_input_buffer()
                self.parser.reset()
            self.transport.write(request)
            try:
                frame = self._wait_for(reply_type, sequence, timeout)
            except DeviceTimeout as error:
                last_error = error
                continue
            if frame["status"] != 0:
                detail, message = decode_error(frame["payload"])
                raise DeviceError(frame["status"], detail, message)
            return frame
        raise DeviceTimeout(
            f"no reply to message {message_type:#x} after {retries} attempts: {last_error}")

    def _wait_for(self, reply_type: int, sequence: int, timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            data = self.transport.read()
            if data:
                for frame in self.parser.feed(data):
                    if frame["type"] == MSG_FAULT_EVENT:
                        self.fault_events.append(frame)
                        raise DeviceFault(frame)
                    if frame["seq"] == sequence and frame["type"] == reply_type:
                        return frame
            else:
                time.sleep(0.001)
        raise DeviceTimeout(f"timeout waiting for {reply_type:#x} seq {sequence}")

    def ping(self) -> dict:
        frame = self.transact(MSG_PING, b"")
        return decode_ping(frame["payload"])

    def info(self) -> dict:
        frame = self.transact(MSG_INFO, b"")
        return decode_info(frame["payload"])

    def load(self, model_id: int) -> dict:
        frame = self.transact(MSG_LOAD, struct.pack("<H", model_id))
        return decode_load(frame["payload"])

    def init(self, params: list[int], tempo: int) -> dict:
        payload = struct.pack("<15H", *params) + struct.pack("<H", tempo)
        frame = self.transact(MSG_INIT, payload)
        return decode_init(frame["payload"])

    def params(self, params: list[int], tempo: int) -> dict:
        payload = struct.pack("<15H", *params) + struct.pack("<H", tempo)
        frame = self.transact(MSG_PARAMS, payload)
        return decode_params(frame["payload"])

    def set_control(self, enable: int, bypass: int, tempo: int) -> dict:
        payload = struct.pack("<BBH", enable, bypass, tempo)
        frame = self.transact(MSG_SET_CONTROL, payload,
                              reply_type=MSG_CONTROL_REPLY)
        return dict(ok=True)

    def diag(self) -> dict:
        frame = self.transact(MSG_DIAG, b"", reply_type=MSG_DIAG_REPLY)
        return decode_diag(frame["payload"])

    def selftest(self, groups: int = 0) -> dict:
        payload = struct.pack("<I", groups) if groups else b""
        frame = self.transact(MSG_SELFTEST, payload,
                              timeout=max(self.timeout, 30.0),
                              reply_type=MSG_SELFTEST_REPLY)
        return decode_selftest(frame["payload"])

    def get_param(self, model_id: int, index: int) -> dict:
        frame = self.transact(MSG_GET_PARAM, struct.pack("<HB", model_id, index),
                              reply_type=MSG_PARAM_REPLY)
        return decode_param(frame["payload"])

    def process(self, blocks: list[bytes]) -> dict:
        payload = b"".join(blocks)
        frame = self.transact(MSG_PROCESS, payload)
        return decode_process(frame["payload"])

    def reset(self):
        return self.transact(MSG_RESET, b"")

    def unload(self):
        return self.transact(MSG_UNLOAD, b"")

    def get_fault(self) -> dict:
        frame = self.transact(MSG_GET_FAULT, b"")
        return decode_fault(frame["payload"])

    def close(self):
        self.transport.close()


class LoopbackTransport:
    """Self-test-only transport: answers PING and echoes nothing else."""

    def __init__(self):
        self.output = bytearray()

    def write(self, data: bytes):
        for frame in FrameParser().feed(data):
            if frame["type"] == MSG_PING:
                reply = encode_frame(MSG_PING_REPLY, frame["seq"],
                                     struct.pack("<II", 1234, VERSION))
                self.output.extend(reply)

    def read(self) -> bytes:
        if not self.output:
            return b""
        data = bytes(self.output)
        self.output.clear()
        return data

    def reset_input_buffer(self):
        self.output.clear()

    def close(self):
        pass


class LoopbackTransport:
    """Self-test-only transport: answers PING and echoes nothing else."""

    def __init__(self):
        self.output = bytearray()

    def write(self, data: bytes):
        for frame in FrameParser().feed(data):
            if frame["type"] == MSG_PING:
                reply = encode_frame(MSG_PING_REPLY, frame["seq"],
                                     struct.pack("<II", 1234, VERSION))
                self.output.extend(reply)

    def read(self) -> bytes:
        if not self.output:
            return b""
        data = bytes(self.output)
        self.output.clear()
        return data

    def reset_input_buffer(self):
        self.output.clear()

    def close(self):
        pass


class ReferenceTransport:
    """Firmware-semantics transport used by the hardware-free protocol tests.

    This is deliberately not a loopback: it derives every reply from the same
    explicit request/reply table the firmware uses, caches retransmissions by
    (type, sequence, CRC), and can inject the reserved 0x8A fault event or an
    error status.  A host that guesses request|0x80 therefore fails here in
    exactly the same way it fails against the board.
    """

    def __init__(self):
        self.output = bytearray()
        self.cache: dict[tuple[int, int, bytes], bytes] = {}
        self.handled = 0
        self.error_for: set[int] = set()
        self.fault_on: int | None = None
        self.loaded_model: int | None = None
        self.initialized = False
        self.param_generation = 0
        self.control_generation = 0
        self.state_crc = 0xA5A55A5A
        self.boot_failures = 0
        self.clock_fallback = 0

    def write(self, data: bytes):
        for frame in FrameParser().feed(data):
            if self.fault_on is not None and frame["type"] == self.fault_on:
                payload = bytearray(72)
                struct.pack_into("<16I", payload, 0, 1, 1, 0x08001234,
                                 0x08005678, 0x2001E000, 0x01000000, 0, 0,
                                 0, 0, 0, 4, 1, 0xFFFFFFED, 1, 0x2001E000)
                struct.pack_into("<2I", payload, 64, 1, 0)
                self.output.extend(encode_frame(MSG_FAULT_EVENT, 0, bytes(payload)))
                continue
            key = (frame["type"], frame["seq"], frame["raw"])
            if key in self.cache:
                self.output.extend(self.cache[key])
                continue
            reply = self._reply(frame)
            self.handled += 1
            self.cache[key] = reply
            self.output.extend(reply)

    def _error(self, frame, status=2, message=b"error"):
        payload = struct.pack("<I", 0) + message[:28].ljust(28, b"\0")
        return encode_frame(reply_type_for(frame["type"]), frame["seq"],
                            payload, status)

    def _reply(self, frame) -> bytes:
        request = frame["type"]
        sequence = frame["seq"]
        payload = frame["payload"]
        reply_type = reply_type_for(request)
        if reply_type == MSG_ERROR_REPLY:
            return self._error(frame, 1, b"unknown command")
        if request in self.error_for:
            return self._error(frame, 2, b"injected error")

        if request == MSG_PING:
            body = struct.pack("<II", 1234, VERSION)
        elif request == MSG_INFO:
            body = bytearray(160)
            struct.pack_into("<IHH", body, 0, 0x4F464E49, VERSION, 2)
            body[12:12 + len(b"git:reference")] = b"git:reference"
            body[32:32 + len(b"assets:test000")] = b"assets:test000"
            struct.pack_into("<IIII", body, 52, 400000000, 200000000,
                             100000000, 0x0000019B)
            struct.pack_into("<IIII", body, 68, 0x2001B400, 0x1800,
                             0x8000, 0x8000)
            struct.pack_into("<HH", body, 84, 0xFFFF, 1)
            struct.pack_into("<I", body, 88, 42)
            struct.pack_into("<I", body, 156, 0x3)
            body = bytes(body)
        elif request == MSG_DIAG:
            if len(payload) != 0:
                return self._error(frame, 2, b"DIAG takes no payload")
            body = bytearray(288)
            struct.pack_into("<I", body, 0, 0x47414944)
            struct.pack_into("<HH", body, 4, VERSION, 2)
            struct.pack_into("<I", body, 8, 0x2003)       # rev V
            struct.pack_into("<I", body, 12, 0x450)
            struct.pack_into("<I", body, 16, 400000000)   # sysclk
            struct.pack_into("<I", body, 20, 200000000)   # hclk
            struct.pack_into("<I", body, 24, 100000000)
            struct.pack_into("<I", body, 28, 100000000)
            struct.pack_into("<I", body, 32, 100000000)
            struct.pack_into("<I", body, 36, 0x0000019B)  # flags
            struct.pack_into("<I", body, 40, self.clock_fallback)
            struct.pack_into("<I", body, 44, 5)           # m
            struct.pack_into("<I", body, 48, 160)         # n
            struct.pack_into("<I", body, 52, 2)           # p
            struct.pack_into("<I", body, 56, 4)           # q
            struct.pack_into("<I", body, 60, 2)           # r
            struct.pack_into("<I", body, 64, 5000000)     # ref
            struct.pack_into("<I", body, 68, 800000000)   # vco
            struct.pack_into("<I", body, 72, 3)           # latency
            struct.pack_into("<I", body, 76, 2)           # wrhighfreq
            struct.pack_into("<I", body, 80, 2)           # VOS1
            struct.pack_into("<I", body, 84, 2)           # ACTVOS VOS1
            struct.pack_into("<I", body, 88, 0)           # no overdrive
            struct.pack_into("<I", body, 92, 8)           # MPU regions
            struct.pack_into("<I", body, 96, 8192)
            struct.pack_into("<I", body, 100, 1024)
            struct.pack_into("<I", body, 104, 7168)
            struct.pack_into("<I", body, 108, 1)          # stack ok
            struct.pack_into("<I", body, 112, 8)          # boot checks
            struct.pack_into("<I", body, 116, self.boot_failures)
            struct.pack_into("<I", body, 120, 0)
            struct.pack_into("<I", body, 124, 1)          # DWT
            struct.pack_into("<I", body, 128, 1)          # assets
            struct.pack_into("<I", body, 132, self.loaded_model or 0xFFFFFFFF)
            struct.pack_into("<I", body, 136, 1 if self.initialized else 0)
            struct.pack_into("<I", body, 140, self.param_generation)
            struct.pack_into("<I", body, 144, self.control_generation)
            struct.pack_into("<I", body, 148, self.state_crc)
            struct.pack_into("<I", body, 152, 1000)
            struct.pack_into("<I", body, 156, 2000)
            struct.pack_into("<I", body, 160, 30)
            struct.pack_into("<I", body, 164, 50)
            struct.pack_into("<I", body, 168, 0)
            body[192:192 + len(b"git:reference")] = b"git:reference"
            body[224:224 + len(b"assets:test000")] = b"assets:test000"
            struct.pack_into("<I", body, 256, 0x00030000)
            struct.pack_into("<I", body, 260, 1)          # cache
            struct.pack_into("<I", body, 264, 0x00F00000)
            struct.pack_into("<I", body, 268, 1)          # FPU
            struct.pack_into("<I", body, 272, 1)          # DWT confirm
            struct.pack_into("<I", body, 276, 0)          # IWDG disabled
            struct.pack_into("<I", body, 280, 1)          # 400 MHz
            struct.pack_into("<I", body, 284, 1)          # readback
            body = bytes(body)
        elif request == MSG_SELFTEST:
            if len(payload) not in (0, 4):
                return self._error(frame, 2, b"bad SELFTEST length")
            body = bytearray(128)
            struct.pack_into("<5I", body, 0, 0x54534554, 8, 0, 0, 1234)
            struct.pack_into("<27I", body, 20, *range(27))
            body = bytes(body)
        elif request == MSG_LOAD:
            if len(payload) != 2:
                return self._error(frame, 2, b"LOAD wants u16")
            model = struct.unpack_from("<H", payload, 0)[0]
            if model not in (0, 0xFF00):
                return self._error(frame, 3, b"unknown model")
            self.loaded_model = model
            self.initialized = False
            body = bytearray(64)
            struct.pack_into("<HHII", body, 0, model, 15, 4242, 0xDEADBEEF)
            body[12:44] = bytes([0x11]) * 32
            struct.pack_into("<IIIII", body, 44, 0x8001, 0x9001, 0, MAGIC,
                             4242)
            body = bytes(body)
        elif request in (MSG_INIT, MSG_PARAMS):
            if len(payload) != 32:
                return self._error(frame, 2, b"expected 15 params + tempo")
            if self.loaded_model is None:
                return self._error(frame, 5, b"not loaded")
            if request == MSG_INIT:
                self.initialized = True
                body = struct.pack("<II", 1000, 0x2001B400)
            else:
                self.param_generation = (self.param_generation + 1) & 0xFFFFFFFF
                body = struct.pack("<II", 40, 0x2001B400)
        elif request == MSG_PROCESS:
            if not self.initialized or not payload or len(payload) % BLOCK_BYTES:
                return self._error(frame, 6, b"process rejected")
            blocks = len(payload) // BLOCK_BYTES
            body = bytearray(8 + blocks * (4 + BLOCK_BYTES))
            struct.pack_into("<HHI", body, 0, blocks, 0, 0)
            for index in range(blocks):
                offset = 8 + index * (4 + BLOCK_BYTES)
                struct.pack_into("<I", body, offset, 100 + index)
                body[offset + 4:offset + 4 + BLOCK_BYTES] = \
                    payload[index * BLOCK_BYTES:(index + 1) * BLOCK_BYTES]
            body = bytes(body)
        elif request == MSG_GET_PARAM:
            if len(payload) != 3:
                return self._error(frame, 2, b"bad GET_PARAM length")
            model, index = struct.unpack_from("<HB", payload, 0)
            body = bytearray(40)
            struct.pack_into("<HHHHI", body, 0, model, index, 100, 50, 1)
            body[12:18] = b"Volume"
            body = bytes(body)
        elif request == MSG_SET_CONTROL:
            if len(payload) != 4:
                return self._error(frame, 2, b"bad SET_CONTROL length")
            self.control_generation = (self.control_generation + 1) & 0xFFFFFFFF
            body = b""
        elif request == MSG_RESET:
            if len(payload) != 0:
                return self._error(frame, 2, b"RESET takes no payload")
            self.initialized = False
            body = b""
        elif request == MSG_UNLOAD:
            if len(payload) != 0:
                return self._error(frame, 2, b"UNLOAD takes no payload")
            self.loaded_model = None
            self.initialized = False
            body = b""
        elif request == MSG_GET_FAULT:
            body = bytes(72)
        else:
            return self._error(frame, 1, b"unknown command")
        return encode_frame(reply_type, sequence, body, 0)

    def read(self) -> bytes:
        if not self.output:
            return b""
        data = bytes(self.output)
        self.output.clear()
        return data

    def reset_input_buffer(self):
        self.output.clear()

    def close(self):
        pass


# ---------------------------------------------------------------------------
# Deterministic block generator (mirrors runtime/differential.py)
# ---------------------------------------------------------------------------
FLOATS = struct.Struct("<128f")


def noise_block(index: int, seed: int = 0x51A7) -> bytes:
    values = []
    for frame in range(FRAMES):
        n = index * 64 + frame
        left = (((n * 1103515245 + seed) >> 16) & 0x7FFF) / 16384.0 - 1.0
        values.extend((left * 0.35, left * 0.22))
    return FLOATS.pack(*values)


def sine_block(index: int, amplitude: float, frequency: float, phase: float = 0.0,
               right: float = 0.625, rate: int = 44100) -> bytes:
    values = []
    for frame in range(FRAMES):
        sample = amplitude * math.sin(
            2 * math.pi * frequency * (index * 64 + frame) / rate + phase)
        values.extend((sample, sample * right))
    return FLOATS.pack(*values)


def multitone_block(index: int, amplitude: float = 0.25, rate: int = 44100) -> bytes:
    values = []
    tones = (110.0, 431.0, 997.0, 3100.0)
    for frame in range(FRAMES):
        n = index * 64 + frame
        sample = sum(amplitude * math.sin(2 * math.pi * tone * n / rate + tone)
                     for tone in tones) / len(tones)
        values.extend((sample, sample))
    return FLOATS.pack(*values)


def impulse_block() -> bytes:
    values = [0.0] * SCALARS
    values[0], values[1] = 0.5, 0.25
    return FLOATS.pack(*values)


def ramp_block(index: int) -> bytes:
    values = []
    for frame in range(FRAMES):
        n = index * 64 + frame
        left = 0.97 * ((n % 512) / 256.0 - 1.0)
        values.extend((left, left))
    return FLOATS.pack(*values)


def fallback_standard_sequence(count: int) -> list[bytes]:
    blocks = [FLOATS.pack(*([0.0] * SCALARS)), impulse_block()]
    for index in range(max(0, count - 2)):
        phase = index % 6
        if phase == 0:
            blocks.append(sine_block(index, 0.004, 431.0))
        elif phase == 1:
            blocks.append(sine_block(index, 0.35, 431.0))
        elif phase == 2:
            blocks.append(sine_block(index, 0.97, 97.0))
        elif phase == 3:
            blocks.append(multitone_block(index))
        elif phase == 4:
            blocks.append(noise_block(index))
        else:
            blocks.append(ramp_block(index))
    return blocks[:count]


def make_blocks(count: int) -> tuple[list[bytes], str]:
    if count <= 0:
        raise ValueError("--blocks must be positive")
    try:
        sys.path.insert(0, str(LAB))
        from runtime.differential import standard_sequence  # type: ignore
        sequence = standard_sequence(blocks=max(0, count - 2), continuous=False)
        return list(sequence.blocks[:count]), "runtime.differential.standard_sequence/v1"
    except Exception:
        return fallback_standard_sequence(count), "fallback.standard_sequence/v1"


def block_digest(blocks: list[bytes]) -> str:
    digest = hashlib.sha256()
    for block in blocks:
        digest.update(block)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Reference execution through the lab runtime
# ---------------------------------------------------------------------------
def model_defaults(model_id: int) -> list[int]:
    sys.path.insert(0, str(LAB))
    from runtime import Store  # type: ignore
    store = Store(ROOT)
    model = store.describe("AMP", model_id)
    values = [int(parameter["default"]) for parameter in model.get("parameters", [])]
    if len(values) > 15:
        raise ValueError(f"AMP:{model_id} has more than 15 parameters")
    return values + [0] * (15 - len(values))


def compute_reference(model_id: int, blocks: list[bytes]) -> dict:
    sys.path.insert(0, str(LAB))
    from runtime import Store  # type: ignore
    from runtime.instance import Instance  # type: ignore
    from runtime.relocation import RelocatedOverlay, load_manifest  # type: ignore
    manifest_path = LAB / "reports" / "relocation" / "manifests" / f"AMP_{model_id}.json"
    payload_path = LAB / "build" / "overlays" / f"AMP_{model_id}_itcm.bin"
    if not manifest_path.is_file() or not payload_path.is_file():
        raise FileNotFoundError(
            f"missing local manifest/payload for AMP:{model_id}; run "
            f"`python -B dsp-lab/tools/relocate_overlay.py --group AMP --id {model_id} "
            f"--strategy itcm --manifest {manifest_path}`")

    store = Store(ROOT)
    manifest = load_manifest(manifest_path)
    relocated = RelocatedOverlay.build(store, "AMP", model_id, manifest, "itcm")
    payload = payload_path.read_bytes()
    if payload != relocated.code:
        raise ValueError(
            f"{payload_path} does not match the deterministic relocated payload")

    instance = Instance.from_overlay(relocated)
    instance.init()
    outputs = [instance.process_bytes(block) for block in blocks]
    params = model_defaults(model_id)
    tempo = 500
    model = store.describe("AMP", model_id)
    reference = dict(
        schema="ampero-stm32-reference/1",
        model_id=model_id,
        model_name=model["display_name"],
        blocks=len(blocks),
        generator="runtime.differential.standard_sequence/v1",
        generator_sha256=block_digest(blocks),
        params=params,
        tempo=tempo,
        enable=1,
        bypass=0,
        payload_sha256=hashlib.sha256(payload).hexdigest(),
        payload_size=len(payload),
        block_sha256=[hashlib.sha256(output).hexdigest() for output in outputs],
        digest=hashlib.sha256(b"".join(outputs)).hexdigest(),
        output_bytes_b64=base64.b64encode(b"".join(outputs)).decode("ascii"),
        first_samples=list(struct.unpack_from("<8f", outputs[0])) if outputs else [],
        source="unicorn",
    )
    return reference


def compute_synthetic_reference(json_path: Path, blocks: list[bytes]) -> dict:
    """Reference execution of the test-only synthetic overlay (no vendor data)."""
    sys.path.insert(0, str(LAB))
    from runtime.instance import Instance  # type: ignore
    from runtime.overlay import Overlay  # type: ignore

    document = json.loads(json_path.read_text(encoding="utf-8"))
    if document.get("schema") != "ampero-synthetic-asset/1":
        raise ValueError(f"{json_path}: not a synthetic asset description")
    payload_path = Path(document["payload"])
    if not payload_path.is_file():
        raise FileNotFoundError(f"missing synthetic payload {payload_path}")
    payload = payload_path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != document["payload_sha256"]:
        raise ValueError("synthetic payload SHA-256 mismatch")
    name_ptr, init_ptr, process_ptr, magic, next_ptr = struct.unpack_from(
        "<5I", payload, 0)
    if magic != 0x5555AAAA or next_ptr != 0:
        raise ValueError("synthetic descriptor mismatch")
    base = int(document["base"])
    end = base + len(payload)
    if not (base <= name_ptr < end and base <= (init_ptr & ~1) < end and
            base <= (process_ptr & ~1) < end):
        raise ValueError("synthetic descriptor pointer escapes the payload")
    offset = name_ptr - base
    name = payload[offset:payload.find(b"\x00", offset)].decode("ascii", "replace")
    parameters = document["parameters"]
    model = dict(group="AMP", id=int(document["model_id"]), display_name=name,
                 implementation="binary_overlay",
                 parameters=[dict(index=index, name=item["name"],
                                  default=item["default"], max=item["max"])
                             for index, item in enumerate(parameters)],
                 module=dict(group="AMP", id=int(document["model_id"]),
                             size=len(payload), base=base, init=init_ptr,
                             process=process_ptr, name_pointer=name_ptr,
                             embedded_name=name, slot_state_capacity=6144,
                             layout_sdram_capacity=0))
    instance = Instance.from_overlay(
        Overlay(model, memoryview(payload)), sdram=False)
    instance.init()
    outputs = [instance.process_bytes(block) for block in blocks]
    reference = dict(
        schema="ampero-stm32-reference/1",
        model_id=int(document["model_id"]),
        model_name=name,
        blocks=len(blocks),
        generator="runtime.differential.standard_sequence/v1",
        generator_sha256=block_digest(blocks),
        params=[int(item["default"]) for item in parameters],
        tempo=500,
        enable=1,
        bypass=0,
        payload_sha256=hashlib.sha256(payload).hexdigest(),
        payload_size=len(payload),
        block_sha256=[hashlib.sha256(output).hexdigest() for output in outputs],
        digest=hashlib.sha256(b"".join(outputs)).hexdigest(),
        output_bytes_b64=base64.b64encode(b"".join(outputs)).decode("ascii"),
        first_samples=list(struct.unpack_from("<8f", outputs[0])) if outputs else [],
        source="unicorn-synthetic",
    )
    return reference


def save_reference(path: Path, reference: dict, blocks: list[bytes]) -> None:
    reference = dict(reference)
    reference["generator_sha256"] = block_digest(blocks)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reference, indent=2) + "\n", encoding="utf-8")


def load_reference(path: Path, model_id: int, block_count: int,
                   blocks: list[bytes]) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != "ampero-stm32-reference/1":
        raise ValueError(f"{path}: unsupported reference schema")
    if data.get("model_id") != model_id:
        raise ValueError(f"{path}: reference is for AMP:{data.get('model_id')}")
    if data.get("blocks") != block_count:
        raise ValueError(f"{path}: reference has {data.get('blocks')} blocks")
    if data.get("generator_sha256") != block_digest(blocks):
        raise ValueError(f"{path}: reference used different input blocks")
    raw = base64.b64decode(data["output_bytes_b64"])
    if len(raw) != block_count * BLOCK_BYTES:
        raise ValueError(f"{path}: reference output length mismatch")
    data["_outputs"] = [raw[index * BLOCK_BYTES:(index + 1) * BLOCK_BYTES]
                        for index in range(block_count)]
    return data


# ---------------------------------------------------------------------------
# Statistics and comparison
# ---------------------------------------------------------------------------
def percentile(sorted_values: list[int], percent: int) -> int:
    if not sorted_values:
        return 0
    rank = (percent * len(sorted_values) + 99) // 100
    rank = max(1, min(rank, len(sorted_values)))
    return sorted_values[rank - 1]


def cycle_stats(cycles: list[int]) -> dict:
    if not cycles:
        return dict(count=0, min=0, median=0, p95=0, p99=0, max=0,
                    cycles_per_frame=0, samples=[])
    ordered = sorted(cycles)
    median = percentile(ordered, 50)
    return dict(count=len(cycles), min=ordered[0], median=median,
                p95=percentile(ordered, 95), p99=percentile(ordered, 99),
                max=ordered[-1], cycles_per_frame=median // FRAMES,
                samples=list(cycles))


def compare_outputs(reference_outputs: list[bytes], device_outputs: list[bytes]) -> dict:
    common = min(len(reference_outputs), len(device_outputs))
    bit_exact = (len(reference_outputs) == len(device_outputs) and
                 all(reference_outputs[index] == device_outputs[index]
                     for index in range(common)))
    max_error = 0.0
    squared = 0.0
    count = 0
    first_difference = None
    for index in range(common):
        for position, (left, right) in enumerate(zip(
                struct.unpack("<128f", reference_outputs[index]),
                struct.unpack("<128f", device_outputs[index]))):
            difference = abs(left - right)
            max_error = max(max_error, difference)
            squared += difference * difference
            count += 1
            if difference and first_difference is None:
                first_difference = dict(block=index, scalar=position,
                                        reference=left, device=right)
    return dict(bit_exact=bit_exact,
                reference_blocks=len(reference_outputs),
                device_blocks=len(device_outputs),
                blocks_compared=common,
                max_abs_error=max_error,
                rmse=math.sqrt(squared / count) if count else None,
                first_difference=first_difference)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
def run_self_tests() -> dict:
    tests: list[dict] = []

    def check(name: str, function):
        try:
            detail = function()
            if isinstance(detail, str) and detail.startswith("SKIP"):
                tests.append(dict(name=name, status="SKIP", detail=detail))
            else:
                tests.append(dict(name=name, status="PASS", detail=detail))
        except Exception as error:  # self-test reports the exact failure
            tests.append(dict(name=name, status="FAIL", detail=str(error)))

    def test_crc():
        assert crc32(b"123456789") == 0xCBF43926
        assert crc32(b"") == 0
        return "CRC-32 known vectors"

    def test_frame():
        payload = bytes(range(64))
        frame = encode_frame(MSG_INFO, 7, payload)
        decoded = decode_frame(frame)
        assert decoded["type"] == MSG_INFO
        assert decoded["seq"] == 7
        assert decoded["payload"] == payload
        return f"{len(frame)} bytes"

    def test_corrupt():
        frame = bytearray(encode_frame(MSG_PROCESS, 3, b"\x01\x02\x03\x04"))
        frame[-1] ^= 0xFF
        try:
            decode_frame(bytes(frame))
        except ProtocolError:
            return "corruption rejected"
        raise AssertionError("corrupt frame was accepted")

    def test_parser():
        parser = FrameParser()
        first = encode_frame(MSG_PING, 11, b"")
        second = encode_frame(MSG_INFO, 12, bytes(160))
        frames = parser.feed(b"\x00\xAA\x55garbage" + first + b"\xDE\xAD" + second)
        assert [frame["seq"] for frame in frames] == [11, 12]
        return f"{len(frames)} frames after resync"

    def test_layouts():
        assert len(encode_frame(MSG_PING, 1, b"")) == HEADER_SIZE
        assert len(encode_frame(MSG_INFO, 1, bytes(160))) == HEADER_SIZE + 160
        assert len(encode_frame(MSG_PROCESS, 1, bytes(512))) == HEADER_SIZE + 512
        assert len(encode_frame(MSG_GET_FAULT, 1, bytes(64))) == HEADER_SIZE + 64
        return "header/payload lengths"

    def test_generator():
        blocks, source = make_blocks(4)
        assert len(blocks) == 4
        assert len(blocks[0]) == BLOCK_BYTES
        assert blocks[0] == bytes(BLOCK_BYTES)
        assert struct.unpack_from("<2f", blocks[1], 0) == (0.5, 0.25)
        assert len({hashlib.sha256(block).hexdigest() for block in blocks}) == len(blocks)
        return source

    def test_loopback():
        client = DeviceClient(LoopbackTransport())
        try:
            ping = client.ping()
            assert ping["uptime_ms"] == 1234
            assert ping["protocol"] == VERSION
            info_client = DeviceClient(LoopbackTransport())
            assert info_client.sequence == 0
        finally:
            client.close()
        return "PING request/reply through DeviceClient"

    def test_reply_table():
        assert reply_type_for(MSG_PING) == MSG_PING_REPLY
        assert reply_type_for(MSG_SET_CONTROL) == MSG_CONTROL_REPLY
        assert reply_type_for(MSG_DIAG) == MSG_DIAG_REPLY
        assert reply_type_for(MSG_SELFTEST) == MSG_SELFTEST_REPLY
        assert reply_type_for(MSG_GET_PARAM) == MSG_PARAM_REPLY
        assert reply_type_for(0x7E) == MSG_ERROR_REPLY
        # The defect the table prevents: SET_CONTROL|0x80 is the fault event.
        assert (MSG_SET_CONTROL | 0x80) == MSG_FAULT_EVENT
        assert reply_type_for(MSG_SET_CONTROL) != (MSG_SET_CONTROL | 0x80)
        return "13 request/reply pairs, 0x8A reserved"

    def test_reference_flow():
        transport = ReferenceTransport()
        client = DeviceClient(transport, timeout=2.0, retries=1)
        try:
            assert client.ping()["protocol"] == VERSION
            info = client.info()
            assert info["sysclk_hz"] == 400000000
            diag = client.diag()
            assert diag["pll_vco_hz"] == 800000000
            assert diag["fallback_reason"] == 0
            selftest = client.selftest()
            assert selftest["passed"]
            load = client.load(0)
            assert load["model_id"] == 0
            client.init([0] * 15, 500)
            processed = client.process([bytes(BLOCK_BYTES)])
            assert processed["blocks"] == 1
            before = client.diag()["param_generation"]
            client.params([0] * 15, 500)
            after = client.diag()
            assert after["param_generation"] == (before + 1) & 0xFFFFFFFF
            client.set_control(1, 0, 500)
            parameter = client.get_param(0, 0)
            assert parameter["name"] == "Volume"
            assert client.get_fault()["valid"] == 0
            client.reset()
            client.unload()
        finally:
            client.close()
        return "PING->INFO->DIAG->SELFTEST->LOAD->INIT->PROCESS->PARAMS->CONTROL->GET_PARAM->RESET->UNLOAD"

    def test_error_replies():
        transport = ReferenceTransport()
        transport.error_for = {MSG_SET_CONTROL, MSG_DIAG, MSG_SELFTEST,
                               MSG_GET_PARAM}
        client = DeviceClient(transport, timeout=2.0, retries=1)
        try:
            for function in (lambda: client.set_control(1, 0, 500),
                             client.diag, client.selftest,
                             lambda: client.get_param(0, 0)):
                try:
                    function()
                except DeviceError as error:
                    assert error.status == 2, error
                else:
                    raise AssertionError("error reply was treated as success")
            try:
                client.transact(0x7E)
            except DeviceError as error:
                assert error.status == 1, error
            else:
                raise AssertionError("unknown command did not fail")
            try:
                client.transact(MSG_DIAG, b"x")
            except DeviceError as error:
                assert error.status == 2, error
            else:
                raise AssertionError("pre-dispatch length error was accepted")
        finally:
            client.close()
        return "success reply types and matching error reply types"

    def test_fault_event():
        transport = ReferenceTransport()
        transport.loaded_model = 0
        transport.initialized = True
        transport.fault_on = MSG_PROCESS
        client = DeviceClient(transport, timeout=2.0, retries=1)
        try:
            try:
                client.process([bytes(BLOCK_BYTES)])
            except DeviceFault as error:
                assert error.fault["kind_name"] == "hardfault"
            else:
                raise AssertionError("fault event was not raised")
            assert client.fault_events
        finally:
            client.close()
        return "0x8A fault event remains distinct from command replies"

    def test_retransmission():
        transport = ReferenceTransport()
        request = encode_frame(MSG_DIAG, 9, b"")
        transport.write(request)
        first = bytes(transport.output)
        transport.output.clear()
        transport.write(request)
        second = bytes(transport.output)
        assert first == second
        assert transport.handled == 1
        return "cached reply for identical sequence/type/CRC"

    def test_reply_layouts():
        info_payload = bytearray(160)
        struct.pack_into("<IHH", info_payload, 0, 0x4F464E49, VERSION, 1)
        struct.pack_into("<I", info_payload, 8, 0x11223344)
        info_payload[12:12 + 16] = b"git:testbuild000"
        info_payload[32:32 + 15] = b"assets:deadbeef"
        struct.pack_into("<IIII", info_payload, 52,
                         480000000, 240000000, 120000000, 0x2E)
        struct.pack_into("<IIII", info_payload, 68,
                         0x2001B400, 0x1800, 0x8000, 0x8000)
        struct.pack_into("<HH", info_payload, 84, 0, 6)
        struct.pack_into("<I", info_payload, 88, 42)
        struct.pack_into("<I", info_payload, 144, 0)
        struct.pack_into("<I", info_payload, 156, 3)
        info = decode_info(bytes(info_payload))
        assert info["sysclk_hz"] == 480000000
        assert info["state_base"] == 0x2001B400
        assert info["build_id"] == "git:testbuild000"
        assert info["asset_id"] == "assets:deadbeef"
        assert info["asset_count"] == 6
        assert info["dwt_ok"] and info["clock_flag_names"] == ["pll_locked",
                                                              "overdrive",
                                                              "readback",
                                                              "hsi"]

        load_payload = bytearray(64)
        struct.pack_into("<HHII", load_payload, 0, 7, 15, 4242, 0xDEADBEEF)
        load_payload[12:44] = bytes(range(32))
        struct.pack_into("<IIIII", load_payload, 44, 0x8001, 0x9001, 3, MAGIC,
                         4242)
        load = decode_load(bytes(load_payload))
        assert load["model_id"] == 7 and load["size"] == 4242
        assert load["sha256"] == bytes(range(32)).hex()

        init = decode_init(struct.pack("<II", 123456, 0x2001B400))
        assert init["init_cycles"] == 123456
        params = decode_params(struct.pack("<II", 789, 0x2001B400))
        assert params["update_cycles"] == 789

        diag_payload = bytearray(288)
        struct.pack_into("<I", diag_payload, 0, 0x47414944)
        struct.pack_into("<HH", diag_payload, 4, VERSION, 2)
        struct.pack_into("<46I", diag_payload, 8, *(
            [0x2003, 0x450, 480000000, 240000000, 120000000, 120000000,
             120000000, 0x2E, 0,
             4, 30, 1, 10, 2, 16000000, 480000000,
             4, 2, 2, 3, 1, 8, 8192, 512, 7680, 1, 8, 0,
             0x3F, 1, 6, 0, 1, 2, 3, 0xDEADBEEF, 100, 200, 5, 42, 0, 0,
             0x8000, 0x8000, 0x2001B400, 0x1800]))
        diag_payload[192:192 + 10] = b"git:abcdef"
        diag_payload[224:224 + 13] = b"assets:123456"
        struct.pack_into("<5I", diag_payload, 256, 0x00030000, 1, 0x00F00000,
                         1, 1)
        struct.pack_into("<3I", diag_payload, 276, 0, 1, 1)
        diag = decode_diag(bytes(diag_payload))
        assert diag["sysclk_hz"] == 480000000
        assert diag["state_base"] == 0x2001B400
        assert diag["pll_vco_hz"] == 480000000
        assert diag["build_id"] == "git:abcdef"
        assert diag["overdrive"] == 1
        assert "overdrive" in diag["clock_flag_names"]
        assert diag["cache_enabled"] and diag["fpu_ok"]

        selftest_payload = bytearray(128)
        struct.pack_into("<5I", selftest_payload, 0, 0x54534554, 8, 0, 0xF, 1234)
        struct.pack_into("<27I", selftest_payload, 20, *range(27))
        selftest = decode_selftest(bytes(selftest_payload))
        assert selftest["passed"] and selftest["checks"] == 8
        assert selftest["details"][3] == 3

        param_payload = bytearray(40)
        struct.pack_into("<HHHHI", param_payload, 0, 0, 1, 100, 60, 1)
        param_payload[12:18] = b"Tone\x00\x00"
        param = decode_param(bytes(param_payload))
        assert param["name"] == "Tone" and param["max"] == 100

        process_payload = bytearray(8 + 2 * (4 + BLOCK_BYTES))
        struct.pack_into("<HHI", process_payload, 0, 2, 0, 0xCAFEBABE)
        struct.pack_into("<I", process_payload, 8, 111)
        process_payload[12:12 + BLOCK_BYTES] = bytes([0x11]) * BLOCK_BYTES
        struct.pack_into("<I", process_payload, 8 + 4 + BLOCK_BYTES, 222)
        process_payload[8 + 8 + BLOCK_BYTES:8 + 8 + 2 * BLOCK_BYTES] = \
            bytes([0x22]) * BLOCK_BYTES
        processed = decode_process(bytes(process_payload))
        assert processed["blocks"] == 2
        assert processed["cycles"] == [111, 222]
        assert processed["samples"][1][0] == 0x22

        fault_payload = bytearray(64)
        struct.pack_into("<16I", fault_payload, 0, 1, 1, 0x08001234, 0x08005678,
                         0x2001E000, 0x01000000, (1 << 9) | (1 << 15),
                         1 << 30, 0xDEAD, 0xBEEF, 0, 4, 1, 0xFFFFFFFD, 1,
                         0x2001E000)
        fault = decode_fault(bytes(fault_payload))
        assert fault["valid"] == 1 and fault["kind_name"] == "hardfault"
        assert fault["phase_name"] == "process"
        assert "PRECISERR" in fault["cfsr_flags"]
        assert "BFARVALID" in fault["cfsr_flags"]
        return "INFO/LOAD/INIT/PROCESS/FAULT decoder offsets"

    def test_reference():
        try:
            sys.path.insert(0, str(LAB))
            import unicorn  # type: ignore  # noqa: F401
        except Exception as error:
            return f"SKIP: runtime/unicorn unavailable ({error})"
        manifest = LAB / "reports" / "relocation" / "manifests" / "AMP_0.json"
        payload = LAB / "build" / "overlays" / "AMP_0_itcm.bin"
        if not manifest.is_file() or not payload.is_file():
            return "SKIP: local AMP:0 manifest/payload not generated"
        blocks, _ = make_blocks(2)
        reference = compute_reference(0, blocks)
        assert len(base64.b64decode(reference["output_bytes_b64"])) == 2 * BLOCK_BYTES
        assert reference["digest"]
        return f"AMP:0 digest={reference['digest'][:16]}"

    check("crc32", test_crc)
    check("frame_roundtrip", test_frame)
    check("frame_corruption", test_corrupt)
    check("parser_resync", test_parser)
    check("protocol_layouts", test_layouts)
    check("block_generator", test_generator)
    check("client_loopback", test_loopback)
    check("reply_table", test_reply_table)
    check("reference_flow", test_reference_flow)
    check("error_replies", test_error_replies)
    check("fault_event", test_fault_event)
    check("retransmission", test_retransmission)
    check("reply_layouts", test_reply_layouts)
    check("reference_smoke", test_reference)

    passed = sum(1 for test in tests if test["status"] == "PASS")
    skipped = sum(1 for test in tests if test["status"] == "SKIP")
    failed = sum(1 for test in tests if test["status"] == "FAIL")
    return dict(passed=passed, failed=failed, skipped=skipped, tests=tests)


# ---------------------------------------------------------------------------
# Hardware run
# ---------------------------------------------------------------------------
def run_hardware(args, blocks: list[bytes], reference: dict) -> dict:
    transport = SerialTransport(args.port, args.baud)
    client = DeviceClient(transport, timeout=args.timeout, retries=args.retries)
    result: dict[str, Any] = dict(physical_execution=True, port=args.port,
                                  baud=args.baud, amp=args.amp,
                                  blocks=len(blocks))
    fault = None
    try:
        info = client.info()
        result["info"] = info
        result["ping"] = client.ping()
        result["diag"] = client.diag()
        # SELFTEST is part of qualification, not an optional extra.  It runs
        # before LOAD so its overlay test cannot disturb the selected model.
        result["device_selftest"] = client.selftest()

        expected_payload_sha = reference.get("payload_sha256")
        load = client.load(args.amp)
        result["load"] = load
        if expected_payload_sha and load["sha256"] != expected_payload_sha:
            raise AssertionError(
                f"device payload sha {load['sha256'][:16]} != reference "
                f"{expected_payload_sha[:16]}")

        init = client.init(reference["params"], int(reference["tempo"]))
        result["init"] = init
        result["init_cycles"] = init["init_cycles"]

        outputs: list[bytes] = []
        cycles: list[int] = []
        for start in range(0, len(blocks), 8):
            chunk = blocks[start:start + 8]
            processed = client.process(chunk)
            outputs.extend(processed["samples"])
            cycles.extend(processed["cycles"])

        result["device_block_sha256"] = [
            hashlib.sha256(output).hexdigest() for output in outputs]
        result["device_output_digest"] = hashlib.sha256(b"".join(outputs)).hexdigest()
        result["blocks_completed"] = len(outputs)
        result["completed"] = len(outputs) == len(blocks)
        result["process_cycle_stats"] = cycle_stats(cycles)
        result["comparison"] = compare_outputs(reference["_outputs"], outputs)
        result["bit_exact"] = result["comparison"]["bit_exact"]

        # M1.6: PARAMS is a live, state-preserving update.  The state CRC from
        # DIAG must not change across the control-only operation, and the
        # parameter generation counter must advance.  RESET is the explicit
        # full-state reset.
        before = client.diag()
        result["params"] = client.params(reference["params"], int(reference["tempo"]))
        after = client.diag()
        result["param_state_preserved"] = before["state_crc32"] == after["state_crc32"]
        result["param_generation_advanced"] = (
            after["param_generation"] == (before["param_generation"] + 1) & 0xFFFFFFFF)
        result["param_update_cycles"] = result["params"]["update_cycles"]
        result["set_control"] = client.set_control(1, 0, int(reference["tempo"]))
        result["reset"] = client.reset()
        try:
            fault = client.get_fault()
        except DeviceFault as error:
            fault = error.fault
        result["fault"] = fault

        try:
            client.unload()
        except Exception:
            pass
    except DeviceFault as error:
        result["fault"] = error.fault
        result["bit_exact"] = False
        result["error"] = str(error)
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        result["bit_exact"] = False
        try:
            fault = client.get_fault()
        except Exception:
            fault = None
        result["fault"] = fault
    finally:
        try:
            client.close()
        except Exception:
            pass
    return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--amp", type=int, default=0, help="AMP model id (default 0)")
    parser.add_argument("--blocks", type=int, default=8,
                        help="number of deterministic 64-frame blocks (default 8)")
    parser.add_argument("--port", help="serial port, for example COM5 or /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--reference", type=Path,
                        help="reference JSON to use or create")
    parser.add_argument("--synthetic-json", type=Path,
                        help="test-only synthetic asset JSON "
                             "(build_synthetic_overlay.py output)")
    parser.add_argument("--json", type=Path, help="write the full report as JSON")
    parser.add_argument("--self-test", action="store_true",
                        help="run protocol/generator self-tests (no hardware)")
    parser.add_argument("--device-selftest", action="store_true",
                        help="accepted for compatibility; SELFTEST always runs "
                             "in a hardware qualification")
    parser.add_argument("--diagnostic-only", action="store_true",
                        help="allow an HSI/degraded clock and label the run "
                             "DIAGNOSTIC_ONLY instead of qualifying it")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    if args.blocks <= 0:
        parser.error("--blocks must be positive")

    self_test = run_self_tests() if args.self_test else None
    if args.self_test:
        for test in self_test["tests"]:
            print(f"self-test {test['name']}: {test['status']} ({test['detail']})")
        if self_test["failed"]:
            print(f"self-test: FAIL ({self_test['failed']} failed)", file=sys.stderr)
            if not args.port:
                report = dict(schema="ampero-stm32-validation/1",
                              physical_execution=False, self_test=self_test)
                if args.json:
                    args.json.parent.mkdir(parents=True, exist_ok=True)
                    args.json.write_text(json.dumps(report, indent=2) + "\n",
                                         encoding="utf-8")
                return 1
        else:
            print(f"self-test: PASS ({self_test['passed']} passed, "
                  f"{self_test['skipped']} skipped)")

    if not args.port and args.reference is None and args.synthetic_json is None:
        if args.self_test:
            report = dict(schema="ampero-stm32-validation/1",
                          physical_execution=False, self_test=self_test)
            if args.json:
                args.json.parent.mkdir(parents=True, exist_ok=True)
                args.json.write_text(json.dumps(report, indent=2) + "\n",
                                     encoding="utf-8")
            return 0 if not self_test["failed"] else 1
        parser.error("offline reference mode requires --reference; "
                     "use --self-test for a hardware-free check")

    blocks, generator = make_blocks(args.blocks)
    reference_source = "computed"
    if args.synthetic_json is not None:
        try:
            synthetic_document = json.loads(
                args.synthetic_json.read_text(encoding="utf-8"))
            args.amp = int(synthetic_document["model_id"])
        except Exception as error:
            print(f"synthetic asset error: {error}", file=sys.stderr)
            return 1
    try:
        if args.synthetic_json is not None:
            reference = compute_synthetic_reference(args.synthetic_json, blocks)
            reference_source = "computed-synthetic"
            if args.reference is not None and not args.reference.is_file():
                save_reference(args.reference, reference, blocks)
                print(f"wrote reference {args.reference}")
        elif args.reference is not None and args.reference.is_file():
            reference = load_reference(args.reference, args.amp, args.blocks, blocks)
            reference_source = "file"
            if args.verbose:
                print(f"loaded reference {args.reference}")
        else:
            reference = compute_reference(args.amp, blocks)
            reference_source = "computed"
            if args.reference is not None:
                save_reference(args.reference, reference, blocks)
                print(f"wrote reference {args.reference}")
    except Exception as error:
        print(f"reference error: {error}", file=sys.stderr)
        return 1

    if reference["generator_sha256"] != block_digest(blocks):
        print("reference input digest mismatch", file=sys.stderr)
        return 1
    if "params" not in reference or len(reference["params"]) != 15:
        print("reference has no 15-word parameter set", file=sys.stderr)
        return 1
    if not reference.get("_outputs"):
        raw = base64.b64decode(reference["output_bytes_b64"])
        if len(raw) != args.blocks * BLOCK_BYTES:
            print("reference output length mismatch", file=sys.stderr)
            return 1
        reference["_outputs"] = [raw[index * BLOCK_BYTES:(index + 1) * BLOCK_BYTES]
                                 for index in range(args.blocks)]

    print(f"reference AMP:{args.amp} blocks={args.blocks} "
          f"digest={reference['digest']} source={reference_source}")
    if args.verbose:
        print(f"generator={generator} inputs={reference['generator_sha256']}")

    if not args.port:
        report = dict(schema="ampero-stm32-validation/1",
                      physical_execution=False,
                      amp=args.amp, blocks=args.blocks, generator=generator,
                      reference={key: value for key, value in reference.items()
                                 if not key.startswith("_")},
                      self_test=self_test)
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2) + "\n",
                                 encoding="utf-8")
        print("offline reference mode: no hardware was contacted")
        return 0

    result = run_hardware(args, blocks, reference)
    result.update(schema="ampero-stm32-validation/1", generator=generator,
                  reference={key: value for key, value in reference.items()
                             if not key.startswith("_")},
                  self_test=self_test)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    info = result.get("info", {})
    if info:
        print(f"INFO clock={info.get('sysclk_hz')} Hz hclk={info.get('hclk_hz')} Hz "
              f"build={info.get('build_id')} assets={info.get('asset_id')} "
              f"models={info.get('asset_count')}")
        if info.get("clock_fallback"):
            print("WARNING: firmware clock fell back to a safe slower clock")
        if not info.get("dwt_ok"):
            print("WARNING: DWT cycle counter did not run; cycle counts are unavailable")
    if "diag" in result:
        diag = result["diag"]
        print(f"DIAG rev={diag['rev_id']:#x} dev={diag['dev_id']:#x} "
              f"sysclk={diag['sysclk_hz']} pll_vco={diag['pll_vco_hz']} "
              f"latency={diag['flash_latency']} overdrive={diag['overdrive']} "
              f"stack={diag['stack_high_water']}/{diag['stack_size']} B "
              f"cache={int(diag['cache_enabled'])} fpu={int(diag['fpu_ok'])} "
              f"boot_failures={diag['boot_failures']} "
              f"state_crc={diag['state_crc32']:#010x}")
        if diag["pll_vco_hz"] and not (192000000 <= diag["pll_vco_hz"] <= 836000000):
            print("ERROR: PLL VCO outside the documented 192..836 MHz range",
                  file=sys.stderr)
    if "device_selftest" in result:
        test = result["device_selftest"]
        print(f"SELFTEST checks={test['checks']} failures={test['failures']} "
              f"cycles={test['cycles']}")
        if not test["passed"]:
            print("WARNING: on-target self-test reported failures", file=sys.stderr)
    if "param_state_preserved" in result:
        print(f"PARAMS state_preserved="
              f"{'yes' if result['param_state_preserved'] else 'NO'} "
              f"generation_advanced="
              f"{'yes' if result['param_generation_advanced'] else 'NO'} "
              f"update_cycles={result.get('param_update_cycles')}")
        if not (result["param_state_preserved"] and
                result["param_generation_advanced"]):
            print("ERROR: live parameter update did not preserve state or did "
                  "not advance the publication counter", file=sys.stderr)
    if "load" in result:
        load = result["load"]
        print(f"LOAD AMP:{load['model_id']} size={load['size']} "
              f"sha256={load['sha256'][:16]} init={load['init']:#x} "
              f"process={load['process']:#x}")
    if "init_cycles" in result:
        print(f"INIT cycles={result['init_cycles']}")
    if "comparison" in result:
        comparison = result["comparison"]
        print(f"PROCESS blocks={comparison['blocks_compared']} "
              f"bit_exact={'yes' if comparison['bit_exact'] else 'NO'} "
              f"max_abs_error={comparison['max_abs_error']}")
        if comparison["first_difference"]:
            print(f"first difference: {comparison['first_difference']}")
    if "process_cycle_stats" in result:
        stats = result["process_cycle_stats"]
        print(f"cycles min/median/p95/p99/max = {stats['min']}/"
              f"{stats['median']}/{stats['p95']}/{stats['p99']}/{stats['max']} "
              f"cycles_per_frame={stats['cycles_per_frame']}")
    if result.get("fault"):
        fault = result["fault"]
        print(f"FAULT valid={fault.get('valid')} kind={fault.get('kind_name')} "
              f"pc={fault.get('pc', 0):#x} lr={fault.get('lr', 0):#x} "
              f"phase={fault.get('phase_name')} cfsr={fault.get('cfsr', 0):#x} "
              f"flags={','.join(fault.get('cfsr_flags', []))}")
    if result.get("error"):
        print(f"ERROR: {result['error']}", file=sys.stderr)
    control_ok = bool(result.get("param_state_preserved")) and \
        bool(result.get("param_generation_advanced"))
    diag = result.get("diag", {})
    selftest = result.get("device_selftest", {})
    faults = result.get("fault") or {}
    comparison = result.get("comparison") or {}

    clock_ok = (
        diag.get("fallback_reason", 1) == 0 and
        bool(diag.get("clock_readback_ok")) and
        bool(diag.get("performance_clock")) and
        diag.get("sysclk_hz") in (400000000, 480000000) and
        diag.get("hclk_hz") == diag.get("sysclk_hz", 0) // 2 and
        diag.get("pclk2_hz") == diag.get("hclk_hz", 0) // 2 and
        (diag.get("pll_vco_hz") or 0) >= 192000000 and
        (diag.get("pll_vco_hz") or 0) <= 836000000 and
        diag.get("rev_id", 0) not in (0, 0xFFFFFFFF) and
        diag.get("boot_failures", 1) == 0)
    if diag.get("sysclk_hz") == 480000000:
        clock_ok = clock_ok and bool(diag.get("overdrive")) and \
            diag.get("vos_actual") == 3
    else:
        clock_ok = clock_ok and not diag.get("overdrive") and \
            diag.get("vos_actual") == 2
    selftest_ok = bool(selftest.get("passed")) and \
        selftest.get("checks", 0) > 0 and selftest.get("failures", 1) == 0
    dwt_ok = bool(diag.get("dwt_ok")) and bool(diag.get("dwt_ok_confirm"))
    comm_ok = bool(result.get("ping")) and bool(result.get("info")) and \
        bool(diag) and not result.get("error")
    complete = bool(result.get("completed")) and \
        comparison.get("blocks_compared") == result.get("blocks", -1)
    fault_free = faults.get("valid", 0) == 0
    output_ok = bool(comparison.get("bit_exact"))
    stack_ok = bool(diag.get("stack_ok"))
    passed = (output_ok and complete and comm_ok and control_ok and clock_ok and
              selftest_ok and dwt_ok and fault_free and stack_ok)
    if args.diagnostic_only:
        result["qualification"] = "DIAGNOSTIC_ONLY"
        # A diagnostic run proves communication and basic execution; it does
        # not assert the 400/480 MHz performance profile or SELFTEST.
        passed = comm_ok and complete and fault_free
    else:
        result["qualification"] = "HARDWARE_VERIFIED" if passed else "FAILED"
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"checks: clock={clock_ok} selftest={selftest_ok} dwt={dwt_ok} "
          f"comm={comm_ok} complete={complete} output={output_ok} "
          f"params={control_ok} fault_free={fault_free} stack={stack_ok}")
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

