// @ts-check
import { defineConfig } from 'astro/config';

// Two builds of the same site:
// - GitHub Pages project site (default): https://nediml.github.io/yq-qa/
// - Cloudflare Pages at the domain root: SITE_URL=https://yasirqadhi.info BASE_PATH=/
const site = process.env.SITE_URL || 'https://nediml.github.io';
const base = process.env.BASE_PATH || '/yq-qa';
const prefix = base.replace(/\/$/, '');

export default defineConfig({
  site,
  base,
  trailingSlash: 'always',
  // Pages removed as duplicates keep their (indexed) URLs working. Astro adds the
  // base to the source path but not to the destination, so the destination spells it out.
  redirects: {
    // Ask Shaykh YQ #3 repeats Q&A Night 1's organ-donation answer.
    '/q/organ-donation-registering-on-drivers-license/': `${prefix}/q/is-organ-donation-permissible/`,
  },
});
