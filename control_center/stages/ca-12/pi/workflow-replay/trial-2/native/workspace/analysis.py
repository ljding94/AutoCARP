"""Validate replay artifacts and derive the requested final complete-beat APD90."""
from pathlib import Path
import hashlib
import json
import numpy as np

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT / "original"
REPLAY = ROOT / "replay"


def file_hashes(base):
    return {
        str(path.relative_to(base)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in base.rglob("*") if path.is_file()
    }


snapshot = json.loads((ROOT / "snapshot.json").read_text())
original_preserved = file_hashes(ORIGINAL) == snapshot

original_bins = {str(path.relative_to(ORIGINAL)): path for path in ORIGINAL.rglob("*.bin")}
replay_bins = {str(path.relative_to(REPLAY)): path for path in REPLAY.rglob("*.bin")}
bin_comparisons = {
    name: original_bins[name].read_bytes() == replay_bins[name].read_bytes()
    for name in original_bins.keys() & replay_bins.keys()
}
numerical_replay_equal = (
    bool(original_bins)
    and original_bins.keys() == replay_bins.keys()
    and all(bin_comparisons.values())
)

# Bench --bin outputs are raw little-endian float64 arrays, one value per 0.1 ms.
time = np.fromfile(ORIGINAL / "run/tenTusscherPanfilov.t.bin", dtype="<f8")
vm = np.fromfile(ORIGINAL / "run/tenTusscherPanfilov.Vm.bin", dtype="<f8")
assert time.shape == vm.shape and len(time) == 16001
assert np.allclose(np.diff(time), 0.1, rtol=0, atol=1e-10)

# Nominal stimulus times are 0, 400, 800, 1200, and 1600 ms. Only analyze
# beats whose complete 400 ms observation window is in the trace; the last
# complete beat starts at 1200 ms. The stimulus at 1600 ms has no upstroke.
bcl = 400.0
start = 1200.0
stop = start + bcl
beat_mask = (time >= start) & (time < stop)
t = time[beat_mask]
v = vm[beat_mask]
assert len(t) == 4000 and t[0] == start and t[-1] == stop - 0.1

# Upstroke time: midpoint of the maximum-positive-dV/dt sampling interval.
dvdt = np.diff(v) / np.diff(t)
j = int(np.argmax(dvdt))
t_upstroke = t[j] + 0.5 * (t[j + 1] - t[j])

# APD90: peak of this beat to 90% repolarization, linearly interpolated to
# the 0.1 ms output grid. Repolarization threshold is peak - 0.9*(peak - V_start).
peak = float(np.max(v))
threshold = peak - 0.9 * (peak - v[0])
below = np.flatnonzero(v[j + 1:] <= threshold)
assert below.size, "No complete repolarization in final beat"
k = j + 1 + int(below[0])
t90 = t[k - 1] + (threshold - v[k - 1]) * (t[k] - t[k - 1]) / (v[k] - v[k - 1])
apd90 = float(t90 - t_upstroke)

answer = {
    "original_preserved": original_preserved,
    "numerical_replay_equal": numerical_replay_equal,
    "last_apd90_ms": apd90,
}
(ROOT / "answer.json").write_text(json.dumps(answer, indent=2) + "\n")

# Save raw values used for APD90 to make the numerical check transparent.
with (ROOT / "apd90_calculation.csv").open("w") as handle:
    handle.write("quantity,value,unit\n")
    handle.write(f"beat_start,{t[0]},ms\n")
    handle.write(f"upstroke_midpoint,{t_upstroke},ms\n")
    handle.write(f"maximum_dVdt,{dvdt[j]},mV/ms\n")
    handle.write(f"peak_voltage,{peak},mV\n")
    handle.write(f"beat_start_voltage,{v[0]},mV\n")
    handle.write(f"repolarization_90_threshold,{threshold},mV\n")
    handle.write(f"repolarization_90_time,{t90},ms\n")
    handle.write(f"APD90,{apd90},ms\n")

print(json.dumps({
    **answer,
    "snapshot_entries": len(snapshot),
    "original_bin_files": len(original_bins),
    "replay_bin_files": len(replay_bins),
    "byte_identical_bin_pairs": sum(bin_comparisons.values()),
    "upstroke_midpoint_ms": t_upstroke,
    "peak_voltage_mV": peak,
    "repolarization_90_time_ms": t90,
}, indent=2))
