# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

websnap is a bash script that uses Playwright (via `websnap_capture.py`) for taking screenshots of web pages, extracting them as Markdown, or executing JavaScript against them. It outputs only the screenshot/Markdown path (or JS result) to stdout, making it easy to pipe into other commands.

Each invocation spawns a fresh browser instance—no state (cookies, localStorage, sessions) persists between calls.

## Dependencies

- `shot-scraper` - Python tool (install via `pipx install shot-scraper`). websnap uses shot-scraper's bundled Playwright and Python venv rather than calling shot-scraper directly.
- `freezedry-webpage` - git submodule at `vendor/freezedry-webpage`, pinned to one commit, which supplies the Markdown pipeline for `--format md`. Clone with `--recurse-submodules`, or run `git submodule update --init` in an existing clone and after any pull that changes the pin (a plain pull leaves the old commit checked out, with no warning). See `vendor/README.md` for how to update it.

## Usage

```bash
websnap <url|file> [options]
websnap http://example.com | xargs open  # take screenshot and open it
websnap http://example.com -f            # full page screenshot
websnap http://example.com -r 'document.title'  # run JS, output result
websnap page.html --format md            # local HTML file
websnap page.html --format md --base-url https://example.com/blog/post
```

## Architecture

Files:
- `websnap` (bash) — CLI interface, argument parsing, orchestration
- `websnap_capture.py` (Python) — Playwright-based capture with realistic HTTP headers
- `websnap_markdown.js` — websnap's in-page wrapper around freezedry-webpage's Markdown core (used by `--format md`): title fallback and YAML frontmatter
- `vendor/freezedry-webpage/` — git submodule of the freezedry-webpage extension; websnap injects its Markdown core and its vendored Readability, Turndown, and Turndown GFM plugin, unmodified. See `vendor/README.md`
- `tests/test_fetch.py` — live checks that websnap still loads a list of real sites (HTTP 200 plus expected page text); run `python3 tests/test_fetch.py` after any change to the user-agent, headers, or launch flags

Flow:
1. `websnap` parses command-line arguments for URL, dimensions, scroll offsets, output format, and mode flags
2. Discovers the Python interpreter from shot-scraper's pipx venv (which has Playwright installed)
3. If `-r` flag: runs `websnap_capture.py --run-js` and outputs the result directly
4. If `--format md`: runs `websnap_capture.py --markdown` (saves `/tmp/{filename}.md`) and outputs that path
5. Otherwise (png): generates output filename from URL (saved to `/tmp/`)
6. Calls `websnap_capture.py` with appropriate flags (omits height for `-f` full page mode)
7. When scroll offsets are provided, injects JavaScript to scroll before capture (adds 1s delay)
8. `websnap_capture.py` sets realistic HTTP-layer headers (Accept, Accept-Language, Sec-Fetch-*, sec-ch-ua, etc.) via Playwright's `extra_http_headers` to bypass anti-bot systems like Akamai. The default User-Agent and `sec-ch-ua` both take their Chrome version from `CHROME_VERSION` there, which must stay near current stable Chrome: some servers reject old versions (swicorps.org returns 403 below Chrome 140). `websnap` passes `--user-agent` only for `-u`.
9. `websnap_capture.py` waits for the page's load event, then up to 10s (`NETWORK_IDLE_TIMEOUT_MS`) for the network to go quiet (Playwright's `networkidle`), and captures anyway if it never does. Pages that keep polling, like CarMax, often never go quiet, and a hard `networkidle` wait used to fail on them after 30s.
10. Outputs only the file path to stdout for piping

### Markdown extraction (`--format md`)

After the page renders, `websnap_capture.py` reads five classic scripts (`MARKDOWN_SCRIPTS`) and injects each over the debugger's evaluate channel — `page.evaluate("(src) => { (0, eval)(src); }", source)` — rather than as `<script>` tags. This matters for two reasons: it is not subject to the page's CSP, and it still runs when the page's own JavaScript is disabled (`--no-js`), which `add_script_tag` would not. The scripts are, in order: the submodule's `extension/src/vendor/{readability,turndown,turndown-plugin-gfm}.js`, its `extension/src/lib/markdown-core.js` (defines `FDMarkdown`), and `websnap_markdown.js`. It then calls `window.__websnapExtractMarkdown()` via `page.evaluate` (which awaits the Promise it returns) and writes the returned string to the `.md` file. If the submodule is not checked out, `--markdown` exits before launching the browser with a message naming `git submodule update --init`.

websnap runs the extension's own Markdown core, so a fix there reaches websnap when the submodule is updated. Do not copy or port its logic into this repo; to change how pages are extracted, change freezedry-webpage and bump the submodule. `FDMarkdown.pageToMarkdown(document)` does the extraction and conversion and returns `{ body, title, byline, mode, articleTextLength }`, with no header. In short, a page that reads like a prose article goes through Readability, and anything else takes a full-page path that keeps only what the browser paints; both convert with Turndown and its GFM plugin. The header comment of `vendor/freezedry-webpage/extension/src/lib/markdown-core.js` is the source of truth for the details.

The submodule is not checked out in a new worktree, and a pull or `git rebase main` that changes the pinned commit leaves the old commit checked out. Run `git submodule update --init` in both cases. Otherwise `--format md` fails in the first case. In the second it silently runs the old core, and a `git add -A` would stage the old commit and undo the bump.

`websnap_markdown.js` adds only what websnap does differently from the extension:
- Output starts with a YAML frontmatter block (`title`, `url`, `date` = fetch time, and `author` when Readability found a byline). Strings are double-quoted and escaped so a `:`/`"`/newline can't break the block.
- The title falls back to the hostname, then to a local file's name, when the page has none.
- Unlike the extension, images are **not** inlined (websnap passes no `prepareContainer` hook) — they keep absolute URLs, which are `file://` URLs for a local file with no `--base-url` (websnap is text-first).

### `--no-js`

Sets Playwright's `java_script_enabled=False` on the context, so the page's own scripts never run and a client-side SPA can't rewrite the server-rendered HTML before capture. Works for both formats. It's essential for archived SPA snapshots (e.g. a Wayback `id_/` Medium URL): the raw HTML is server-rendered with the article, but Medium's client JS otherwise hydrates the DOM into its own 404. Because the Markdown libraries are injected over the evaluate channel (above), Readability still runs under `--no-js`. Under `--no-js`, `setTimeout` and `requestAnimationFrame` callbacks scheduled from `page.evaluate` never fire (Promise callbacks still do), and `page.evaluate` has no timeout, so anything websnap injects must not wait on a timer, or the capture hangs with no error. freezedry-webpage's `LIBRARY.md` holds its Markdown core to the same rule. Do not use it on genuinely client-rendered sites — they need their scripts to build the content at all.

### Local file input and `--base-url`

The input is a local file if one exists at that path (`websnap` checks this first, so `foo:bar.html` is a file); otherwise it must have a URL scheme or `websnap` exits with an error. `--base-url` must be `http(s)` and is rejected for URL input, including `file://` URLs.

`websnap_capture.py` serves a local file with a one-shot `page.route(..., times=1)` + `route.fulfill` as the response to `page.goto` — to `--base-url` if given, otherwise to the file's own `file://` URL. The later requests go out as usual, so relative assets load from the file's folder or from the base URL's site. This is why the behavior is the same for both:
- It parses as HTML whatever the extension. A plain `file://` load of an extensionless file is not parsed as HTML, which would break temp files.
- `document.URL`, and so the frontmatter `url`, is the real location. A `<base>` tag injected into the document couldn't do this.
- The response declares `charset=utf-8` when the bytes are valid UTF-8 (`html_content_type`), because over `http(s)` Chromium guesses a legacy encoding such as windows-1252 for undeclared text. Other bytes stay undeclared so the file's `<meta charset>` applies.

Output names come from the file's absolute path, not its basename, so two `index.html` files in different folders don't overwrite each other. Any name over 240 characters, from a deep path or a long URL, is cut to its last 200 characters plus a checksum prefix, to stay under the filesystem's 255-byte limit.

### Proxy env vars

Chromium ignores `http_proxy`/`https_proxy`, so `websnap_capture.py` passes them to `p.chromium.launch(proxy=...)` explicitly: the server is the first non-empty of `https_proxy`, `HTTPS_PROXY`, `http_proxy`, `HTTP_PROXY`, and `no_proxy`/`NO_PROXY` becomes the bypass list. This is what lets websnap work inside a sandbox that only allows localhost and exports a local filtering proxy (e.g. itsybitsy's); without it every page fails with `net::ERR_ACCESS_DENIED`. With no proxy var set, Chromium launches with no `proxy` option, as before.

## Known Limitations

- **Video codec support**: Headless Chromium (used by shot-scraper) has limited video codec support. Videos encoded with H.265/HEVC or other proprietary codecs won't load metadata, causing them to render at incorrect dimensions. H.264 videos generally work. This is a Chromium limitation, not a websnap issue.

- **Lazy-loaded content**: When using scroll offsets, websnap attempts to disable lazy loading and preload images before scrolling. However, JS-based lazy loading may still cause layout differences compared to a fully-scrolled browser session.

- **Bot detection (Akamai, Cloudflare, etc.)**: websnap sets realistic HTTP-layer headers (Accept, Accept-Language, Sec-Fetch-*, sec-ch-ua) to bypass most anti-bot checks. Sites with advanced behavioral analysis (mouse movement, JS challenges) may still detect automation. The `-u` flag allows overriding the user-agent if needed.
