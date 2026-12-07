"""Snake rules. Pure logic: no drawing, no I/O. Coordinates are in the play field."""
from __future__ import annotations

import random
from collections import deque

FIELD_W, FIELD_H = 32, 25
FIELD_TOP = 7                  # panel rows 0-5: score bar, row 6: a line, rows 7-31: the field
DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
START_SPEED, SPEED_STEP, MAX_SPEED = 6.0, 0.25, 8.0    # moves/s; a move is ~3 pixels ≈ 90 ms on the panel


class Snake:
    def __init__(self, rng: random.Random | None = None, start_speed: float = START_SPEED):
        self.rng = rng or random.Random()
        self.start_speed = start_speed
        mid = FIELD_H // 2
        self.body: deque[tuple[int, int]] = deque([(4, mid), (5, mid), (6, mid)])   # tail … head
        self.dir = "right"
        self.turns: deque[str] = deque()
        self.score = 0
        self.alive = True
        self.food = self._place_food()

    @property
    def head(self) -> tuple[int, int]:
        return self.body[-1]

    @property
    def speed(self) -> float:
        return min(MAX_SPEED, self.start_speed + SPEED_STEP * self.score)

    def turn(self, d: str) -> None:
        """Queue a turn (up to two, so a quick U-turn works). Reversing is ignored."""
        if d not in DIRS or len(self.turns) >= 2:
            return
        last = self.turns[-1] if self.turns else self.dir
        dx, dy = DIRS[d]
        lx, ly = DIRS[last]
        if d != last and (dx, dy) != (-lx, -ly):
            self.turns.append(d)

    def step(self) -> None:
        if not self.alive:
            return
        if self.turns:
            self.dir = self.turns.popleft()
        dx, dy = DIRS[self.dir]
        nx, ny = self.head[0] + dx, self.head[1] + dy
        if not (0 <= nx < FIELD_W and 0 <= ny < FIELD_H):
            self.alive = False
            return
        grow = (nx, ny) == self.food
        blocking = self.body if grow else list(self.body)[1:]      # the tail moves out of the way
        if (nx, ny) in blocking:
            self.alive = False
            return
        self.body.append((nx, ny))
        if grow:
            self.score += 1
            self.food = self._place_food()
        else:
            self.body.popleft()

    def _place_food(self) -> tuple[int, int] | None:
        taken = set(self.body)
        free = [(x, y) for y in range(FIELD_H) for x in range(FIELD_W) if (x, y) not in taken]
        return self.rng.choice(free) if free else None
