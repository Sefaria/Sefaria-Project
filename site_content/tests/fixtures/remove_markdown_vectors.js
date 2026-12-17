// Regenerates remove_markdown_vectors.json from the real npm package:
//   npm pack remove-markdown@0.5.2 && tar xzf remove-markdown-0.5.2.tgz
//   node remove_markdown_vectors.js ./package/index.js remove_markdown_inputs.json remove_markdown_vectors.json
// The line split mirrors the Strapi mobile-message service: drop &nbsp;, strip, split, trim, drop blanks.
const rm = require(process.argv[2]);
const fs = require('fs');
const inputs = JSON.parse(fs.readFileSync(process.argv[3]));
const proc = (t) =>
  rm(t.replace(/&nbsp;/g, ''))
    .split('\n')
    .map((l) => l.trim())
    .filter((l) => l.length);
const out = inputs.map(([name, input]) => ({ name, input, removeMarkdown: rm(input), lines: proc(input) }));
fs.writeFileSync(process.argv[4], JSON.stringify(out, null, 1) + '\n');
