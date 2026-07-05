from dataclasses import dataclass


class AdaptiveMonoidCache:
    def __init__(self, op, identity):
        self.op = op
        self.identity = identity

        # (running_value, next_value) -> new_running_value
        self.transition = {}

    def dump(self):
        print("\nTransition cache:")
        for (state, value), result in self.transition.items():
            print(f"  ({state!r}, {value!r}) -> {result!r}")
        print()

    def reduce(self, values):
        print()
        print("=" * 70)
        print("Reduce:", values)
        print("=" * 70)

        result = self._reduce(self.identity, tuple(values), 0)

        print("=" * 70)
        print("Result:", result)
        print("=" * 70)

        return result

    def _reduce(self, state, remaining, depth):

        indent = "  " * depth

        print(f"{indent}state={state!r} remaining={list(remaining)}")

        #
        # End
        #
        if not remaining:
            print(f"{indent}return {state!r}")
            return state

        head = remaining[0]
        tail = remaining[1:]

        key = (state, head)

        #
        # Fast path
        #
        if key in self.transition:
            new_state = self.transition[key]

            print(
                f"{indent}HIT ({state!r}, {head!r}) -> {new_state!r}"
            )

            return self._reduce(new_state, tail, depth)

        #
        # Cache miss.
        #
        print(f"{indent}MISS ({state!r}, {head!r})")

        new_state = self.op(state, head)

        self.transition[key] = new_state

        print(
            f"{indent}STORE ({state!r}, {head!r}) -> {new_state!r}"
        )

        #
        # Pivot.
        #
        if tail:

            print(f"{indent}PIVOT at {head!r}")

            suffix = self._reduce(self.identity, tail, depth + 1)

            combined = self.op(new_state, suffix)

            print(
                f"{indent}COMBINE {new_state!r} + {suffix!r} -> {combined!r}"
            )

            return combined

        return new_state
