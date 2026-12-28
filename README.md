# yq-qa — Yasir Qadhi Index

An unofficial index of Shaykh Dr. Yasir Qadhi's YouTube channel. Every playlist, in the channel's order, with a full timestamped transcript of each video and search across all of it. Questions from his Q&A sessions are also edited into one page per answer (modelled on pitanjaiodgovori.ba).

## Pipeline

```bash
python3 -m venv .venv && .venv/bin/pip install yt-dlp mlx-whisper pyyaml
.venv/bin/python pipeline/channel.py                    # channel playlists -> data/channel.json + video stubs
caffeinate -is .venv/bin/python -u pipeline/run.py      # transcribe everything, resumable; commits + pushes every 25
.venv/bin/python pipeline/run.py --status

# curated Q&A (Q&A playlists only, sources.yaml qa_playlists)
.venv/bin/python pipeline/ingest.py --ids <videoId> …   # extra Q&A sources outside the channel (EPIC)
.venv/bin/python pipeline/transcribe.py <videoId> …     # one-off transcription
.venv/bin/python pipeline/dedupe.py                     # clips/re-uploads of done sessions -> data/duplicates.json
.venv/bin/python pipeline/prepare_jobs.py               # work/jobs/<id>.md
# editing step: Claude Code processes pending jobs following EDITING.md

# themes
.venv/bin/python pipeline/same_talk.py                  # talks uploaded twice -> data/same_talk.json
.venv/bin/python pipeline/themes.py rules               # sort what a rule decides; `todo` lists the rest

.venv/bin/python pipeline/validate.py
```

| Path | What |
|---|---|
| `sources.yaml` | The channel, excluded playlists, Q&A playlists, extra sources |
| `glossary.yaml` | Spelling variants rewritten to one form in transcripts and search queries |
| `data/channel.json` | The channel's playlists in its order, "other" uploads, extra playlists |
| `data/transcripts/` | Compact transcripts the site renders (`export.py`), without the words Whisper repeats over recitation and silence (`loops.py`) |
| `data/unreadable.json` | Videos whose transcript was nonsense throughout (four are in Urdu): the site shows none |
| `taxonomy.yaml` | Fixed topic → sub-topic tree |
| `themes.yaml` | The 38 themes, and the rules that put series, titles and Q&A topics into them |
| `EDITING.md` | Rules for splitting and editing answers |
| `SUMMARIES.md` | Rules for the short summaries |
| `data/videos/` | One JSON file per video (metadata, chapters) |
| `data/summaries/` | One JSON file per video: a line for the whole video and a sentence per chapter (`summaries.py`) |
| `data/questions/` | One JSON file per question: the site's content |
| `data/duplicates.json` | Clips and re-uploads that repeat a done session, mapped to its questions |
| `data/themes.json` | One or two themes per video, the main one first; `[]` for announcements and mixed Q&A |
| `data/same_talk.json` | Talks uploaded twice: copy → the video a theme page lists |
| `work/` | Audio, transcripts, jobs (gitignored, rebuildable) |

`run.py` downloads the next video while Whisper transcribes the current one, deletes the audio afterwards, and waits out YouTube's bot check with growing pauses (never bypasses it). Translations, recitations and Shorts are excluded by `exclude_playlists`.

A Q&A video's stage comes from which files exist: no transcript, transcribed, duplicate (listed in `data/duplicates.json`), job prepared, or done.

Many Ask Shaykh YQ videos are clips cut from Q&A sessions or full re-uploads of them. `dedupe.py` compares 6-word shingles of each new transcript with every done session. At ≥ 50% overlap it records the video as a duplicate: it is not edited, and its question pages get an "Also on YouTube" link instead. Scores between 15% and 50% are printed for a human to decide. `dedupe.py --audit` checks done videos against each other.

Themes (`/themes/`) group videos by subject, across playlists. Series, taraweeh nights and Q&A clips are sorted by the rules in `themes.yaml`. Everything else is read by Claude Code: title, chapters and some of what is said (`themes.py prepare`, `check`, or `set` for one video). A theme page lists a talk that was uploaded twice only once.

## Site

Astro static site plus Pagefind search, in `site/`. Video pages show the transcript in ~30–60 s paragraphs with `#t-<seconds>` anchors; Pagefind returns those as sub-results, so search links to the moment a phrase is said.

```bash
cd site && npm install
npm run build      # astro build + pagefind index
npm run preview    # http://localhost:4321/yq-qa/
```

Every push to `main` deploys two builds via `.github/workflows/deploy.yml`:

- Cloudflare Pages, project `yq-index`, at the domain root: https://yasirqadhi.info (built with `SITE_URL=https://yasirqadhi.info BASE_PATH=/`). Needs the `CLOUDFLARE_DEPLOY_TOKEN` (Cloudflare Pages: Edit) and `CLOUDFLARE_ACCOUNT_ID` repo secrets.
- GitHub Pages under the `/yq-qa` base path: https://nediml.github.io/yq-qa/ (the default build).

The base path differs between the two, so internal links must go through `url()` in `site/src/lib/data.ts`.

## Infra

`infra/` is OpenTofu for the Cloudflare side: the `yasirqadhi.info` zone, the `yq-index` Pages project and its custom domain, DNS, the `www` → apex redirect and `always_use_https`. `.github/workflows/infra.yml` plans on every push that touches `infra/`; to apply, run the workflow by hand with `apply` ticked.

The state is encrypted by OpenTofu (PBKDF2 + AES-GCM) and committed as `infra/terraform.tfstate`; an apply in CI commits it back. Without the passphrase the state can't be read: keep a copy outside GitHub. Losing it means re-importing everything.

| Secret | What |
|---|---|
| `TOFU_STATE_PASSPHRASE` | State encryption passphrase (32+ chars) |
| `CLOUDFLARE_INFRA_TOKEN` | API token: Account › Cloudflare Pages › Edit; Zone › Zone, DNS, Zone Settings, Single Redirect › Edit (all zones in the account) |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account id (shared with the deploy job) |

Running it locally (commit `infra/terraform.tfstate` afterwards, and don't run it while a CI apply is going):

```bash
cd infra
export TF_VAR_state_passphrase=… TF_VAR_account_id=… CLOUDFLARE_API_TOKEN=…
tofu init && tofu plan
```

Done by hand, outside OpenTofu: both tokens, the passphrase, and pointing the domain's nameservers at Namecheap to the two in the `name_servers` output.
