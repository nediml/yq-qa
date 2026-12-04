// Answer slugs per topic. The Q&A topics index fetches this only for visitors who
// have opened answers in this browser, to show "X of N opened" on each topic card.
import { categories, inCategory } from '../lib/data';

export const GET = () =>
  new Response(
    JSON.stringify(Object.fromEntries(categories.map((c) => [c.slug, inCategory(c.slug).map((q) => q.slug)]))),
    { headers: { 'Content-Type': 'application/json' } },
  );
