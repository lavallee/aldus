"""Choose line breaks that leave a calm right edge.

Ragged type looks best when its lines end close to the same place and none stands
out. Start from ordinary wrapping, then try other breaks with small, even changes to
the spacing, and keep the setting that scores best. The words never change.

The aims follow Good Rag (https://goodrag.design). The search and its scores are ours.
"""

from __future__ import annotations

import itertools
import math
import re
from functools import lru_cache

from . import galley as g

light = re.compile(
    r"(?:^| )(a|an|the|Mr\.|Mrs\.|Dr\.|St\.|I|each|every|those|these|this|of|no|and)$", re.IGNORECASE
)


def bond(text):
    if re.search(r"(?:^| )(a|an|Mr\.|Mrs\.|Dr\.|St\.|I)$", text, re.IGNORECASE):
        return 70
    if light.search(text):
        return 4
    if re.search(r" (?:to|her|his|their|for|in|he|she|at|on|that)$", text):
        return 1.8
    return 0


def choose(tok, w):
    """The best breaks found for the words TOK in a measure of W points."""
    old = g.baseline(tok, w)
    before = g.shape(tok, old)
    if len(before) == 1:
        return old

    @lru_cache(None)
    def box(a, b):
        return g.Line(tok[a:b], 0)

    @lru_cache(None)
    def metrics(a, b):
        ln = box(a, b)
        return ln.width, g.Line(ln.words, 1).width - ln.width, bond(ln.text)

    n = len(tok)

    def cost(plan):
        a = 0
        reg = []
        weak = 0
        tr = []
        for length, t in plan[:-1]:
            raw, step, pen = metrics(a, a + length)
            reg.append(raw + t * step)
            if reg[-1] > w + 0.015:
                return 10000
            weak += pen
            tr.append(t)
            a += length
        last = box(a, n)
        if last.width > w + 0.015 or plan[-1][1] != 0:
            return 10000
        if not tr:
            return 0.5
        dent = (max(reg) - min(reg)) / w
        # Preserve natural spacing and avoid recurring steps in the edge.
        return (
            850 * (len(last.text.split()) < 2)
            + 128 * (last.width < w * 0.25)
            + 4 * (last.width < w * 0.31)
            + 5 * (last.width > 0.97 * w)
            + 108 * dent
            + 110 * max(0, dent - 0.08)
            + 0.46 * max(map(abs, tr))
            + 0.24 * sum(map(abs, tr)) / len(reg)
            + 0.46 * sum(max(0, abs(t - u) - 12) for t, u in itertools.pairwise(tr))
            + weak
            + sum(
                1.3
                for j, m, last_width in zip(reg, reg[1:], reg[2:])
                if (j - m) * (m - last_width) > 0 and abs(j - last_width) > w * 0.04
            )
            + sum(max(0, 0.83 - r / w) * 12 for r in reg)
            + max(0, 0.85 - sum(reg) / len(reg) / w) * 22
        )

    best = old
    score = cost(old)
    if score <= 8.5 and g.spread(before, w) <= 0.08:
        return best

    def test(trial):
        nonlocal score, best
        val = cost(trial)
        if val + 0.35 < score:
            best, score = trial, val

    def settle(lengths):
        a = 0
        low = 0
        keep = []
        for length in lengths[:-1]:
            raw, step, _pen = metrics(a, a + length)
            if step == 0:
                return
            least = math.floor((w - raw + 0.01) / step)
            if least < -20:
                return
            keep.append((length, raw, step, least))
            low = max(low, min(w, raw - 20 * step))
            a += length
        last = box(a, n)
        if last.width > w + 0.01:
            return
        if not keep:
            return test([[n, 0]])
        avg = sum(j[1] for j in keep) / len(keep)
        for target in sorted({low, min(w, avg), w * 0.95, w * 0.89}):
            for limit in [0, 6, 10, 14, 17, 20]:
                if any(j[3] < -limit for j in keep):
                    continue
                chosen = [
                    [length, min(least, limit, max(-limit, round((target - raw) / step)))]
                    for length, raw, step, least in keep
                ] + [[n - a, 0]]
                test(chosen)

    tried = set()
    lengths = tuple(a[0] for a in old)
    tried.add(lengths)
    settle(lengths)
    if score < 12.7 and g.spread(g.shape(tok, best), w) < 0.085:
        return best
    count = len(best)
    # Explore an alternative line break when a complete name would leave an orphan or large gap.
    for target in [w * i / 100 for i in (94, 88, 98, 84, 91, 80)]:

        @lru_cache(None)
        def choices(a, left, target=target):
            if left == 1:
                last = box(a, n)
                return (
                    [((3 if last.width > 0.94 * w or last.width < 0.31 * w else 0), (n - a,))]
                    if last.width <= w and len(last.text.split()) >= 2 and last.width >= 0.25 * w
                    else []
                )
            ans = []
            for b in range(a + 1, min(n, a + 26)):
                raw, step, pen = metrics(a, b)
                if raw < w * 0.45:
                    continue
                if raw - 20 * step > w:
                    break
                if pen > 50 or re.match(r"^[,;:’—–.!?]", tok[b].text):
                    continue
                for rank, row in choices(b, left - 1):
                    ans.append((rank + ((raw - target) / w * 29) ** 2 + pen, (b - a, *row)))
            return sorted(ans)[:6]

        for _, lengths in choices(0, count):
            if lengths in tried:
                continue
            tried.add(lengths)
            settle(lengths)
    if score >= 100 and count > 1:
        # Break the penultimate line sooner when a very short last line follows a long protected phrase.
        if count == 2 and n > 2:
            for end in range(1, n - 1):
                settle((end, n - end))
        elif count > 2:
            a = sum(l[0] for l in best[:-2])
            for end in range(a + 1, n - 1):
                settle((*[l[0] for l in best[:-2]], end - a, n - end))
    return best
