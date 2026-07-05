"""Benchmark CoalescingCache on a robot kinematic chain.

Chain: 3 stable transforms → 6 joints → 4 stable transforms  (13 total)
Operation: 4×4 matrix multiplication
"""

import time
import random
import contextlib
from itertools import accumulate

import numpy as np

from monoid_cache import CoalescingCache


# ── helpers ──────────────────────────────────────────────────────────

# cost per matmul in µs of artificial delay (0 = real numpy only)
SIMULATED_COST_US = 0

IDENTITY = tuple(float(i == j) for i in range(4) for j in range(4))


def random_matrix() -> tuple[float, ...]:
    """Random 4×4 in row-major tuple form."""
    m = np.eye(4)
    m[:3, :3] = np.random.randn(3, 3) * 0.3
    m[:3, 3] = np.random.randn(3) * 0.5
    return tuple(m.ravel())


def matmul(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, ...]:
    """4×4 matrix multiply via numpy (realistic overhead)."""
    if SIMULATED_COST_US:
        time.sleep(SIMULATED_COST_US / 1_000_000)
    na = np.array(a, dtype=float).reshape(4, 4)
    nb = np.array(b, dtype=float).reshape(4, 4)
    return tuple((na @ nb).ravel())


def to_np(t: tuple[float, ...]) -> np.ndarray:
    return np.array(t, dtype=float).reshape(4, 4)


def all_close(a: tuple, b: tuple) -> bool:
    return all(abs(x - y) < 1e-10 for x, y in zip(a, b))


# ── robot setup ──────────────────────────────────────────────────────

N_STABLE_FRONT = 3   # world → base
N_JOINTS = 6
N_STABLE_BACK = 4    # wrist → TCP
N = N_STABLE_FRONT + N_JOINTS + N_STABLE_BACK  # 13

STABLE_FRONT = [random_matrix() for _ in range(N_STABLE_FRONT)]
STABLE_BACK = [random_matrix() for _ in range(N_STABLE_BACK)]


def build_chain(joint_values: list[tuple]) -> list[tuple]:
    return STABLE_FRONT + joint_values + STABLE_BACK


def random_joints() -> list[tuple]:
    return [random_matrix() for _ in range(N_JOINTS)]


# ── scenarios ────────────────────────────────────────────────────────

def scenario_cartesian(steps: int):
    """Every step, all 6 joints change (e.g. linear move)."""
    for _ in range(steps):
        yield random_joints()


def scenario_single_joint(steps: int):
    """Each step, exactly one joint changes (e.g. joint jog)."""
    joints = random_joints()
    for s in range(steps):
        nxt = list(joints)
        nxt[s % N_JOINTS] = random_matrix()
        yield nxt
        joints = nxt


def scenario_two_joints(steps: int):
    """Two adjacent joints change each step."""
    joints = random_joints()
    for s in range(steps):
        nxt = list(joints)
        i = (s * 2) % (N_JOINTS - 1)
        nxt[i] = random_matrix()
        nxt[i + 1] = random_matrix()
        yield nxt
        joints = nxt


def scenario_mixed(steps: int):
    """Interleaved patterns: cartesian, single, cartesian, two-joint, ..."""
    generators = [
        scenario_cartesian,
        scenario_single_joint,
        scenario_cartesian,
        scenario_two_joints,
    ]
    per = steps // len(generators)
    for gen in generators:
        yield from gen(per)


def scenario_stable(steps: int):
    """No changes at all — pure cache hit."""
    joints = random_joints()
    for _ in range(steps):
        yield list(joints)


# ── benchmarks ───────────────────────────────────────────────────────

def run(scenario_fn, steps: int, label: str):
    cache = CoalescingCache(op=matmul)

    # pre-generate all chains
    chains = [build_chain(joints) for joints in scenario_fn(steps)]

    segments_hist: list[int] = []
    compute_times: list[float] = []
    recompute_times: list[float] = []

    # baseline: no caching (just raw chain multiply each time)
    baseline_times: list[float] = []

    fast_hits = 0
    for batch_idx, chain in enumerate(chains):
        if batch_idx > 0 and chain == chains[batch_idx - 1]:
            fast_hits += 1

        # baseline
        t0 = time.perf_counter_ns()
        expected = None
        for m in chain:
            expected = m if expected is None else matmul(expected, m)
        baseline_times.append(time.perf_counter_ns() - t0)

        # cached
        t0 = time.perf_counter_ns()
        result = cache.compute(chain)
        compute_times.append(time.perf_counter_ns() - t0)

        assert all_close(result, expected), f"mismatch at batch {batch_idx}"

        segments_hist.append(len(cache._segs))

        # fresh matmuls = op counter (reset at top of compute)
        recompute_times.append(cache.ops_done)

    # stats
    first_time = compute_times[0]
    steady = compute_times[1:] if len(compute_times) > 1 else [first_time]
    avg_steady = sum(steady) / len(steady)
    avg_baseline = sum(baseline_times) / len(baseline_times)
    avg_segments = sum(segments_hist) / len(segments_hist)
    final_segments = segments_hist[-1]
    avg_fresh = sum(recompute_times) / len(recompute_times)
    cached = (N - 1) - avg_fresh

    print(f"\n{'=' * 60}")
    print(f"  {label}")
    print(f"{'=' * 60}")
    print(f"  Steps:               {steps}")
    print(f"  Chain length:        {N} transforms")
    print(f"  Fast-path hits:      {fast_hits} / {steps - 1}")
    print(f"  Avg baseline (ns):   {avg_baseline:>8.0f}")
    print(f"  First compute (ns):  {first_time:>8.0f}")
    print(f"  Avg steady (ns):     {avg_steady:>8.0f}")
    print(f"  Speedup vs baseline: {avg_baseline / max(avg_steady, 1):>8.2f}×")
    print(f"  Avg segments:        {avg_segments:>6.1f}")
    print(f"  Final segments:      {final_segments:>6d}")
    print(f"  Matmuls cached:      {cached:>5.1f} / {N - 1}")
    print(f"  Fresh matmuls/call:  {avg_fresh:>5.1f} / {N - 1}")
    return cache, segments_hist, compute_times


# ── main ─────────────────────────────────────────────────────────────

def run_all(header: str, steps: int = 500):
    random.seed(42)
    np.random.seed(42)

    print(f"  Warm-up (1k no-op calls)...", end=" ", flush=True)
    c = CoalescingCache(op=matmul)
    for _ in range(1000):
        c.compute(build_chain(random_joints()))
    print("done\n")

    random.seed(42)
    np.random.seed(42)

    short = {"Cart": "Cartesian", "Sing": "Single", "TwoJ": "Two-joint", "Mixd": "Mixed", "Stab": "Stable"}
    scenarios = [
        ("Cart", scenario_cartesian),
        ("Sing", scenario_single_joint),
        ("TwoJ", scenario_two_joints),
        ("Mixd", scenario_mixed),
        ("Stab", scenario_stable),
    ]
    all_segs = {}
    for key, fn in scenarios:
        _, segs, _ = run(fn, steps, short[key])
        all_segs[key] = segs

    print(f"\n{'=' * 60}")
    print(f"  Segment convergence  [{header}]")
    print(f"{'=' * 60}")
    keys = [k for k, _ in scenarios]
    print(f"  {'Step':>5}" + "".join(f"  {k:>5}" for k in keys))
    for s in [0, 1, 2, 5, 10, 20, 50, 100, 200, 500]:
        if s >= steps:
            break
        if s < len(all_segs[keys[0]]):
            print(f"  {s:>5}" + "".join(f"  {all_segs[k][s]:>5}" for k in keys))
    print()


if __name__ == "__main__":
    SIMULATED_COST_US = 0
    run_all("Real numpy (no artificial delay)")

    SIMULATED_COST_US = 50
    run_all("+ 50 µs delay per matmul")
