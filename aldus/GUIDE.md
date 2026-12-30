# Writing a chapter

Aldus can take you from a folder of records to a chapter that a relative will read to the end. You decide what the chapter is about, you write it, and you answer for every fact in it. Aldus checks what a program can check. If you name a model, it can also suggest a plan or a draft, and it can read your chapter as someone who has never seen it.

| Step | Command | Uses a model |
| --- | --- | --- |
| 1. Put what you know into `sources/` | | no |
| 2. Settle the plan | `aldus plan BOOK CHAPTER` | only with `--propose` |
| 3. Write | `aldus draft BOOK CHAPTER`, if you want a start | yes |
| 4. Check it | `aldus review BOOK` | no |
| 5. Have it read | `aldus read BOOK CHAPTER` | yes |
| 6. Decide, correct, and have the changes read | `aldus read BOOK CHAPTER --changes` | yes |

`CHAPTER` is the name of the file in `chapters/`, with or without `.md`. You can plan and draft a chapter before its file exists. The example in `examples/wright` has been through all of it. Its `sources`, `plans` and `readings` folders show each step.

## 1. Sources

Make one file in `sources/` for each source. Copy its exact words, and keep your own remarks under `## Notes`, because the words above that line are what your quotations are checked against.

```markdown
---
title: Lease of Low Farm, 1830
made: signed on the day by both parties
url: https://example.org/lease/4
---
Amos Hale shall have the use of the Low Farm for twenty-one years.

## Notes
The date is on the back, in another hand.
```

`made` says when the source was made and by whom. A diary written that night and a memoir written ten years later can both be useful, and a reader of your chapter should be able to tell which one is speaking.

Copy the facts that explain why something happened as well as those that say what happened. The reason is what a chapter most often lacks.

## 2. The plan

`aldus plan` makes a file in `plans/`. It has two fields you must fill in. `reader` is who this is for and what they already know. `point` is the one thing they should be able to tell a cousin afterwards, in a sentence you would say aloud. If you can't write the point, you may have two chapters, or not enough yet for one.

The rest is optional, and `aldus review` checks the chapter against whatever you give:

- `steps`: what the reader has to understand, in order. Write each as a cause or a consequence. “The lease ran out, so they had to choose” gives you a paragraph. “The lease” doesn't.
- `promises`: what the opening leads the reader to expect, and the words that later deliver it.
- `turns`: the moments when a life changes, and what each one cost. These need room.
- `people`: the words that say who each person is when they arrive.
- `explain`: terms this reader won't know, and the words that explain them.
- `leave_out`: what is true, interesting and not part of this chapter.

## 3. Writing

Begin with something that happened. Tell it in order, and let each paragraph answer the question the last one raised.

- Say who people are when they arrive, and who they are to the family.
- Prefer the particular: what was said, paid, eaten, signed.
- Use a source's own words where they are better than yours. Copy them exactly.
- If no source tells you what someone felt or why they acted, don't guess, and don't tell the reader that you don't know.
- When two sources disagree and it matters, follow the one made closer to the event. An `@aside` can give the other.
- Leave out what a reader already knows or can work out.
- Stop when the story stops. The last paragraph should be an event and not a lesson.

`aldus draft` writes to `drafts/` and never touches your chapter. Treat what it gives you as notes from a stranger.

## 4. Review

`aldus review` needs no model and sends nothing anywhere. It reports two kinds of thing. A `STOP` is a fault: a quotation that is in none of your sources, a promise the plan made and the chapter doesn't keep, a person who arrives without an introduction. A `look` is a place to check that may be right as it stands: a number no source gives, a “he” that could be either of two men, a stock phrase, a very long sentence.

It can't tell you whether a fact is true, whether you have been fair, or whether the chapter is any good.

## 5. Readers

Name the commands Aldus may run in `writing.yaml`, beside `book.yaml`. Any program will do that takes a prompt on standard input and prints an answer.

```yaml
writer: claude -p
readers:
  claude: claude -p
  codex: codex exec --sandbox read-only --skip-git-repo-check -
```

**These commands send your chapter and its sources to whatever service they use.** Think about the living people in them first. A model that runs on your own computer works the same way.

Each reader gets the chapter in four stages and is never sent what comes later, so it can be lost where a newcomer would be lost. Another reading takes the whole chapter and looks at its shape. A third compares it with your sources. A finding has to quote words that are really in the chapter, or it is dropped.

Two different readers are better than one. Findings that both report come first.

## 6. Deciding

The findings are saved in `readings/CHAPTER/` with two empty columns, `decision` and `reason`. Write `take` or `leave` in the first and a few words in the second. Aldus won't ask for another reading until every finding has both. Readers are often wrong. They ask for facts nobody has, and they object to things you meant. They are most use as a sign of where someone stopped, and the mending is up to you.

Correct only the sentences that need it. `--changes` then reads those sentences in the chapter as it now stands, since a correction can break something that was right.

Stop when the findings are ones you would leave. There is no score.

Then read it aloud, once, to someone in the family.
