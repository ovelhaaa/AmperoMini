"""Repeat stateful Tweed Lux rendering and exercise live controls."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime import Instance, RATE, Store
from runtime.instance import FLOATS, FRAMES
from benchmark import input_block


def describe():
    store = Store()
    amp = Instance(store, "AMP", 0)
    second = Instance(store, "AMP", 0)
    second.init()
    blocks = [input_block(i) for i in range(128, 256)]
    amp.init()
    baseline = [amp.process_bytes(b) for b in blocks]
    amp.reset()
    repeated = []
    for i, block in enumerate(blocks):
        second.process_bytes(input_block(400 + i))
        repeated.append(amp.process_bytes(block))
    amp.reset()
    controlled = []
    for i, block in enumerate(blocks):
        if i == 32:
            amp.update(friendly={"Volume": 70})
        if i == 64:
            amp.update(enabled=False, bypass=1)
        if i == 80:
            amp.update(enabled=True)
        if i == 96:
            amp.update(bypass=0)
        controlled.append(amp.process_bytes(block))
    diff = max(abs(a - b) for original, other in zip(baseline, repeated)
               for a, b in zip(FLOATS.unpack(original), FLOATS.unpack(other)))
    update_error = max(abs(a - b) for original, changed in zip(baseline[32:64], controlled[32:64])
                       for a, b in zip(FLOATS.unpack(original), FLOATS.unpack(changed)))
    amp.update(raw=[33, 60, 50])
    amp.reset()
    silence = bytes(FLOATS.size)
    count = (5 * RATE + FRAMES - 1) // FRAMES
    stats = hashlib.sha256()
    peak = 0
    for _ in range(count):
        output = amp.process_bytes(silence)
        stats.update(output)
        peak = max(peak, max(map(abs, FLOATS.unpack(output))))
    return dict(
        package_sha256=store.catalog["package_sha256"],
        model=amp.model["display_name"], initial_knobs=[33, 60, 50],
        blocks=len(blocks), repeated_with_other_instance_bit_exact=baseline == repeated,
        max_abs_error=diff, baseline_sha256=hashlib.sha256(b"".join(baseline)).hexdigest(),
        repeated_sha256=hashlib.sha256(b"".join(repeated)).hexdigest(),
        volume_change=dict(block=32, volume=70, max_abs_delta=update_error,
                           prefix_bit_exact=baseline[:32] == controlled[:32]),
        enable_false_passthrough=blocks[64:80] == controlled[64:80],
        reenabled_with_bypass_byte_1_processes=blocks[80:96] != controlled[80:96],
        silence=dict(blocks=count, audio_s=count * FRAMES / RATE, peak=peak, sha256=stats.hexdigest()),
    )


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(describe(), indent=2))
