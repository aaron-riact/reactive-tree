from collections.abc import Callable

class CoalescingCache:
    """Caches associative ops over a sequence, coalescing stable intervals."""

    def __init__(self, op: Callable):
        self.op = op
        self._segs: dict[tuple[int, int], object] = {}   # (i,j) → combined
        self._snap: list | None = None                     # previous values

    def compute(self, xs: list) -> object:
        if not xs:
            raise ValueError("empty")

        # 1. fast path
        if self._snap == xs:
            return self._full()

        # 2. invalidate segments that contain a changed index
        self._evict(xs)

        # 3. left-to-right walk: use cached segments, recompute gaps
        i, n = 0, len(xs)
        parts = []
        while i < n:
            hit = self._find(i)
            if hit:
                start, end, val = hit
                parts.append(val)
                i = end
                continue
            j = i + 1
            cur = xs[i]
            while j < n and not self._find(j):
                cur = self.op(cur, xs[j])
                j += 1
            self._segs[(i, j)] = cur
            parts.append(cur)
            i = j

        # 4. combine parts → final result
        res = parts[0]
        for p in parts[1:]:
            res = self.op(res, p)

        self._coalesce()
        self._snap = list(xs)
        return res

    # ── helpers ──────────────────────────────────────────────

    def _evict(self, xs: list):
        if self._snap is None:
            self._segs.clear()
            return
        changes = {i for i, (a, b) in enumerate(zip(self._snap, xs)) if a != b}
        dirty = {k for k in self._segs for c in changes if k[0] <= c < k[1]}
        for k in dirty:
            del self._segs[k]

    def _find(self, idx: int):
        for (s, e), v in list(self._segs.items()):
            if s == idx:
                return s, e, v
        return None

    def _coalesce(self):
        while True:
            keys = sorted(self._segs)
            merged = False
            for i in range(len(keys) - 1):
                if keys[i][1] == keys[i+1][0]:
                    v = self.op(self._segs[keys[i]], self._segs[keys[i+1]])
                    del self._segs[keys[i]], self._segs[keys[i+1]]
                    self._segs[(keys[i][0], keys[i+1][1])] = v
                    merged = True
                    break
            if not merged:
                break

    def _full(self):
        keys = sorted(self._segs)
        if len(keys) == 1:
            return self._segs[keys[0]]
        vals = [self._segs[k] for k in keys]
        r = vals[0]
        for v in vals[1:]:
            r = self.op(r, v)
        return r

    # ── introspection ────────────────────────────────────────

    def print_cache(self, xs: list | None = None):
        segs = sorted(self._segs)
        if not segs:
            print("  (empty)")
            return
        for s, e in segs:
            label = f"[{s},{e})"
            print(f"  {label:>8}  →  {self._segs[(s, e)]}")
        if xs:
            self._print_bar(segs, xs)

    def _print_bar(self, segs, xs):
        bar, i = [], 0
        for s, e in segs:
            if s > i:
                bar.append((" ", s - i, "…"))   # gap = changed
            bar.append(("▬", e - s, str(self._segs[(s, e)])))
            i = e
        for ch, n, _ in bar:
            print(f"    {ch * n}", end="")
        print()
        for ch, n, lbl in bar:
            mid = max(n // 2, 0)
            print(f"    {' ' * mid}{lbl}{' ' * (n - mid - len(lbl))}", end="")
        print()
