import random

import pytest

pytest.importorskip("pixowl_snake")

from pixowl_snake.game import FIELD_H, FIELD_TOP, FIELD_W, Snake       # noqa: E402
from pixowl_snake.paint import Painter, render                        # noqa: E402
from pixowl_snake.play import play                                    # noqa: E402


def game(**kw):
    return Snake(random.Random(3), **kw)


# ---------------------------------------------------------------- rules
def test_snake_moves_and_cannot_reverse():
    g = game()
    head = g.head
    g.turn("left")                       # starts heading right: reversing is ignored
    g.step()
    assert g.head == (head[0] + 1, head[1])
    g.turn("up"); g.step()
    assert g.head == (head[0] + 1, head[1] - 1)


def test_two_quick_turns_both_count():
    g = game()
    hx, hy = g.head
    g.turn("up"); g.turn("left")         # a U-turn typed faster than one move
    g.step(); g.step()
    assert g.head == (hx - 1, hy - 1)


def test_eating_grows_scores_and_speeds_up():
    g = game()
    g.food = (g.head[0] + 1, g.head[1])
    n, speed = len(g.body), g.speed
    g.step()
    assert g.score == 1 and len(g.body) == n + 1 and g.speed > speed
    assert g.food not in g.body


def test_walls_and_tail_end_the_game():
    g = game()
    while g.alive:
        g.step()
    assert g.head[0] == FIELD_W - 1        # ran into the right wall
    g = game()
    m = g.head[1]
    g.body.clear(); g.body.extend((x, m) for x in range(2, 8))   # 6 long, heading right
    g.turn("down"); g.step(); g.turn("left"); g.step(); g.turn("up"); g.step()
    assert not g.alive                     # curled back into its own body


def test_speed_is_capped_for_the_panel():
    g = game()
    g.score = 500
    assert g.speed <= 8                    # a move costs ~3 pixels ≈ 90 ms on the panel


def test_score_updates_still_fit_at_top_speed():
    from pixowl_snake.play import move_budget
    assert move_budget(8.0) >= 4            # 3 pixels for the move, at least 1 for the score


# ---------------------------------------------------------------- drawing
def test_render_puts_score_on_top_and_the_field_below():
    g = game()
    px = render(g, best=12)
    assert all(0 <= x < 32 and 0 <= y < 32 for x, y in px)
    assert any(y < FIELD_TOP - 1 for _, y in px), "score bar"
    assert all(px.get((x, FIELD_TOP - 1)) for x in range(32)), "a line under the score"
    hx, hy = g.head
    assert (hx, hy + FIELD_TOP) in px and (g.food[0], g.food[1] + FIELD_TOP) in px
    assert FIELD_TOP + FIELD_H == 32


def test_painter_sends_only_changes_field_first_within_budget():
    p = Painter()
    want = {(0, 0): "ffffff", (5, 20): "28e678", (6, 20): "28e678"}
    first = p.next_batch(want, budget=2)
    assert first == [[5, 20, "28e678"], [6, 20, "28e678"]], "game pixels before the score bar"
    assert p.next_batch(want, budget=2) == [[0, 0, "ffffff"]]
    assert p.next_batch(want, budget=2) == []
    want2 = {(0, 0): "ffffff", (6, 20): "28e678", (7, 20): "28e678"}
    assert sorted(p.next_batch(want2, budget=5)) == [[5, 20, "000000"], [7, 20, "28e678"]]


# ---------------------------------------------------------------- the loop
class FakeLink:
    def __init__(self):
        self.log, self.canvas = [], {}

    def start(self):
        self.log.append("start")

    def pixels(self, batch):
        self.log.append(("pixels", len(batch)))
        for x, y, c in batch:
            if c == "000000":
                self.canvas.pop((x, y), None)
            else:
                self.canvas[(x, y)] = c

    def stop(self):
        self.log.append("stop")


class Clock:
    t = 0.0

    def now(self):
        return self.t

    def wait_keys(self, timeout, keys):
        self.t += timeout
        return keys.pop(0) if keys else []


def test_a_scripted_game_draws_ends_and_hands_the_panel_back(tmp_home):
    link, clock = FakeLink(), Clock()
    keys = [[], [], ["up"], [], [], [], [], [], [], ["q"]]
    shown = []
    result = play(link, game(), lambda t: clock.wait_keys(t, keys), clock.now, shown.append, best=0)
    assert link.log[0] == "start" and link.log[-1] == "stop"
    assert any("score" in s for s in shown)
    assert result["score"] == 0
    hx, hy = result["head"]
    assert link.canvas.get((hx, hy + FIELD_TOP)), "the panel ends up matching the game"


def test_the_panel_is_handed_back_even_if_the_game_crashes(tmp_home):
    link, clock = FakeLink(), Clock()

    def boom(timeout):
        raise RuntimeError("terminal went away")
    with pytest.raises(RuntimeError):
        play(link, game(), boom, clock.now, lambda s: None, best=0)
    assert link.log[-1] == "stop"


def test_keys_from_the_terminal():
    from pixowl_snake.term import parse_keys
    assert parse_keys(b"w\x1b[Bad") == ["up", "down", "left", "right"]
    assert parse_keys(b"\x1b[A\x1b[C\x1b[D") == ["up", "right", "left"]
    assert parse_keys(b"WqPr?") == ["up", "q", "p", "r"]


def test_snake_command_explains_itself(capsys):
    from pixowl import cli
    with pytest.raises(SystemExit):
        cli.main(["snake", "--help"])
    out = capsys.readouterr().out
    assert "arrows" in out and "score" in out
