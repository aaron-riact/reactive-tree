from typing import Any, Callable, Iterable, Tuple


class Jump:
    __slots__ = ('end_pos', 'state', 'consumed')

    def __init__(self, end_pos: int, state: Any, consumed: Tuple[Any, ...]):
        self.end_pos = end_pos
        self.state = state
        self.consumed = consumed


class AdaptiveMonoidCache:

    def __init__(self, op: Callable[[Any, Any], Any], identity: Any):
        self.op = op
        self.identity = identity
        self.jump_cache: dict[Tuple[int, Any], Jump] = {}

    def reduce(self, values: Iterable[Any]) -> Any:
        values = tuple(values)
        pos = 0
        state = self.identity

        while pos < len(values):
            key = (pos, state)

            if key in self.jump_cache:
                jump = self.jump_cache[key]

                if values[pos:jump.end_pos] == jump.consumed:
                    pos = jump.end_pos
                    state = jump.state
                    continue

                del self.jump_cache[key]

            start_pos = pos
            start_state = state

            while pos < len(values):
                state = self.op(state, values[pos])
                pos += 1

                if (pos, state) in self.jump_cache:
                    break

            self.jump_cache[(start_pos, start_state)] = Jump(
                pos, state, values[start_pos:pos]
            )

        return state
