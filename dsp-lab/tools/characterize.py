"""Measure original Tweed Lux under defined deterministic excitations."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime import Instance, RATE, Store
from runtime.signal_chain import Chain
from runtime.wav import encode
from render import render

TONE_BIN = 79
AMPLITUDES = (0.02, 0.2, 0.9)
VOLUMES = (15, 33, 70)


def inputs(n):
    t = np.arange(n, dtype=np.float64) / RATE
    k = np.arange(n, dtype=np.float64)
    sine = np.sin(2 * np.pi * TONE_BIN * k / n)
    impulse = np.zeros(n)
    impulse[0] = .5
    step = np.where(k >= n // 4, .25, 0)
    duration = n / RATE
    ratio = 10000 / 30
    sweep = .2 * np.sin(2 * np.pi * 30 * duration / math.log(ratio) *
                       (np.exp(t / duration * math.log(ratio)) - 1))
    bins = [7, 19, 41, 79, 163, 337, 683, 1297, 1931]
    multitone = sum(np.sin(2 * np.pi * b * k / n) for b in bins) * (.2 / len(bins))
    return {
        "silence": np.zeros(n), "impulse": impulse, "step": step, "dc": np.full(n, .005),
        "sweep": sweep, "multitone": multitone,
        "noise": np.random.default_rng(81273).uniform(-.2, .2, n),
        "amplitude_ramp": .9 * k / n * sine,
        "bursts_tail": .3 * sine * ((k < n // 2) & ((k // (n // 8)) % 2 == 0)),
        "sine": sine,
    }, bins


def db_ratio(numerator, denominator):
    return 20 * math.log10(numerator / denominator) if numerator > 0 and denominator > 0 else None


def rms(x):
    return float(np.sqrt(np.mean(x * x)))


def harmonic(x, fundamental):
    spectrum = np.fft.rfft(x)
    mag = np.abs(spectrum) * (math.sqrt(2) / len(x))
    harmonics = [float(mag[k * fundamental]) for k in range(2, 11) if k * fundamental < len(mag)-1]
    fit = np.zeros_like(spectrum)
    fit[0], fit[fundamental] = spectrum[0], spectrum[fundamental]
    residual = x - np.fft.irfft(fit, n=len(x))
    base = float(mag[fundamental])
    return dict(fundamental_hz=fundamental * RATE / len(x), fundamental_rms=base,
                harmonics_2_to_10_rms=harmonics,
                thd_db=db_ratio(math.sqrt(sum(v * v for v in harmonics)), base),
                thdn_db=db_ratio(rms(residual), base))


def run(store, name, signal, volume, bins):
    instance = Instance(store, "AMP", 0)
    instance.update(friendly={"Volume": volume})
    instance.init()
    stereo = np.tile(signal[:, None], (1, 2)).reshape(-1)
    out = np.asarray(render(stereo, Chain([("AMP", instance)]), {})).reshape(-1, 2)
    mono = out[:, 0]
    source_rms = rms(signal)
    result = dict(signal=name, frames=len(signal), blocks=instance.block, knobs=instance.values,
                  signature=hashlib.sha256(out.astype("<f4").tobytes()).hexdigest(),
                  input_rms=source_rms, output_rms=rms(mono), peak=float(np.max(np.abs(out))),
                  gain_db=db_ratio(rms(mono), source_rms), mean_left=float(np.mean(mono)),
                  mean_right=float(np.mean(out[:, 1])), lr_difference_rms=rms(mono - out[:, 1]),
                  above_full_scale=int(np.count_nonzero(np.abs(out) > 1.0)),
                  nonfinite=int(np.count_nonzero(~np.isfinite(out))),
                  segment_rms_left=[rms(x) for x in np.array_split(mono, 8)])
    if name == "sine":
        # Input contains two identical periods of analysis; discard the first for settling.
        analysis = mono[len(mono)//2:]
        result.update(harmonic(analysis, TONE_BIN))
    elif name == "multitone":
        source_fft, output_fft = (np.abs(np.fft.rfft(x)) for x in (signal, mono))
        result["magnitude_ratio_at_driven_bins"] = [
            [b * RATE / len(signal), db_ratio(float(output_fft[b]), float(source_fft[b]))] for b in bins]
    elif name == "bursts_tail":
        result["tail_rms_left"] = [rms(x) for x in np.array_split(mono[len(mono)//2:], 4)]
    elif name == "impulse":
        result["peak_frame"] = int(np.argmax(np.abs(mono)))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--frames", type=int, default=8192)
    cli.add_argument("--csv", type=Path)
    cli.add_argument("--demo-input", type=Path, help="write deterministic synthetic stereo WAVE and exit")
    args = cli.parse_args()
    if args.demo_input:
        t = np.arange(88217) / RATE
        signal = .32 * np.sin(2*np.pi*110*t) + .15*np.sin(2*np.pi*164.81*t)
        signal *= np.exp(-3 * (t % .45)) * np.minimum(1.0, 300 * (t % .45))
        stereo = np.column_stack((signal, signal * .7)).reshape(-1)
        args.demo_input.write_bytes(encode(stereo, "float32")[0])
        return
    if args.frames < 4096 or args.frames % 64:
        cli.error("frames must be a multiple of 64 and at least 4096")
    store = Store()
    signals, bins = inputs(args.frames)
    rows = [run(store, name, signal, 33, bins) for name, signal in signals.items() if name != "sine"]
    for volume in VOLUMES:
        for amplitude in AMPLITUDES:
            row = run(store, "sine", np.tile(signals["sine"] * amplitude, 2), volume, bins)
            row["nominal_amplitude"] = amplitude
            rows.append(row)
    source = store.describe("AMP", 0)
    report = dict(package_sha256=store.catalog["package_sha256"],
                  overlay_sha256=source["module"]["sha256"], frames=args.frames, sample_rate=RATE,
                  numpy=np.__version__, results=rows)
    if args.csv:
        fields = ["signal", "nominal_amplitude", "knobs", "input_rms", "output_rms", "gain_db",
                  "peak", "mean_left", "lr_difference_rms", "thd_db", "thdn_db", "above_full_scale"]
        with args.csv.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
