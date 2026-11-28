# Vendored code

`vendor/freezedry-webpage` is a git submodule of
[adamwulf/freezedry-webpage](https://github.com/adamwulf/freezedry-webpage),
the Chrome extension whose "Export as Markdown" websnap's `--format md` shares.
websnap runs these files from it unmodified, and has no build step:

| File in the submodule | Defines |
|---|---|
| `extension/src/vendor/readability.js` | `Readability` (`@mozilla/readability`) |
| `extension/src/vendor/turndown.js` | `TurndownService` (`turndown`) |
| `extension/src/vendor/turndown-plugin-gfm.js` | `turndownPluginGfm` (`turndown-plugin-gfm`) |
| `extension/src/lib/markdown-core.js` | `FDMarkdown` (`pageToMarkdown`, `composeDocument`) |

Library versions, licenses, and sources are in the submodule's
`extension/src/vendor/README.md`.

`websnap_capture.py` reads these four files, then `websnap_markdown.js`, and
evaluates each one over the debugger's evaluate channel
(`page.evaluate("(src) => { (0, eval)(src); }", source)`). This channel is not
subject to the page's CSP and still runs when the page's own JavaScript is
disabled (`--no-js`). A `<script>` tag would not. Each file is a classic
script, so its top-level `var`/`function` declarations, or its assignment to
`globalThis`, become globals under indirect `eval`. A top-level `const`, `let`,
or `class` would not.

`markdown-core.js` does all of the extraction and conversion and returns the
Markdown body with no header. `websnap_markdown.js` adds only websnap's title
fallback and YAML frontmatter. websnap calls `FDMarkdown.pageToMarkdown(document)`
with no options, so images keep their absolute URLs (the extension inlines them).

freezedry-webpage keeps these four paths and the no-options call stable for
websnap; its `LIBRARY.md` is the contract. If a path moves upstream, update
`MARKDOWN_SCRIPTS` in `websnap_capture.py`.

## Updating

The submodule is pinned to one freezedry-webpage commit. To move it to the
latest `main`:

```bash
git submodule update --init --remote vendor/freezedry-webpage
git add vendor/freezedry-webpage
git commit -m "Update freezedry-webpage to <short sha>"
```

(`--init` matters in a fresh clone or worktree, where the submodule is not
checked out yet and `--remote` alone does nothing.)

Before committing:
- Run `--format md` on a few pages (an article, a list page, and a local file)
  to check the output.
- If upstream changed what the Markdown looks like, or which pages take the
  article or full-page path, update the "Markdown format" section of
  `README.md`, which describes that behavior for users.
- If upstream moved any of the four files above, update `MARKDOWN_SCRIPTS`.

## Checking it out

A fresh clone needs the submodule too:

```bash
git clone --recurse-submodules https://github.com/adamwulf/websnap.git
```

In an existing clone, run this after any `git pull` that adds the submodule or
changes its pinned commit:

```bash
git submodule update --init
```

A plain `git pull` does not move the submodule, so until you run that,
`--format md` keeps running the freezedry-webpage commit you already have, with
no warning. `git config submodule.recurse true` makes `git pull` update it for
you. Only when the submodule was never checked out does `--format md` exit with
a message saying to run that command. Screenshots and `-r` don't use the
submodule.
