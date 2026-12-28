# Summaries guide — one sentence per section

A job (`work/summaries/<batch>.txt`, made by `pipeline/summaries.py prepare`) holds one or
more videos. Each video starts with a `=== <id>` line, then its title, length and playlist,
then its transcript split into numbered sections:

```
=== lvuCtB60MV0
title: Khuṭbah: Division and Disunity | 21:16 | Khutbahs (Friday Sermons) | 5 sections
[before the first section: no sentence for this]
…
## 1. Shaytan gives up on idolatry
…
```

The text is raw speech recognition: names and Arabic terms are often misheard, and there can
be noise (repeated letters, music, recitation written out badly).

Read the whole job, then write one JSON file with every video in it:

```json
{
  "lvuCtB60MV0": {
    "summary": "Shaytan has given up on turning Muslims back to idolatry, so he works to divide them instead.",
    "sections": [
      "A hadith in Sahih Muslim says he has despaired of being worshipped by Muslims, so he now turns them against each other.",
      "Liking your own culture is fine, but thinking your race or nation is better than others is Shaytan's work.",
      "He breaks friendships and families through gossip, and he honours most the devil who breaks up a marriage.",
      "Watch your tongue and ignore gossip, ask Allah for a pure heart, and repel evil with good.",
      "He prays for forgiveness, the sick, the deceased, relief from debt, and peace for the Ummah."
    ]
  }
}
```

## How much to write

| Video | `summary` | `sections` |
|---|---|---|
| With numbered sections | 1 sentence for the whole video | exactly 1 sentence per section, in order |
| Without sections, up to 5 min | 1 sentence | `[]` |
| Without sections, longer | 2 or 3 sentences | `[]` |

At most 30 words a sentence; 15 to 25 is best. Never join two sentences with a semicolon to get round the limit.

## What to write

- **Say what he says, not what he talks about.** Give the point, the answer or what happened.
  Not "He discusses the ruling on music" but "He holds that instruments are forbidden for most scholars, except the duff at weddings".
  In a story or history section, say what happened, with the names that matter.
- **Only what is said in that section.** No outside facts, no opinion, no praise. The title is a
  hint, and can be wrong: trust the transcript.
- **Rulings:** give his answer together with the condition or exception that changes it. If he only
  reports what others hold, say whose view it is. If he leaves it open or says scholars differ, say that.
  Never make him sound stricter, easier or more certain than he is.
  Check the small words: a condition that holds in every case ("repent either way") must not read as part of only one,
  and "not for oaths" must not read as forbidden when he means it doesn't count.
- **No invented links.** Join two things with "so", "because" or "after" only if he does. Keep his timing too:
  "he once left social media for a year" is not "he has left social media".
- **Citations and numbers** (surah, hadith collection, dates, names) as he gives them. Leave one out
  rather than guess what was misheard.
- **Views he describes in order to reject** must be clearly marked as not his.
- **Accusations against a living person, group or company** always say whose claim it is, in that same sentence:
  "He accuses the governor of…", "A Texas Monthly article reports that…", never as plain fact.
- When someone else is speaking (a host, a guest, another imam), don't credit it to him: name them, or say "a guest", "the host".
- Two sections must not say the same thing. If a section repeats an earlier point, say what it adds.

## Style

- Plain English a newcomer can follow. Present tense for his advice and arguments, past tense for history.
- Start with the point, not with him. "He" always means Yasir Qadhi, and only where it must be clear that it is his view, story or experience.
  Name anyone else again in every sentence ("Al-Biruni criticised…", not "He criticised…"): each one is read on its own.
- One line of thought per sentence. Don't join two unrelated points with "yet" or "though": leave the smaller one out.
- Spellings: Qur'an, hadith, Sunnah, seerah, tafsir, madhhab, fiqh, salah, wudu, du'a, tawhid, Shaytan, the Prophet ﷺ. Explain a rare Arabic term in two or three words.
- Don't start with "In this section", "This part", "He talks about", "He discusses".
- No headings, no markdown, no quotation marks around the whole sentence.

## Special sections

- **Opening, closing du'a, announcements:** still one plain sentence saying what it is for, such as "He prays for the sick and for the people of Gaza."
- **Q&A as one section:** name the main questions, with the answer to the most important one if it fits.
- **Taraweeh and recitation nights:** say which short talks are given and their point. Ignore the recitation.
- **Not understandable** (looping noise, untranslated speech, nothing said): write `""` for that section and report it. Never guess from the title.

## Before you save

Reviewers compared about 3,400 sentences of the first run with their transcripts. Almost every mistake was one of these, so read each sentence again for them:

- A ruling without the condition he put on it ("if a Muslim doctor confirms the need", "if he lets her practise").
- A reason or link he did not say: "since", "because", "so", "even though".
- The wrong person doing or saying it: who brought, asked, covered, claimed. In panels, name the speaker or write "a speaker".
- His own view mixed up with a view he reports: "most scholars say X" is not "he says X".
- A point that belongs to the section before or after.
- "Never", "all", "most", "only", where he did not say it that strongly.

## Check

Run `pipeline/summaries.py check <your file>`. It names every video with an error: fix those in your file
and run it again until it prints no errors. It writes `data/summaries/<id>.json` for each correct video.
