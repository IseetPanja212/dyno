"""Corrects the planner's guesses with what this computer really did.

The planner works from the hardware's published speeds. Every finished test shows how far off that was, so a
small Bayesian linear regression learns the correction from them:

    log(measured / guessed) = a + b * (share of the time spent off the graphics card) + c * log(gigabytes read per token / 8)

It starts from "the planner is right" and moves only as far as the tests justify, so one odd run can't swing it and
the range narrows as tests add up. It is only used if it predicts tests it hasn't seen better than the plain guess does.
"""
from __future__ import annotations

import math
import statistics

PRIOR_SD = (0.30, 0.40, 0.10)  # how far each part of the correction could plausibly be from zero
NOISE_SD, NOISE_WEIGHT = 0.12, 4  # expected scatter between tests, and how many tests that belief is worth
WIDE = 1.28  # standard deviations either side that cover 80% of cases
ODD = (0.45, 2.2)  # measured / guessed outside this means something else was going on, such as the graphics card not being used
ENOUGH = 3  # tests needed before the unseen-test check means anything


def features(slow_share: float, active_bytes: float) -> list[float]:
    return [1.0, slow_share, math.log(max(active_bytes, 1e6) / 8e9)]


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    m = [row[:] + [y] for row, y in zip(a, b)]
    n = len(m)
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                k = m[r][i] / m[i][i]
                m[r] = [x - k * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


class Model:
    def __init__(self, xs: list[list[float]], ys: list[float]):
        self.n = len(xs)
        d = len(PRIOR_SD)
        s2 = NOISE_SD ** 2
        self.a = [[sum(x[i] * x[j] for x in xs) + (s2 / PRIOR_SD[i] ** 2 if i == j else 0) for j in range(d)] for i in range(d)]
        self.w = _solve(self.a, [sum(x[i] * y for x, y in zip(xs, ys)) for i in range(d)]) if xs else [0.0] * d
        left = sum((y - self.mean(x)) ** 2 for x, y in zip(xs, ys))
        self.s2 = (NOISE_WEIGHT * s2 + left) / (NOISE_WEIGHT + self.n)

    def mean(self, x: list[float]) -> float:
        return sum(w * v for w, v in zip(self.w, x))

    def sd(self, x: list[float]) -> float:
        return math.sqrt(self.s2 * (1 + sum(v * u for v, u in zip(x, _solve(self.a, x)))))


def mid(tps: list[float]) -> float:
    return math.sqrt(tps[0] * tps[1])


def _off(log_error: float) -> float:
    """How far off a guess was, in percent, the same whether it was too high or too low."""
    return 100 * (math.exp(abs(log_error)) - 1)


class Learner:
    """tests: [{key, guess: [low, high], measured, slow, active}], one per finished test. Repeats of one setup count once."""

    def __init__(self, tests: list[dict]):
        groups: dict[str, list[dict]] = {}
        self.odd = []
        for t in tests:
            if not t["measured"] or not t["guess"]:
                continue
            (groups.setdefault(t["key"], []) if ODD[0] <= t["measured"] / mid(t["guess"]) <= ODD[1] else self.odd).append(t)
        self.points = []
        for g in groups.values():
            y = statistics.median(math.log(t["measured"] / mid(t["guess"])) for t in g)
            self.points.append({**g[-1], "measured": round(statistics.median(t["measured"] for t in g), 1), "x": features(g[-1]["slow"], g[-1]["active"]), "y": y})
        xs, ys = [p["x"] for p in self.points], [p["y"] for p in self.points]
        self.n = len(xs)
        self.model = Model(xs, ys)
        self.plain_off = self.learned_off = None
        if self.n:
            self.plain_off = statistics.mean(_off(y) for y in ys)
        if self.n >= ENOUGH:  # predict each test from the others only
            self.learned_off = statistics.mean(
                _off(ys[i] - Model(xs[:i] + xs[i + 1:], ys[:i] + ys[i + 1:]).mean(xs[i])) for i in range(self.n))
        self.on = self.n > 0 and (self.learned_off is None or self.learned_off <= self.plain_off)

    def adjust(self, tps: list[float], slow: float, active: float) -> list[float]:
        """The guess after learning, as a range that should hold about 8 times in 10."""
        if not self.on or not tps or not tps[0]:
            return tps
        x = features(slow, active)
        m, r = math.log(mid(tps)) + self.model.mean(x), WIDE * self.model.sd(x)
        return [math.exp(m - r), math.exp(m + r)]

    def card(self) -> dict:
        """What the window says about how good the guesses are."""
        return {"tests": self.n, "on": self.on, "plain_off": self.plain_off and round(self.plain_off), "learned_off": self.learned_off and round(self.learned_off),
                "need": max(0, ENOUGH - self.n), "odd": len(self.odd),
                "points": [{"name": p.get("name", ""), "measured": p["measured"], "guess": round(mid(p["guess"]), 1),
                            "learned": round(mid(self.adjust(p["guess"], p["slow"], p["active"])), 1)} for p in self.points]}
