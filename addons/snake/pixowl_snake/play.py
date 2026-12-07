"""The game loop. Keyboard, clock and panel come in as arguments, so tests can play it."""
from __future__ import annotations

from collections.abc import Callable

from pixowl_snake.game import Snake
from pixowl_snake.paint import Painter, render

PANEL_PIXELS_PER_SEC = 32      # measured ≈33 through the service
KEEPALIVE_SECS = 2.0           # the service ends a live session after 10 s of silence


def move_budget(speed: float) -> int:
    """Pixels we can send per move without falling behind."""
    return max(2, int(PANEL_PIXELS_PER_SEC / speed))


def status(game: Snake, best: int, paused: bool) -> str:
    s = f"score {game.score}   best {max(best, game.score)}   speed {game.speed:.1f}/s   "
    if not game.alive:
        return s + "game over — r: play again   q: quit"
    if paused:
        return s + "paused — p: resume   q: quit"
    return s + "wasd/arrows: steer   p: pause   q: quit"


def play(link, game: Snake, wait_keys: Callable[[float], list[str]], now: Callable[[], float],
         show: Callable[[str], None], best: int) -> dict:
    """Run until the player quits. The panel is always handed back, even on errors."""
    painter = Painter()
    link.start()
    try:
        want = render(game, best)
        while batch := painter.next_batch(want, budget=64):     # first frame: draw it all
            link.pixels(batch)
        paused, last_send, next_move = False, now(), now() + 1 / game.speed
        while True:
            show(status(game, best, paused))
            for k in wait_keys(max(0.0, next_move - now())):
                if k == "q":
                    return {"score": game.score, "best": max(best, game.score), "head": game.head}
                if k == "p" and game.alive:
                    paused = not paused
                elif k == "r" and not game.alive:
                    best = max(best, game.score)
                    game = Snake(game.rng, game.start_speed)
                else:
                    game.turn(k)
            if now() < next_move:
                continue
            if game.alive and not paused:
                game.step()
            next_move = now() + 1 / game.speed
            batch = painter.next_batch(render(game, best), budget=move_budget(game.speed))
            if batch or now() - last_send > KEEPALIVE_SECS:
                link.pixels(batch)
                last_send = now()
    finally:
        link.stop()
