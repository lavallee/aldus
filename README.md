# Aldus

Aldus helps you write a researched family history and sets it as a printed book. You give it a folder with your text, your scans and a list of people. It gives you a PDF for the printer, a smaller PDF for the screen and an EPUB.

It is made for books in which the records matter as much as the story. A census line or a signature is cut from its scan, printed large enough to read, placed near the sentence it supports and set beside a typed transcription.

![The page with the telegram, and the page with the diary and its transcriptions](docs/records.png)

![Two facing pages of the second chapter](docs/chapter.png)

These pages are from [`examples/wright`](examples/wright), a short book about the Wright family made from public-domain records.

## Start

Aldus needs Python 3.12 or later, [Ghostscript](https://ghostscript.com) and `jpegtran`.

```sh
sudo apt install ghostscript libjpeg-turbo-progs   # Debian or Ubuntu
brew install ghostscript jpeg-turbo                # macOS

uv tool install git+https://github.com/lavallee/aldus
aldus new my-book
aldus build my-book
```

`aldus new` makes a small working book about an invented family. The PDF goes to `my-book/out`. When you are ready for the other editions:

```sh
aldus share my-book    # a smaller PDF for the screen
aldus ebook my-book    # an EPUB
```

## Write a chapter

The words are the hard part, so Aldus has steps for those as well. `aldus guide` explains them.

```sh
aldus plan my-book 02-mill        # say who it is for and what it should leave them with
aldus review my-book              # check the chapters against your sources and plans
aldus read my-book 02-mill        # have a model read it as someone new to the story
```

- **The plan** settles one point before you write, with the promises the opening makes and what each turning point cost.
- **The review** runs on your computer and needs no model. It stops at a quotation that is in none of your sources, a promise the chapter doesn't keep, or a person who arrives without an introduction.
- **The reading** goes to a program you name, such as Claude Code, Codex or a model on your own computer. It is given the chapter a stretch at a time and never what comes later, so it gets lost where a newcomer would. It is asked what a sentence says that your sources don't. You answer each finding with *take* or *leave* and a reason.

A model can also propose a plan or a draft. Neither replaces anything you have written, and nothing scores your work.

Claude wrote the example this way, and answered the findings itself. You can follow its second chapter from the [sources](examples/wright/sources) through the [plan](examples/wright/plans/02-christmas.yaml) and the [readers’ findings](examples/wright/readings/02-christmas) to the [finished text](examples/wright/chapters/02-christmas.md).

## What it does

- **Reads the scans.** It measures the distance between lines of writing in each passage, prints the passage large enough to read, straightens it if the page was crooked and trims it between lines. It evens out stains and shadows in a copy. Your files are never changed.
- **Makes the pages.** It considers a whole chapter at once and keeps each record as near as it can to the words about it.
- **Sets the type.** Text is in two columns with a ragged right edge, and the line breaks are chosen for a smooth outline. Notes stand at the foot of their column, and short explanations stand beside their line.
- **Links everything.** Names lead to an index of people, the index leads back to the pages, and the contents, notes and sources are linked too.
- **Draws family trees** from the parents given in `people.yaml`.
- **Checks the result.** It reads the finished PDF back and compares it with the book: every line of text, note, transcription, scan, link and margin. If something is wrong, the build stops, names the page and leaves the last good PDF in place.

## The folder

```
my-book/
  book.yaml        title, author, cover, parts and family trees
  people.yaml      everyone the book names
  records.yaml     the scans and the passages to show
  tables.yaml      optional
  maps.yaml        optional
  writing.yaml     optional: the commands that may read or draft a chapter
  sources/         optional: the exact words of your sources
  plans/           optional: what each chapter is for
  readings/        what the readers found, and what you decided
  chapters/        one Markdown file for each chapter, in the order of their names
  scans/
```

Everything Aldus makes goes in `out/`, and what it saves to work faster goes in `.aldus/`. Both can be deleted.

### Chapters

The first line has the title, and may add a subtitle and years. Leave an empty line between paragraphs.

```markdown
# Low Farm | Amos Hale and his daughter | 1801–1862

[[amos|Amos Hale]] took the lease of *Low Farm* in 1830.

@note took the lease | Estate papers, bundle 4. | https://example.org/4

@record marriage

## The second lease
```

| Line | What it makes |
| --- | --- |
| `[[id\|Name]]` | A person from `people.yaml`, linked to the index |
| `*words*` | Italic |
| `## Heading` | A heading |
| `@record key` | A record from `records.yaml`. Aldus finds it a place on this page or the next. `@record key \| here` keeps it to this page |
| `@map key`, `@table key` | A map or a table |
| `@note words \| text \| link` | A numbered note at the end of those words |
| `@aside words \| text \| link` | A short explanation beside the line with those words |
| `@source label \| text \| link` | A source, listed at the end of the chapter |
| `@date When \| text` | An event with its date |
| `@call text` | A line set large |
| `@verse line \| line` | Verse |
| `@break` | A pause between two passages |
| `@ebook` … `@end` | Text for the EPUB alone |

The words in a note or an aside must match the text exactly. A link is a web address or the key of a record that has one.

### `book.yaml`

```yaml
title: The Hales of Low Farm
author: Your name
subtitle: A family history
front: 1            # how many chapter files stand before chapter 1
cover:
  title: [THE HALES, OF LOW FARM]   # one line or two
  picture: scans/view.jpg
parts:
  - {title: The farm, years: 1801–1862, chapters: [1, 4]}
trees:
  - {root: ruth, title: The family of Ruth Hale}
```

You can also give `subject`, `language` and `file`, the name of the PDF without its ending.

### `people.yaml`

```yaml
ruth:
  name: Ruth Hale
  detail: 1832–1901             # printed in the index
  ancestor: true                # printed in bold
  parents: [amos, lydia]        # father, mother; null for one who is unknown
  probable: true                # a dotted line in the tree
  facts: [b. 1832, d. 1901]     # printed in the tree
```

A person marked `living: true` stops the build. Aldus can't tell who is living, so that mark is yours to make.

### `records.yaml`

```yaml
marriage:
  file: scans/marriage-1831.jpg
  title: The marriage of Amos and Lydia
  credit: Parish register, 1831, page 14
  url: https://example.org/register/14
  hand: true
  passages:
    - box: [120, 640, 1500, 180]     # left, top, width, height in pixels
      caption: The entry for the marriage.
      script: |
        Amos Hale and Lydia Marsh,
        both of this parish.
```

| Field | Meaning |
| --- | --- |
| `hand` | The writing is by hand. It is printed larger, with a small view of its page |
| `show` | `passage`, `view` (the passage and a small page), `page` (the page with the passage marked), `broad` (a page with two passages) or `alone` (a page to itself) |
| `turn` | `left`, `right` or `over`. Measure the boxes after the turn |
| `crop`, `width` | For a picture without passages: the part to show, and `column`, `page` or a width in points |
| `levels` | The darkest and lightest gray to show, from 0 to 255 |

A passage can have a `form` in place of `script`, for a census or a register with columns. It has `heads` and `rows`, or `fields` for pairs. If Aldus misjudges the size of the writing, give `line`, the distance between two lines in pixels. `exact: true` keeps your box as you drew it. [The example](examples/wright/records.yaml) uses most of these.

### `tables.yaml` and `maps.yaml`

A table has a `title`, `columns` with a `share` of the width, and `rows`. A map is a PDF of one page with its fonts embedded, and a `height` in points. It stays sharp because it is never turned into pixels. Color becomes gray. [Tycho](https://github.com/lavallee/tycho) draws maps that suit these pages, and any other program will do.

## Limits

- The page is US Letter with a wide inner margin for binding. There is no setting for another size.
- The design is fixed: these fonts, two columns, and black ink on every page but the title page.
- The copy is expected to be in a language written from left to right in the Latin alphabet. Only English has been tried.
- It has been used on Linux.

## Work on it

```sh
uv sync
uv run pytest
uv run ruff check .
uv run aldus build examples/wright
```

The tests build a small book from drawn pages, so they need no scans.

## License and credits

The code is under the [MIT license](LICENSE). Two programs it relies on have terms of their own: [PyMuPDF](https://pymupdf.readthedocs.io) and Ghostscript are offered under the AGPL or a commercial license.

The fonts are Source Serif 4 and Source Sans 3, by Adobe, and IM Fell Double Pica, by Igino Marini. They come under the SIL Open Font License, and [their licenses](aldus/fonts) are beside them. The images in the example are in the public domain and [listed with their sources](examples/wright/SOURCES.md).

The line breaking owes its idea of a good right edge to [Good Rag](https://goodrag.design).

Aldus is named for Aldus Manutius, the Venetian printer.
