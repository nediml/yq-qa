// Build-time data layer: reads ../data and ../taxonomy.yaml once per build.
import fs from 'node:fs';
import path from 'node:path';
import YAML from 'yaml';
import { marked } from 'marked';

const ROOT = path.resolve(process.cwd(), '..');
export const PAGE_SIZE = 24;
export const SCHOLAR = 'Shaykh Dr. Yasir Qadhi';

export interface Sub { slug: string; name: string }
export interface Category { slug: string; name: string; description: string; subs: Sub[] }
export interface Chapter { start: number; end: number; title: string }
export interface Mark { start: number; title: string }
export interface Video {
  id: string; title: string; channel: string; channelHandle: string;
  playlists: string[]; uploadDate: string | null; duration: number; chapters: Chapter[];
}
export interface Playlist {
  id: string; title: string; channel: string; href?: string;  // href: YouTube page when not a playlist
  kind: 'channel' | 'other' | 'extra' | 'theme';  // his channel's playlists, his uploads in none, other channels' Q&A, a theme
  videos: Video[];
}
export interface Question {
  id: string; videoId: string; index: number; slug: string; question: string; asked?: string;
  answer: string; start: number; end: number; category: string; subcategory: string; tags: string[];
  // derived
  video: Video; html: string; excerpt: string; words: number;
}

const readJsonDir = <T>(dir: string): T[] =>
  fs.existsSync(dir)
    ? fs.readdirSync(dir).filter((f) => f.endsWith('.json')).sort()
        .map((f) => JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')) as T)
    : [];

export const slugify = (s: string) =>
  s.toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/['’]/g, '')
    .replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

const plain = (md: string) =>
  md.replace(/^>\s?/gm, '').replace(/[*_`#]/g, '').replace(/\s+/g, ' ').trim();

// Answers are edited speech and often open with a spoken warm-up ("Okay, so…", "That's a very
// good question."). Excerpts skip it so list previews and link descriptions start on substance.
// "Yes" and "No" are answers, not filler, and stay.
const FILLER = [
  /^(?:okay|ok|alright|all right|right|now|so|well|yeah|see|look|listen|again|and|oh|i mean|honestly|actually|basically|you know|bismillah|subhanallah)\s*[,.:;!…—–-]+\s+/i,
  /^(?:okay |ok |alright |now |well |and |yeah )*so,?\s+(?=\p{L})/iu,
  /^(?:now|and|well|okay|again) (?=(?:this|that|the|it|there|we|i|you|if|in|as|our|one|what|when|with|regarding|firstly|first)\b)/i,
  /^(?:(?:that|this|it)(?:'s| is| was) |what )?(?:a |an )?(?:(?:very|really|truly|quite|such an?) )*(?:good|excellent|great|interesting|important|beautiful|nice|wonderful|fantastic|valid|fair|deep|profound|common|difficult|tough|sensitive|tricky)(?:,? (?:and )?(?:very |really )?\p{L}+)? (?:question|point)(?:[.!:…]+|,(?! (?:don't|isn't|is it|no|right)\b)(?: (?:and|so|but|actually|honestly))?| (?:and|so)(?= ))\s+/iu,
];
export const skipFiller = (t: string) => {
  let out = t;
  for (let again = true; again; ) {
    again = false;
    for (const re of FILLER) {
      const cut = out.replace(re, '');
      if (cut !== out && cut.length >= 60) { out = cut; again = true; }
    }
  }
  return out === t ? t : out.replace(/^\p{Ll}/u, (c) => c.toUpperCase());
};

const excerpt = (md: string, n = 190) => {
  const t = skipFiller(plain(md));
  return t.length <= n ? t : t.slice(0, t.lastIndexOf(' ', n)) + '…';
};

export const mmss = (sec: number) => {
  const s = Math.floor(sec), h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const p = (x: number) => String(x).padStart(2, '0');
  return h ? `${h}:${p(m)}:${p(r)}` : `${p(m)}:${p(r)}`;
};

export const formatDate = (d: string | null) =>
  d ? new Date(d + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }) : '';

export const ytUrl = (id: string, start = 0) =>
  `https://www.youtube.com/watch?v=${id}${start ? `&t=${Math.floor(start)}s` : ''}`;

// ---------- load ----------
export const categories: Category[] = YAML.parse(fs.readFileSync(path.join(ROOT, 'taxonomy.yaml'), 'utf8'));
export const videos = new Map(readJsonDir<Video>(path.join(ROOT, 'data/videos')).map((v) => [v.id, v]));

export const questions: Question[] = readJsonDir<Omit<Question, 'video' | 'html' | 'excerpt' | 'words'>>(
  path.join(ROOT, 'data/questions'),
)
  .filter((q) => videos.has(q.videoId))
  .map((q) => ({
    ...q,
    video: videos.get(q.videoId)!,
    html: marked.parse(q.answer, { async: false }) as string,
    excerpt: excerpt(q.answer),
    words: q.answer.split(/\s+/).length,
  }))
  // newest video first, then in video order
  .sort((a, b) =>
    (b.video.uploadDate ?? '').localeCompare(a.video.uploadDate ?? '') ||
    a.videoId.localeCompare(b.videoId) || a.index - b.index);

// Videos with at least one question. data/videos also holds clips that only repeat
// a session (see duplicates below); those get no page and don't count.
export const published = [...videos.values()].filter((v) => questions.some((q) => q.videoId === v.id));

// Clips that repeat part of a published session (written by pipeline/dedupe.py).
// Each one is linked from the question pages it covers, at the matching time.
interface Duplicate { of: string; from: number; to: number; score: number; questions: { id: string; clipStart: number }[] }
const dupFile = path.join(ROOT, 'data/duplicates.json');
const duplicates: Record<string, Duplicate> = fs.existsSync(dupFile) ? JSON.parse(fs.readFileSync(dupFile, 'utf8')) : {};

export const alsoOn = (questionId: string) =>
  Object.entries(duplicates).flatMap(([id, d]) =>
    videos.has(id)
      ? d.questions.filter((x) => x.id === questionId).map((x) => ({ video: videos.get(id)!, start: x.clipStart }))
      : []);

// ---------- the index: playlists in the channel's order (pipeline/channel.py) ----------
const channelFile = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/channel.json'), 'utf8')) as {
  playlists: { id: string; title: string; videos: string[] }[];
  other: string[];
  extra: { id: string; title: string; channel: string; url?: string; videos: string[] }[];
  uploads?: [string, string | null][];  // newest first, approximate dates
  avatar?: string | null;
};
export const channelAvatar = channelFile.avatar ?? null;
const resolve = (ids: string[]) => ids.filter((id) => videos.has(id)).map((id) => videos.get(id)!);
export const channelPlaylists: Playlist[] = channelFile.playlists.map((p) => ({
  id: p.id, title: p.title, channel: 'Yasir Qadhi', kind: 'channel', videos: resolve(p.videos),
}));
export const otherUploads: Playlist = {
  id: 'other', title: 'Other uploads', channel: 'Yasir Qadhi', kind: 'other', videos: resolve(channelFile.other),
};
export const extraPlaylists: Playlist[] = channelFile.extra.map((p) => ({
  id: p.id, title: p.title, channel: p.channel, href: p.url, kind: 'extra', videos: resolve(p.videos),
}));
export const allPlaylists = [...channelPlaylists, otherUploads, ...extraPlaylists];
// sources.yaml qa_playlists: their videos are edited into Q&A answers (dedupe.py, EDITING.md).
export const qaPlaylistIds = new Set<string>(
  YAML.parse(fs.readFileSync(path.join(ROOT, 'sources.yaml'), 'utf8')).qa_playlists ?? [],
);

const memberOf = new Map<string, Playlist[]>();
for (const p of allPlaylists) for (const v of p.videos) memberOf.set(v.id, [...(memberOf.get(v.id) ?? []), p]);
export const playlistsOf = (v: Video) => memberOf.get(v.id) ?? [];

// When a playlist last got a video: the exact upload date once a video is downloaded,
// else the channel tab's approximate one ("3 years ago"). Ties go by upload order.
const uploadOrder = new Map((channelFile.uploads ?? []).map(([id, d], i) => [id, { i, d }]));
const dated = (v: Video) => v.uploadDate ?? uploadOrder.get(v.id)?.d ?? '';
export const latest = (p: Playlist) => {
  let date = '', rank = Infinity;
  for (const v of p.videos) {
    const d = dated(v);
    if (d > date) date = d;
    rank = Math.min(rank, uploadOrder.get(v.id)?.i ?? Infinity);
  }
  return { date, rank };
};
export const byLatest = (a: Playlist, b: Playlist) => {
  const x = latest(a), y = latest(b);
  return y.date.localeCompare(x.date) || x.rank - y.rank;
};

// Every video gets a page, transcribed or not.
export const allVideos = [...videos.values()];
// Newest upload first (same dating as playlists); ties go by the channel's upload order.
const rankOf = (v: Video) => uploadOrder.get(v.id)?.i ?? Infinity;
export const newestVideos = [...allVideos].sort((a, b) => dated(b).localeCompare(dated(a)) || rankOf(a) - rankOf(b));

// ---------- themes (themes.yaml; data/themes.json, written by pipeline/themes.py) ----------
export interface Theme extends Playlist {
  slug: string; about: string; heading: string;
  series: Playlist[];  // whole playlists on this subject
  talks: Video[];      // single talks, newest first
  clips: Video[];      // short Q&A videos, newest first
  topics: { name: string; href: string; n: number }[];  // the Q&A topics on the same subject
}
const themeConf = YAML.parse(fs.readFileSync(path.join(ROOT, 'themes.yaml'), 'utf8')) as {
  headings: { name: string; themes: { slug: string; name: string; about: string }[] }[];
  series: Record<string, string[]>;
  topics: Record<string, string>;
};
const readMap = <T>(file: string): Record<string, T> => {
  const f = path.join(ROOT, 'data', file);
  return fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : {};
};
const videoThemes = readMap<string[]>('themes.json');
// Second uploads of a talk (pipeline/same_talk.py): a theme lists the talk once.
const sameTalk = readMap<string>('same_talk.json');
export const isCopy = (id: string) => id in sameTalk && videos.has(sameTalk[id]);

export const themes: Theme[] = themeConf.headings.flatMap((h) => h.themes.map((t) => {
  const mine = newestVideos.filter((v) => !isCopy(v.id) && videoThemes[v.id]?.includes(t.slug));
  const series = allPlaylists.filter((p) => p.videos.length && themeConf.series[p.id]?.includes(t.slug))
    .sort((a, b) => b.videos.length - a.videos.length);
  const inSeries = new Set(series.flatMap((p) => p.videos.map((v) => v.id)));
  const isClip = (v: Video) => playlistsOf(v).some((p) => qaPlaylistIds.has(p.id));
  const single = mine.filter((v) => !inSeries.has(v.id));
  const topics = Object.entries(themeConf.topics).filter(([, slug]) => slug === t.slug).map(([key]) => {
    const [cat, subSlug] = key.split('/');
    const c = categories.find((x) => x.slug === cat)!;
    const n = questions.filter((q) => q.category === cat && (subSlug ? q.subcategory === subSlug : themeOfTopic(q) === t.slug)).length;
    return { name: subSlug ? c.subs.find((s) => s.slug === subSlug)!.name : c.name, href: `/category/${key}/`, n };
  }).filter((x) => x.n);
  // The picture: the newest talk that is mainly about this, so neighbouring themes differ.
  const lead = mine.find((v) => videoThemes[v.id][0] === t.slug && !isClip(v)) ?? mine[0];
  return {
    ...t, id: t.slug, title: t.name, channel: '', kind: 'theme' as const, heading: h.name,
    videos: lead ? [lead, ...mine.filter((v) => v !== lead)] : [],
    series, topics, talks: single.filter((v) => !isClip(v)), clips: single.filter(isClip),
  };
}));
function themeOfTopic(q: Question): string | undefined {
  return themeConf.topics[`${q.category}/${q.subcategory}`] ?? themeConf.topics[q.category];
}
export const themeHeadings = themeConf.headings.map((h) => ({ name: h.name, themes: themes.filter((t) => t.heading === h.name && t.videos.length) }));
export const themesOf = (v: Video) => (videoThemes[v.id] ?? []).flatMap((s) => themes.filter((t) => t.slug === s));
// Themes an edited answer is found under: its topic's, else its video's.
export const themesOfQuestion = (q: Question) => {
  const t = themeOfTopic(q);
  return t ? themes.filter((x) => x.slug === t) : themesOf(q.video);
};

// ---------- transcripts (data/transcripts, written by pipeline/export.py) ----------
const TDIR = path.join(ROOT, 'data/transcripts');
const transcribed = new Set(
  fs.existsSync(TDIR) ? fs.readdirSync(TDIR).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5)) : [],
);
export const hasTranscript = (id: string) => transcribed.has(id);
// Videos whose automatic transcript was nonsense throughout, so none is shown.
const unreadable: Record<string, 'urdu' | 'garbled'> = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/unreadable.json'), 'utf8'));
export const unreadableOf = (id: string) => unreadable[id];
export const hours = (vs: Video[]) => vs.reduce((s, v) => s + (v.duration || 0), 0) / 3600;

export interface Para { start: number; text: string; chapter?: string; dir: 'ltr' | 'rtl' }

// Direction by majority script, not by the first letter (which is what dir="auto" uses):
// an English paragraph that opens with an Arabic phrase must still read left to right.
// Letters only (\p{L}), so Arabic vowel marks do not count double.
const RTL = /(?=\p{L})[\p{Script=Arabic}\p{Script=Hebrew}]/gu;
const LTR = /\p{Script=Latin}/gu;
export const textDir = (t: string): 'ltr' | 'rtl' =>
  (t.match(RTL)?.length ?? 0) > (t.match(LTR)?.length ?? 0) ? 'rtl' : 'ltr';

// Whisper sometimes loops over silence or music ("A'a'a'a…", "hul'a-hul'a-…").
// A run of a short unit repeated 6+ times shrinks to three repeats and an ellipsis;
// a line that was mostly such a run is noise.
const LOOP = /(.{1,8}?)\1{5,}(?![\p{L}\p{M}\p{N}])/gsu;
function clean(text: string): { text: string; noise: boolean } {
  let looped = 0;
  const out = text.replace(LOOP, (run: string, unit: string) => {
    if (run.length < 16 || !/\S/.test(unit)) return run;
    looped += run.length;
    return unit.repeat(3).trimEnd() + '…' + (/\s$/.test(run) ? ' ' : '');
  });
  return { text: out, noise: looped >= 0.8 * text.length };
}

// Whisper segments are a few seconds each; join them into ~30–60 s paragraphs,
// breaking at a sentence end or a pause. Each paragraph gets a timestamp anchor.
// A chapter (see chaptersOf) always starts a new paragraph, which carries its title and the
// chapter's own time: the words may come later, after a recitation that has no text (loops.py).
export function transcript(id: string, marks: Mark[] = []): Para[] | null {
  if (!transcribed.has(id)) return null;
  const segs = JSON.parse(fs.readFileSync(path.join(TDIR, id + '.json'), 'utf8')).segments as [number, number, string][];
  const out: (Omit<Para, 'dir'> & { said: number; end: number })[] = [];
  const untold = (m: Mark) => ({ start: m.start, said: m.start, end: m.start, text: '', chapter: m.title }); // a chapter without words
  let mi = 0;
  for (const [start, end, raw] of segs) {
    let mark: Mark | undefined;
    while (mi < marks.length && start >= marks[mi].start - 0.001) {
      if (mark && mark.start < marks[mi].start) out.push(untold(mark));
      mark = marks[mi++];
    }
    const { text, noise } = clean(raw);
    if (noise && !mark) continue;
    const cur = out[out.length - 1];
    const len = cur ? start - cur.said : 0;
    if (!cur || mark || len >= 60 || (len >= 30 && /[.?!]["”’']?$/.test(cur.text)) || (len >= 15 && start - cur.end >= 2.5))
      out.push({ start: mark?.start ?? start, said: start, end, text, chapter: mark?.title });
    else { cur.text += ' ' + text; cur.end = end; }
  }
  if (out.length) out.push(...marks.slice(mi).map(untold));
  return out.map(({ start, text, chapter }) => ({ start, text, chapter, dir: textDir(text) }));
}

// A video's chapters: the ones made from its transcript (pipeline/chapters.py,
// data/chapters/<id>.json), else the video's own YouTube chapters.
const made = new Map(
  readJsonDir<{ id: string; chapters: Mark[] }>(path.join(ROOT, 'data/chapters')).map((c) => [c.id, c.chapters]),
);
export function chaptersOf(v: Video): { source: 'transcript' | 'youtube'; marks: Mark[] } | null {
  const m = made.get(v.id);
  if (m && m.length) return { source: 'transcript', marks: m };
  const yt = (v.chapters ?? []).map((c) => ({ start: c.start, title: /^<Untitled Chapter \d+>$/.test(c.title) ? 'Opening' : c.title }));
  return yt.length > 1 ? { source: 'youtube', marks: yt } : null;
}

// A video's short summary (pipeline/summaries.py, data/summaries/<id>.json): one line for the
// whole video, then a sentence per chapter. Sentences are matched to the chapters by start time,
// so one written for chapters that have since changed is left out.
export interface Summary { text: string; sections: (Mark & { text: string })[] }
const summaries = new Map(
  readJsonDir<{ id: string; summary: string; sections: { start: number; text: string }[] }>(path.join(ROOT, 'data/summaries')).map((s) => [s.id, s]),
);
export function summaryOf(v: Video): Summary | null {
  const s = summaries.get(v.id);
  if (!s) return null;
  const said = new Map(s.sections.map((x) => [x.start, x.text]));
  const marks = chaptersOf(v)?.marks ?? [];
  const sections = marks.some((m) => said.get(m.start)) ? marks.map((m) => ({ ...m, text: said.get(m.start) ?? '' })) : [];
  return s.summary || sections.length ? { text: s.summary, sections } : null;
}

// The clip a video repeats, if pipeline/dedupe.py found one.
export const duplicateOf = (id: string) => {
  const d = duplicates[id];
  return d && videos.has(d.of) ? { session: videos.get(d.of)!, from: d.from, to: d.to } : null;
};

// glossary.yaml: spelling variants -> one form. Transcripts are exported with the
// canonical form; search rewrites a query's variants the same way.
export const aliases: [string, string][] = Object.entries(
  YAML.parse(fs.readFileSync(path.join(ROOT, 'glossary.yaml'), 'utf8')) as Record<string, string[]>,
).flatMap(([canon, vs]) => vs.map((v) => [v.toLowerCase(), canon.toLowerCase()] as [string, string]))
  .sort((a, b) => b[0].length - a[0].length);

// Canonical forms of the glossary variants used in a text (e.g. a title saying
// "Madhab" -> ["madhhab"]). Pages index these invisibly, so a normalised query
// still finds titles and edited answers that use another spelling.
const variantRes = aliases.map(([v, c]) => [new RegExp(`(^|[^\\w'’])${v.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\w'’])`, 'i'), c] as const);
export const glossaryTerms = (text: string) => [...new Set(variantRes.filter(([re]) => re.test(text)).map(([, c]) => c))];

// ---------- lookups ----------
export const category = (slug: string) => categories.find((c) => c.slug === slug)!;
export const sub = (cat: string, slug: string) => category(cat).subs.find((s) => s.slug === slug)!;

export const inCategory = (cat: string, subSlug?: string) =>
  questions.filter((q) => q.category === cat && (!subSlug || q.subcategory === subSlug));

export const inVideo = (videoId: string) =>
  questions.filter((q) => q.videoId === videoId).sort((a, b) => a.index - b.index);

export const tags = (() => {
  const m = new Map<string, { slug: string; name: string; items: Question[] }>();
  for (const q of questions)
    for (const t of q.tags) {
      const slug = slugify(t);
      if (!m.has(slug)) m.set(slug, { slug, name: t, items: [] });
      m.get(slug)!.items.push(q);
    }
  return m;
})();

export function related(q: Question, n = 8): Question[] {
  const tagSet = new Set(q.tags.map(slugify));
  return questions
    .filter((o) => o.id !== q.id)
    .map((o) => ({
      o,
      score:
        (o.subcategory === q.subcategory && o.category === q.category ? 3 : 0) +
        (o.category === q.category ? 1 : 0) +
        2 * o.tags.filter((t) => tagSet.has(slugify(t))).length,
    }))
    .filter((x) => x.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, n)
    .map((x) => x.o);
}

export function pages<T>(items: T[], size = PAGE_SIZE): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));
  return out.length ? out : [[]];
}

// Site is served under a base path on GitHub Pages (/yq-qa/). Every internal
// link goes through url(): url('/q/x/') -> '/yq-qa/q/x/'.
const BASE = import.meta.env.BASE_URL.replace(/\/$/, '');
export const url = (p: string) => BASE + p;

export const pageUrl = (base: string, n: number) => url(n <= 1 ? base : `${base}page/${n}/`);

// ---------- presentation helpers ----------
export const thumb = (id: string, size: 'mq' | 'hq' = 'mq') => `https://i.ytimg.com/vi/${id}/${size}default.jpg`;
// A stable hue per topic for its monogram tile.
export const hueOf = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
export const readMinutes = (words: number) => Math.max(1, Math.round(words / 220));
