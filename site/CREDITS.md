# Media credits

## media/hero.mp4, media/hero-960.mp4, media/hero.jpg

- Title: Sun rays pass through the clouds in the mountains
- Author: Mixkit (no individual author is named on the item page)
- Source page: https://mixkit.co/free-stock-video/sun-rays-pass-through-the-clouds-in-the-mountains-4113/
- Licence: Mixkit Stock Video Free License (https://mixkit.co/license/#videoFree). Free for commercial and non-commercial projects; download, copy, modify, distribute and publicly perform permitted; attribution not required.
- Date fetched: 2026-11-15
- Changes: twelve seconds of the 1080p file, with a bloom added (a blurred copy screened back over the picture), blacks lifted, a warm tint, slight softening, audio removed, the end crossfaded into the start so it loops, re-encoded to H.264 at 1920 and 960 wide. The JPEG is one frame.

To swap the hero clip, replace these three files and keep the names.

## media/relate-lockup.svg

- Title: "relate by neo4j" lockup, as shown in the navigation bar of relatedb.ai
- Owner: Neo4j, Inc. Relate, Neo4j and their logos are trademarks of Neo4j, Inc.
- Source: the inline SVG in the header of https://relatedb.ai/ (`<a class="lockup">`), saved as a standalone file. One change: `fill="currentColor"` became `fill="#FFFFFF"`, the colour their own dark navbar shows it in, and the class and aria attributes were replaced with a label. Paths are untouched. Their website's source is https://github.com/relatedb/relate-web (Apache-2.0); that licence covers the code, not the trademarks.
- Terms: the Official Rules of the Relate by Neo4j Hackathon (https://relate.devpost.com/rules), section "Marks": entrants "may use the Relate name, logo, and mascot ... in your submission only to identify the Product, in line with the Neo4j brand guidelines made available on the Contest page", and may not suggest that Neo4j endorses the project.
- Date fetched: 2026-11-15
- Use here: shown once under the words "Built on", with a line stating the trademark and that Premise is not endorsed by Neo4j.
- Note: no brand-guidelines link was found on the contest pages when this was fetched. If this page is used outside the hackathon submission, check the terms again or remove the logo.

## watch-page.png

A screenshot of Premise's own watch page (`premise demo --watch`), also used by the documentation (`docs.md`).

## relate/ (the graph explorer's engine)

- What: Relate compiled to WebAssembly, the npm package `@relate/relate-wasm` 1.4.0, used by `graph.html` and the landing page's "Run with Relate".
- Source: https://registry.npmjs.org/@relate/relate-wasm/-/relate-wasm-1.4.0.tgz (repository https://github.com/relatedb/relate). Tarball sha1 39ece5f382f2f20a39525ca62149de0dfcd3fe51 and sha512 integrity `sha512-lpnuS2iPzUaQPXNw8TRU1d53BJ122KiiOx8RTQSPAoWQvbqUqHm1xRxWpFn1tHl79azYOh+Gsje4oDHzIOV9rw==`, both as `npm view @relate/relate-wasm@1.4.0 dist` gives. `relate_bg.wasm` sha256 ea63227921a9db5d9aea7a1491a0ce2ceaef23b4a70b3e47299835d591e30eaa, 7,166,602 bytes.
- Licence: Apache-2.0. The tarball has no licence file, so `relate/LICENSE.txt` is the one in the `relate-db` 1.0.1 Python wheel from the same project.
- Date fetched: 2026-11-29. Unpacked by hand, no install scripts run.
- Files kept, unchanged and unrenamed: `relate.js`, `relate_bg.wasm`, `trap.js`, `package.json`, `snippets/relate-wasm-99c3792ca9f5496c/js/opfs.js`. Left out: the TypeScript declarations, the README and a duplicate `opfs.js`.
- Version: the page loads exported JSON, not the store file, so store-format compatibility does not decide it. The CLI and Python package the docs name are still 1.0.1. Every step's query on the nine examples returns the same rows in 1.4.0 as the store gives with `relate-db` 1.0.1, and the page checks this again on every load.
- Before 1.4.0 the page ran 1.0.1 (tarball sha1 5aa60971245626ccc6340013e7804f320d55091a, `relate_bg.wasm` 6,932,319 bytes, fetched 2026-11-21).
