"""Checks on a chapter that need no model and no network.

A STOP is a fault: the chapter disagrees with its sources or its plan. A LOOK is a place that is
worth your eye and may be right as it stands.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .copy import QUOTED, plain, sentences

FAR = 450  # words between two mentions before a reader may need reminding
LONG = 45  # words in a sentence
PILE = 7  # figures in a paragraph


@dataclass
class Pattern:
    """A habit of phrase, with a sentence it has to catch and one it has to leave alone."""

    name: str
    why: str
    find: re.Pattern
    catches: str
    spares: str


def pattern(name, why, find, catches, spares):
    return Pattern(name, why, re.compile(find, re.IGNORECASE), catches, spares)


PATTERNS = (
    pattern(
        "absence",
        "This tells the reader what was not found. Say what is known, or cut it.",
        r"\b(nothing (?:found|survives|shows)|(?:is|are|remains?) (?:unknown|unverified|unrecorded)"
        r"|went unrecorded|has yet to (?:turn up|be found)|no (?:record|evidence|source) "
        r"(?:shows|says|names|survives)|(?:has|have) not been (?:found|established|identified))\b",
        "No record shows who bought the farm.",
        "He had nothing to do with the sale.",
    ),
    pattern(
        "announced",
        "This announces importance. Tell the event and let it carry its own weight.",
        r"\b(it(?:’s| is) worth noting|what matters (?:is|here)|(?:stands|stood) as a (?:testament"
        r"|reminder)|the key (?:is|point|question)|(?:would|was to) change (?:the world|everything)"
        r"|little did (?:he|she|they) know|history was made|the rest is history)\b",
        "It is worth noting that she signed first.",
        "She kept the key to the desk.",
    ),
    pattern(
        "apparatus",
        "This talks about the book or its research. The reader wants the story.",
        r"\b(in (?:this|the next|a later) (?:chapter|volume|section)|as (?:noted|mentioned|described) "
        r"(?:above|earlier|below)|the (?:available |surviving )?(?:sources|records|documents) "
        r"(?:say|show|suggest|indicate|tell us))\b",
        "As noted above, the lease ran out.",
        "The records burned with the courthouse.",
    ),
    pattern(
        "stock",
        "A stock phrase. Say what happened.",
        r"\b(delv(?:e|es|ed|ing)|tapestry of|testament to|rich history|humble beginnings"
        r"|against all odds|ever-(?:changing|evolving)|a sense of|navigat(?:e|ing) the (?:challenges"
        r"|complexities)|indelible mark|left an? (?:lasting|indelible))\b",
        "From humble beginnings he built a trade.",
        "They navigated the river by night.",
    ),
    pattern(
        "contrast",
        "“Not just this but that” often knocks down something no one said. Say the second part.",
        r"\bnot (?:just|merely|only|simply)\b",
        "It was not just a farm but a way of life.",
        "The lease was not renewed.",
    ),
    pattern(
        "summing up",
        "This repeats what the paragraph has shown. Stop before it.",
        r"\b(in other words|taken together|in short,|ultimately|all in all|in the end,)",
        "In short, the family had lost the farm.",
        "He was short, and wore a tall hat.",
    ),
    pattern(
        "guessing",
        "This guesses at a feeling or a motive. A source has to say so, or it goes.",
        r"\b((?:must|may|might|would) have (?:felt|thought|wondered|known|been (?:proud|relieved|anxious"
        r"|devastated|thrilled))|one can (?:only )?imagine|no doubt|doubtless|surely|undoubtedly)\b",
        "She must have felt alone in the house.",
        "He may have crossed in 1848 or 1849.",
    ),
)
ADDS = re.compile(r"\balso\b|\btoo(?=[,.;:?!])|(?<=he|it) too\b|(?<=they) too\b", re.IGNORECASE)
OPENS = re.compile(r"^(?:He|She|His|Her)\b")
FIGURE = re.compile(r"\d[\d,.:]*")

UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split()
UNITS += "fifteen sixteen seventeen eighteen nineteen".split()
TENS = {
    w: 20 + 10 * i
    for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())
}
WORDS = {w: i for i, w in enumerate(UNITS)} | TENS
SPELLED = re.compile(
    rf"\b({'|'.join(TENS)})[- ]({'|'.join(UNITS[1:10])})\b|\b({'|'.join(WORDS)})\b", re.I
)


def figures(text):
    """The numbers in a text, whether in digits or in words, as digits."""
    found = {m.group().strip(".,:").replace(",", "") for m in FIGURE.finditer(text)}
    for m in SPELLED.finditer(text):
        n = TENS[m[1].lower()] + WORDS[m[2].lower()] if m[1] else WORDS[m[3].lower()]
        found.add(str(n))
    return found


def review(copy, plan=None, sources=None, people=None, extra=""):
    """What the chapter has to answer for. EXTRA is the text of its transcriptions."""
    stops, looks = [], []

    def stop(n, what):
        stops.append((n or 0, what))

    def look(n, what):
        looks.append((n or 0, what))

    if sources:
        evidence(copy, sources, extra, stop, look)
    if plan:
        promises(copy, plan, stop)
        arrivals(copy, plan, stop)
        words = sum(len(p.text.split()) for p in copy.text)
        if (goal := plan.get("words")) and not 0.75 * goal <= words <= 1.25 * goal:
            look(0, f"The plan asks for about {goal} words. There are {words}")
    if people:
        namesakes(copy, look)
    phrases(copy, look)
    pointers(copy, look)
    rhythm(copy, look)
    return sorted(stops), sorted(looks)


def evidence(copy, sources, extra, stop, look):
    """Words in quotation marks are exact, and a number comes from somewhere."""
    exact = [plain(f"{s.title}\n{s.text}") for s in sources.values()] + [plain(extra)]
    known = figures(
        " ".join([*(f"{s.title} {s.made} {s.text} {s.notes}" for s in sources.values()), extra])
    )
    for p in copy.paragraphs:
        for m in QUOTED.finditer(p.text):
            for part in re.split(r"\s*(?:…|\. \. \.|\[[^\]]*\])\s*", m[1]):
                words = plain(part).strip(" .,;:?!")
                if len(words.split()) >= 3 and not any(words in t for t in exact):
                    stop(p.n, f"No source has these words: “{part.strip()}”")
        if p.kind in ("text", "aside"):
            for n in sorted(figures(QUOTED.sub("", p.text)) - known - {"1", "2", "3"}):
                look(p.n, f"No source gives this number: {n}")


def promises(copy, plan, stop):
    for row in plan.get("promises") or []:
        said, kept = copy.find(row["says"]), copy.find(row["keeps"])
        if not said:
            stop(0, f"The plan’s promise is not in the chapter: {row['says']}")
        elif not kept:
            stop(said, f"Promised and never kept: {row['says']}")
        elif kept <= said:
            stop(said, f"Told before it is promised: {row['says']}")
    for row in plan.get("turns") or []:
        at, cost = copy.find(row["event"]), copy.find(row["cost"])
        if not at:
            stop(0, f"The turning point is not in the chapter: {row['event']}")
        elif not cost or not 0 <= cost - at <= 2:
            stop(at, f"The turning point passes without what it cost: {row['event']}")
    for words in plan.get("leave_out") or []:
        if n := copy.find(words):
            stop(n, f"The plan leaves this out: {words}")


def arrivals(copy, plan, stop):
    """Nobody walks on unannounced, and no term is used before it is explained."""
    first = {}
    for p in copy.text:
        for pid, _ in p.people:
            first.setdefault(pid, p.n)
    for pid, words in (plan.get("people") or {}).items():
        at, told = first.get(pid), copy.find(words)
        if not at:
            stop(0, f"In the plan and not in the chapter: {pid}")
        elif not told or told > at:
            stop(at, f"{pid} arrives before the chapter says who they are: {words}")
    if plan.get("people"):
        for pid, n in first.items():
            if pid not in plan["people"]:
                stop(n, f"The plan does not say who {pid} is to the reader")
    for term, words in (plan.get("explain") or {}).items():
        at, told = copy.find(term), copy.find(words)
        if not at:
            stop(0, f"In the plan and not in the chapter: {term}")
        elif not told or told > at:
            stop(at, f"{term} arrives before the chapter explains it: {words}")


def namesakes(copy, look):
    names, count, last = {}, 0, {}
    for p in copy.text:
        for pid, name in p.people:
            names.setdefault(name, {})[pid] = p.n
            gap = count - last.get(pid, count)
            if gap > FAR:
                look(p.n, f"{name} returns after {gap} words. Will the reader remember who that is?")
            last[pid] = count + len(p.text.split())
        count += len(p.text.split())
    for name, ids in names.items():
        if len(ids) > 1:
            look(max(ids.values()), f"Two people are called {name}: {', '.join(ids)}")


def phrases(copy, look):
    for p in copy.paragraphs:
        if p.kind in ("text", "caption", "aside"):
            for s in sentences(QUOTED.sub("“”", p.text)):
                for rule in PATTERNS:
                    if m := rule.find.search(s):
                        look(p.n, f"{rule.name}: “{m.group().strip()}”. {rule.why}")


def pointers(copy, look):
    """`Also` needs an earlier thing to add to. `He` after two names can point at the wrong man."""
    names = {name for p in copy.text for _, name in p.people}
    for p in copy.text:
        before = ""
        for s in sentences(p.text):
            if m := ADDS.search(QUOTED.sub("", s)):
                look(p.n, f"“{m.group()}”: added to what? {s}")
            here = {n for n in names if re.search(rf"\b{re.escape(n)}\b", before)}
            here = {n for n in here if not any(n != o and n in o for o in here)}
            if OPENS.match(s) and len(here) > 1:
                look(p.n, f"“{s.split()[0]}”: which of {', '.join(sorted(here))}? {s}")
            before = s


def rhythm(copy, look):
    opened = []
    for p in copy.text:
        found = FIGURE.findall(QUOTED.sub("", p.text))
        if len(found) >= PILE:
            look(p.n, f"{len(found)} figures in one paragraph. Which ones does the reader need?")
        rows = sentences(p.text)
        for s in rows:
            if (n := len(s.split())) > LONG:
                look(p.n, f"A sentence of {n} words: {s[:70]}…")
        starts = [s.split()[0].strip("“‘") for s in rows]
        for a, b, c in zip(starts, starts[1:], starts[2:], strict=False):
            if a == b == c:
                look(p.n, f"Three sentences running begin with “{a}”")
                break
        opened.append((p.n, " ".join(p.text.split()[:2])))
    for (_, a), (_, b), (n, c) in zip(opened, opened[1:], opened[2:], strict=False):
        if a == b == c:
            look(n, f"Three paragraphs running begin with “{a}”")
