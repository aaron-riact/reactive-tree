from collections.abc import Callable

class CoalescingCache:
    """Caches associative ops over a sequence, coalescing stable intervals."""

    def __init__(self, op: Callable):
        self._op_impl = op
        self._segs: dict[tuple[int, int], object] = {}   # (i,j) → combined
        self._snap: list | None = None                     # previous values
        self.ops_done: int = 0                             # matmuls this compute()
        self.op = self._wrap_op

    def _wrap_op(self, a, b):
        self.ops_done += 1
        return self._op_impl(a, b)

    def compute(self, xs: list) -> object:
        if not xs:
            raise ValueError("empty")
        self.ops_done = 0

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
        if not changes:
            return
        new_segs = {}
        for (s, e), v in sorted(self._segs.items()):
            seg_changes = sorted(c for c in changes if s <= c < e)
            if not seg_changes:
                new_segs[(s, e)] = v
                continue
            # keep all unchanged sub-ranges: prefix between changes, suffix after last
            cut = s
            for c in seg_changes:
                if c > cut:
                    cur = self._snap[cut]
                    for i in range(cut + 1, c):
                        cur = self.op(cur, self._snap[i])
                    new_segs[(cut, c)] = cur
                cut = c + 1
            if cut < e:
                cur = self._snap[cut]
                for i in range(cut + 1, e):
                    cur = self.op(cur, self._snap[i])
                new_segs[(cut, e)] = cur
        self._segs = new_segs

    def _find(self, idx: int):
        for (s, e), v in list(self._segs.items()):
            if s == idx:
                return s, e, v
        return None

    def _coalesce(self):
        pass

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
        chars, labels, gap = [], [], False
        for s, e in segs:
            if chars:
                chars.append(" ")
                labels.append(" ")
            chars.append("▬" * (e - s))
            lbl = str(self._segs[(s, e)])
            mid = (e - s) // 2
            padding = max(0, (e - s) - len(lbl))
            pivot = max(0, mid - len(lbl) // 2)
            labels.append(" " * pivot + lbl + " " * (padding - pivot))
        print("    " + "".join(chars))
        print("    " + "".join(labels))
