"""Ask a model for a plan or a first draft. Neither one replaces anything you have written."""

from __future__ import annotations

import re

import yaml

from ..common import require
from . import plan as plans
from .ask import ask
from .copy import shown

PLAN = """You are the editor of a family history. A researcher's sources for one chapter are below. \
Decide what the chapter is before anyone writes it. Use no files or tools.

{about}

A chapter carries one idea. Most of the material will not be used, including things that are true, \
interesting or hard won. Give weight to what it meant to the people, not to how hard it was to find.

Answer in YAML only, with these fields and no others:

reader: who reads this, and what they do and do not know already
point: the one thing they should be able to tell a cousin afterwards, in a sentence a person would \
say aloud. What happened, and why or with what result. Not a list and not a theme.
words: a sensible length, as a number
steps: three to six. Each has `learns`, what the reader understands after it, written as a cause or \
a consequence and never as a topic, and `from`, a list of source ids. Put them in the order in which \
each makes the next one make sense. Keep the facts that explain why, not only those that say what.
caution: the one doubt or disagreement in the sources that changes what a reader should conclude, \
or an empty string
leave_out: a list of short phrases naming what is true and does not belong

<sources>
{sources}
</sources>"""

DRAFT = """Write a chapter of a family history. Use no files or tools, and only the sources below.

Its plan has been settled:

{plan}

It is an essay that a relative reads from start to finish, about {words} words. Tell it in order. \
Each paragraph answers the question that the last one raised.

- Say who each person is, and how they belong to the family, when they arrive.
- Explain an event, a place or a term when it first appears. Do not refer to it as if it were known.
- A turning point gets its own sentences, and then what it cost.
- Choose the particular thing: what was said, eaten, paid, signed. Use a source's own words, exactly \
and in curly quotation marks, where they are better than yours. Say who is speaking, and when they \
said it, if it was long afterwards.
- Never guess at a feeling, a motive or the weather. If the sources do not say it, leave it out, and \
do not tell the reader that it is missing.
- Where two sources disagree and it matters, prefer the one made closer to the event.
- Do not announce that something is important, state what a reader already knows, connect events \
only because their dates fall close together, or end with a summary or a lesson. End on something \
that happened.
- Plain words and sentences of different lengths. No headings unless the subject changes.

Begin with one line: # Title | Subtitle | Years. Then paragraphs with an empty line between them. \
After a paragraph, give the source of anything that needs one on its own line, in this form, where \
the first part is copied exactly from the end of the words it supports:
@note words from the paragraph | Source title, and page if there is one.
Write each person's name as [[id|Name]] with these ids and no others: {people}

Give the chapter and nothing else.

<sources>
{sources}
</sources>"""


def clean(text):
    """The answer without a fence around it."""
    m = re.search(r"```(?:yaml|markdown|md)?\n(.*?)\n```", text, re.DOTALL)
    return (m[1] if m else text).strip() + "\n"


def propose(folder, chapter, sources, writer, about):
    """A plan for the writer to argue with."""
    path = plans.path_for(folder, chapter)
    require(not path.exists(), f"{path} is already there. It is yours to edit")
    require(sources, f"Put the chapter's sources in {folder / 'sources'} first")

    def usable(text):
        try:
            found = yaml.safe_load(clean(text))
        except yaml.YAMLError:
            return False
        return isinstance(found, dict) and bool(found.get("point"))

    prompt = PLAN.format(about=about, sources=shown(sources.values()))
    text = clean(ask(writer, prompt, folder / ".aldus/calls", usable))
    path.parent.mkdir(exist_ok=True)
    head = "# Proposed by a model from sources/. Correct it before you write from it.\n\n"
    path.write_text(head + text, encoding="utf8")
    return path


def draft(folder, name, plan, sources, writer, people):
    """A first draft in drafts/, from the sources that the plan chose."""
    require(sources, f"Put the chapter's sources in {folder / 'sources'} first")
    chosen = {k for step in plan.get("steps") or [] for k in step.get("from") or []}
    require(chosen <= sources.keys(), f"No source called {', '.join(sorted(chosen - sources.keys()))}")
    rows = [s for k, s in sources.items() if k in chosen or not chosen]
    who = "; ".join(f"{k} ({p['name']})" for k, p in people.items())
    prompt = DRAFT.format(
        plan=plans.show(plan), words=plan.get("words", 900), people=who, sources=shown(rows)
    )
    place = folder / "drafts"
    place.mkdir(exist_ok=True)
    n = len(list(place.glob(f"{name}-*.md"))) + 1
    text = clean(ask(writer, prompt, folder / ".aldus/calls", lambda t: "# " in t))
    path = place / f"{name}-{n}.md"
    path.write_text(text[text.index("# ") :], encoding="utf8")
    return path
