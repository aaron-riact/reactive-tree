class Jump:
    def __init__(self,
                 end_pos: int,
                 state,
                 consumed):
        self.end_pos = end_pos
        self.state = state
        self.consumed = consumed

    def __repr__(self):
        return f"Jump({self.consumed} -> {self.end_pos}, {self.state})"


class AdaptiveMonoidCache:

    def __init__(self, op, identity):
        self.op = op
        self.identity = identity

        # (position, running_state) -> Jump
        self.jump_cache = {}

    def reduce(self, values):

        values = tuple(values)

        pos = 0
        state = self.identity

        while pos < len(values):

            print()
            print(f"pos={pos} state={state}")

            key = (pos, state)

            #
            # Can we jump?
            #
            if key in self.jump_cache:

                jump = self.jump_cache[key]

                print("JUMP", jump)

                pos = jump.end_pos
                state = jump.state
                continue

            #
            # No jump.
            #

            print("MISS")

            start_pos = pos
            start_state = state

            #
            # Build until we reconnect.
            #

            while pos < len(values):

                old = state
                state = self.op(state, values[pos])

                print(
                    f"  {old} + {values[pos]} -> {state}"
                )

                pos += 1

                #
                # Have we reached a known jump?
                #

                if (pos, state) in self.jump_cache:
                    print("  RECONNECTED")
                    break

            #
            # Store what we learned.
            #

            self.jump_cache[
                (start_pos, start_state)
            ] = Jump(
                pos,
                state,
                values[start_pos:pos]
            )

        return state
