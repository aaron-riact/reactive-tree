from typing import Callable, Dict, Iterable, Tuple, Any


class AdaptiveMonoidCache:
    def __init__(self, op: Callable[[Any, Any], Any], identity: Any):
        self.op = op
        self.identity = identity
        self.cache: Dict[Tuple[Any, ...], Any] = {}

    def dump_cache(self):
        print("\n=== CACHE ===")
        for k in sorted(self.cache.keys(), key=lambda x: (len(x), x)):
            #print(f"{list(k):30} -> {self.cache[k]}")
            print(f"{list(k)} -> {self.cache[k]}")
        print("=============\n")

    def reduce(self, values: Iterable[Any]):
        values = tuple(values)
        print(f"\nReduce {list(values)}")
        result = self._reduce(values, depth=0)
        print(f"Result = {result}")
        return result

    def _reduce(self, seq: Tuple[Any, ...], depth: int):

        indent = "  " * depth

        if seq in self.cache:
            print(f"{indent}HIT  {list(seq)} -> {self.cache[seq]}")
            return self.cache[seq]

        print(f"{indent}MISS {list(seq)}")

        #
        # Empty interval
        #
        if len(seq) == 0:
            return self.identity

        #
        # Single value
        #
        if len(seq) == 1:
            self.cache[seq] = seq[0]
            print(f"{indent}STORE {list(seq)} = {seq[0]}")
            return seq[0]

        #
        # Find longest cached prefix
        #
        prefix_len = 0

        for i in range(len(seq) - 1, 0, -1):
            if seq[:i] in self.cache:
                prefix_len = i
                break

        if prefix_len:

            prefix = seq[:prefix_len]
            suffix = seq[prefix_len:]

            print(f"{indent}Using cached prefix {list(prefix)}")

            left = self.cache[prefix]

            print(f"{indent}Reducing suffix {list(suffix)}")
            right = self._reduce(suffix, depth + 1)

            result = self.op(left, right)

        else:

            #
            # No cached prefix.
            # Peel one value and recursively reduce the tail.
            #

            head = seq[:1]
            tail = seq[1:]

            print(f"{indent}Peel {head[0]}")

            left = self._reduce(head, depth + 1)
            right = self._reduce(tail, depth + 1)

            result = self.op(left, right)

        self.cache[seq] = result

        print(f"{indent}STORE {list(seq)} -> {result}")

        return result
