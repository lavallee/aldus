"""The parts of a book as values: sections, blocks and pages."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class Block:
    kind: str
    value: object
    usage: list = field(default_factory=list)  # the people named in it
    keep: bool = False
    height: float = 0
    indent: bool = False


@dataclass
class Section:
    key: str
    title: str
    strap: str = ""
    number: int = 0
    pages: list = field(default_factory=list)
    blocks: list = field(default_factory=list)
    notes: dict = field(default_factory=dict)
    places: dict = field(default_factory=dict)  # kind and anchor of each note
    start: int = 0
    stop: int = 0
    note_page: int = 0


@dataclass
class Page:
    type: str
    section: Section
    content: object
    n: int = 0
    entries: set = field(default_factory=set)


class Reading:
    """What the page maker needs to know about a book."""

    def __init__(self, data):
        self.data = data
        self.people = data["people"]
        self.parts = []
        self.uses = defaultdict(list)  # person to pages
        self.home = {}  # person to the page a name links to
        self.docs = {}  # record to page
        self.contents = 0
        self.front = 0  # pages numbered in roman

    def label(self, n):
        """The printed number of a page, from its place in the book."""
        return str(n - self.front) if n > self.front else roman(n)

    def named(self, value):
        return [part["id"] for part in self.spans(value) if "id" in part]


def roman(n):
    value = ""
    for size, mark in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= size:
            value, n = value + mark, n - size
    return value


def dimensions(doc):
    """The size of a record in pixels, or of the part of it that is shown."""
    if "frame" in doc:
        return doc["frame"][2:]
    return doc["width"], doc["height"]


def surname(name):
    return re.sub(r",? (?:Jr\.|Sr\.|I{2,3}|IV)$", "", name).split()[-1].lower()


def note_url(book, ref):
    return book.data["urls"].get(ref) if ref else None
