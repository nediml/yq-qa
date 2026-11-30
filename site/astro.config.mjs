// @ts-check
import { defineConfig } from 'astro/config';

// Published as a GitHub Pages project site: https://nediml.github.io/yq-qa/
export default defineConfig({
  site: 'https://nediml.github.io',
  base: '/yq-qa',
  trailingSlash: 'always',
  // Pages removed as duplicates keep their (indexed) URLs working. Astro adds the
  // base to the source path but not to the destination, so the destination spells it out.
  redirects: {
    // Ask Shaykh YQ #3 repeats Q&A Night 1's organ-donation answer.
    '/q/organ-donation-registering-on-drivers-license/': '/yq-qa/q/is-organ-donation-permissible/',
  },
});
