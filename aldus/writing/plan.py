"""The plan of a chapter: what it is for, settled before any of it is written."""

from __future__ import annotations

import yaml

from ..book import fields, load
from ..common import require

NEEDED = ("reader", "point")
MORE = ("words", "promises", "steps", "turns", "people", "explain", "caution", "leave_out")

BLANK = """\
# The plan for {name}. Fill this in before you write.

# Who reads this, what they already know and what they do not.
reader: A relative who has never looked into the family’s history.

# The one thing they should be able to tell a cousin afterwards, as you would say it aloud.
# If it takes more than a sentence, the chapter is not ready to write.
point: ""

words: 900

# What the reader has to understand, in an order where each step makes the next one make sense.
# Write each as a cause or a consequence, not as a topic. `from` names files in sources/.
steps: []
#  - {{learns: "The lease ran out, so the family had to choose between two farms.", from: [lease]}}

# What the opening leads the reader to expect, and the words that later deliver it.
promises: []
#  - {{says: words in the opening, keeps: words further on}}

# The moments when a life changes direction. Each needs room, and then what it cost.
turns: []
#  - {{event: words that tell it, cost: words that tell what followed}}

# The words that say who each person is when they arrive.
people: {{}}
#  ruth: their daughter

# Names and terms this reader will not know, and the words that explain them.
explain: {{}}
#  copyhold: a lease recorded in the manor’s own book

# The one doubt that would change what the reader concludes, if there is one.
caution: ""

# True, interesting, and not part of this chapter.
leave_out: []
"""


def path_for(folder, chapter):
    return folder / "plans" / (chapter.stem + ".yaml")


def start(folder, chapter):
    path = path_for(folder, chapter)
    require(not path.exists(), f"{path} is already there. It is yours to edit")
    path.parent.mkdir(exist_ok=True)
    path.write_text(BLANK.format(name=chapter.name), encoding="utf8")
    return path


def read(folder, chapter, needed=False):
    path = path_for(folder, chapter)
    if not path.is_file():
        require(not needed, f"Plan the chapter first: aldus plan {folder} {chapter.stem}")
        return None
    plan = load(path)
    fields(path.name, plan, (), (*NEEDED, *MORE))
    lost = [k for k in NEEDED if not plan.get(k)]
    require(not lost, f"{path.name}: write the {' and the '.join(lost)} first")
    for key, wanted in {"promises": ("says", "keeps"), "turns": ("event", "cost")}.items():
        for row in plan.get(key) or []:
            fields(f"{path.name}, {key}", row, wanted)
    for row in plan.get("steps") or []:
        fields(f"{path.name}, steps", row, ("learns",), ("from",))
    return plan


def show(plan):
    return yaml.safe_dump(plan, allow_unicode=True, sort_keys=False, width=100)
