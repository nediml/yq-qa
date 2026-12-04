// Search vocabulary for "did you mean": every word on at least 3 pages with its page
// count, most common first ("word count" per line). Pages are the ones search indexes:
// each video (title and transcript) and each answer (question and answer). The search box
// fetches it once a search has run and suggests a far more common spelling of a rare word
// ("taymiya" -> "taymiyyah", "judgement" -> "judgment"). Folding matches Search.astro's.
import { allVideos, questions, transcript } from '../lib/data';

const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[ʿʾ'’‘`]/g, '');
const wordsOf = (text: string, into: Set<string>) => {
  for (const w of fold(text).match(/\p{Script=Latin}[\p{Script=Latin}\p{N}-]*/gu) ?? [])
    for (const p of w.split('-')) if (p.length >= 3 && p.length <= 24) into.add(p);
};

export const GET = () => {
  const df = new Map<string, number>();
  const page = (texts: string[]) => {
    const seen = new Set<string>();
    for (const t of texts) wordsOf(t, seen);
    for (const w of seen) df.set(w, (df.get(w) ?? 0) + 1);
  };
  for (const v of allVideos) page([v.title, ...(transcript(v.id) ?? []).map((p) => p.text)]);
  for (const q of questions) page([q.question, q.asked ?? '', q.answer]);
  const lines = [...df].filter(([, n]) => n >= 3)
    .sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))
    .map(([w, n]) => `${w} ${n}`);
  return new Response(lines.join('\n') + '\n', { headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
};
