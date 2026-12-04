# Chapters guide — turning a transcript into chapters

A job (`work/chapters/<id>.txt`, made by `pipeline/chapters.py prepare`) is the
video's transcript, one Whisper line per row: `<start second>\t<text>`. The text
is raw speech recognition: names and Arabic terms are often misheard, and the
first rows can be noise (repeated letters, music).

Read the whole job, then write a JSON list to the output path you were given:

```json
[{"start": 30, "title": "Recap: the boycott ends"}, {"start": 312.4, "title": "Year of Sorrow"}]
```

## Where a chapter starts

- A new chapter is a real change of topic: a new section of the talk, a new
  story, event or verse, the Q&A, a closing du'a. Not every new sentence or example.
- Aim for one every 4–10 minutes. A single-topic khutbah may need only 3–5; a
  60-minute lecture usually has 6–12. Never closer than 45 seconds apart.
- `start` is the start number of the row where the topic begins (the sentence
  that introduces it: "Now the second point…", "After this, Abu Talib fell ill…"),
  copied exactly as written in the job. Never a rounded time or a time between rows.
- The first chapter starts at the first row where he actually starts speaking
  (skip noise, silence and music).
- A Q&A part is one chapter titled `Q&A`. Its questions are listed separately on the site.

## Titles

- Say what he covers there, in plain English: 2–8 words, sentence case, no full stop.
  Prefer the concrete subject ("Death of Abu Talib", "Why he refused the shahadah")
  over vague labels ("Important lessons", "Continuing the story").
- Describe only what is said. No judgement, no summary of a conclusion he doesn't reach.
- Spell names and terms as the transcript does (it uses the site's glossary
  spellings). Fix an obvious mishearing only when you are near certain.
- The first chapter may be "Introduction" or "Recap of last session" if that is what it is.

## Single topic

If the whole video stays on one topic (common in short clips), don't force
chapters: run `chapters.py skip <id>` instead and say so in the report. One
chapter adds nothing. A long lecture almost never qualifies.

## Report

Reply with the number of chapters and anything you were unsure of
(a boundary, a misheard name). Write nothing else to the repo.
