#!/usr/bin/env python3
"""
websnap_capture.py - Playwright-based web capture with realistic browser headers.

Replaces shot-scraper for websnap, setting HTTP-layer headers that anti-bot
systems (Akamai, Cloudflare, etc.) expect from a real browser.
"""

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


# How long to wait, once the page has loaded, for its network to go quiet
# (networkidle) so late content can arrive. Some pages never go quiet because
# they keep polling (CarMax), so after this the page is captured as it is.
NETWORK_IDLE_TIMEOUT_MS = 10_000

# The Chrome major version websnap claims to be, in both the User-Agent and
# sec-ch-ua. Keep it near current stable Chrome: some servers reject old
# versions outright (swicorps.org returns 403 below Chrome 140). Run
# tests/test_fetch.py after changing it.
CHROME_VERSION = "157"

# Headers that a real Chrome/Brave browser sends on every navigation request.
# These must be set at the HTTP layer (Playwright extra_http_headers), not JS.
DEFAULT_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Sec-GPC": "1",
    "Upgrade-Insecure-Requests": "1",
    "sec-ch-ua": f'"Not:A-Brand";v="99", "Chromium";v="{CHROME_VERSION}"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"macOS"',
}

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    f"Chrome/{CHROME_VERSION}.0.0.0 Safari/537.36"
)

# Directory holding this script, websnap_markdown.js, and vendor/.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# The freezedry-webpage extension's sources, from the git submodule at
# vendor/freezedry-webpage (see vendor/README.md). websnap runs its Markdown
# core and vendored libraries unmodified.
FREEZEDRY_SRC = os.path.join(SCRIPT_DIR, "vendor", "freezedry-webpage", "extension", "src")

# Classic scripts injected (in order) into the rendered page for --markdown: the
# three libraries define the Readability / TurndownService / turndownPluginGfm
# globals, markdown-core.js defines FDMarkdown against them, and
# websnap_markdown.js defines window.__websnapExtractMarkdown() on top of it.
MARKDOWN_SCRIPTS = [
    os.path.join(FREEZEDRY_SRC, "vendor", "readability.js"),
    os.path.join(FREEZEDRY_SRC, "vendor", "turndown.js"),
    os.path.join(FREEZEDRY_SRC, "vendor", "turndown-plugin-gfm.js"),
    os.path.join(FREEZEDRY_SRC, "lib", "markdown-core.js"),
    os.path.join(SCRIPT_DIR, "websnap_markdown.js"),
]

# Proxy env vars, in priority order. Chromium ignores these, so a sandbox that
# only allows localhost and exports a local filtering proxy (e.g. itsybitsy's)
# would otherwise see every request fail with net::ERR_ACCESS_DENIED.
PROXY_ENV_VARS = ["https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY"]


def proxy_from_env():
    """Return a Playwright proxy dict built from the proxy env vars, or None."""
    server = next((os.environ[name] for name in PROXY_ENV_VARS if os.environ.get(name)), None)
    if not server:
        return None
    proxy = {"server": server}
    bypass = os.environ.get("no_proxy") or os.environ.get("NO_PROXY")
    if bypass:
        proxy["bypass"] = bypass
    return proxy


def html_content_type(body):
    """Return the Content-Type for serving a local file's bytes.

    Over http(s), Chromium guesses a legacy encoding such as windows-1252 for
    undeclared text, which garbles UTF-8 in a file with no <meta charset>. Bytes
    that aren't valid UTF-8 stay undeclared here so the file's own <meta charset>
    still applies.
    """
    try:
        body.decode("utf-8")
    except UnicodeDecodeError:
        return "text/html"
    return "text/html; charset=utf-8"


def main():
    parser = argparse.ArgumentParser(description="Capture web pages with realistic headers")
    parser.add_argument("url", help="URL, or path to a local HTML file, to capture")
    parser.add_argument("--base-url",
                        help="Load the local HTML file as if it were served from "
                             "this URL, instead of from its own folder")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--output", help="Output file path")
    parser.add_argument("--javascript", help="JavaScript to execute before capture")
    parser.add_argument("--run-js", help="Run JavaScript and output result (no screenshot)")
    parser.add_argument("--markdown", action="store_true",
                        help="Extract the page as Markdown instead of a screenshot")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    parser.add_argument("--reduced-motion", action="store_true")
    parser.add_argument("--full-page", action="store_true")
    parser.add_argument("--no-js", action="store_true",
                        help="Disable the page's own JavaScript (capture the "
                             "server-rendered HTML before any client hydration)")

    args = parser.parse_args()

    # --markdown needs the freezedry-webpage submodule. A clone made without
    # --recurse-submodules, or an older clone updated with a plain pull, has an
    # empty vendor/freezedry-webpage, so say how to fix that up front.
    if args.markdown:
        missing = [path for path in MARKDOWN_SCRIPTS if not os.path.isfile(path)]
        if missing:
            print("Markdown extraction failed: " + missing[0] + " not found.\n"
                  "Check out the freezedry-webpage submodule with:\n"
                  "  cd " + shlex.quote(SCRIPT_DIR) + " && git submodule update --init",
                  file=sys.stderr)
            sys.exit(1)

    with sync_playwright() as p:
        launch_opts = {
            "headless": True,
            "args": [
                "--disable-blink-features=AutomationControlled",
            ],
        }
        # Route through the env-configured proxy, if any. With none set, launch
        # exactly as before (no proxy kwarg).
        proxy = proxy_from_env()
        if proxy:
            launch_opts["proxy"] = proxy

        browser = p.chromium.launch(**launch_opts)

        context_opts = {
            "user_agent": args.user_agent,
            "extra_http_headers": dict(DEFAULT_HEADERS),
            "viewport": {"width": args.width, "height": args.height or 1080},
        }
        if args.reduced_motion:
            context_opts["reduced_motion"] = "reduce"
        # --no-js disables the page's own scripts so a client-side SPA can't
        # rewrite the server-rendered HTML before we capture it. Markdown
        # extraction still works: its libraries are injected over the debugger's
        # evaluate channel (see below), which runs even with page JS disabled.
        if args.no_js:
            context_opts["java_script_enabled"] = False

        context = browser.new_context(**context_opts)
        page = context.new_page()

        # Navigate to the URL. A local file is served as the response to its own
        # file:// URL, or to --base-url if given, so the browser treats the page
        # as if it really came from there: relative URLs resolve against that
        # location, and it parses as HTML whatever the file's extension. times=1
        # covers only the document itself; everything the page then requests
        # loads as usual.
        target = args.url
        if os.path.isfile(args.url):
            with open(args.url, "rb") as handle:
                html = handle.read()
            content_type = html_content_type(html)
            page.route(
                "**/*",
                lambda route: route.fulfill(body=html, content_type=content_type),
                times=1,
            )
            target = args.base_url or Path(os.path.abspath(args.url)).as_uri()

        page.goto(target, wait_until="load")
        try:
            page.wait_for_load_state("networkidle", timeout=NETWORK_IDLE_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            pass  # the page never went quiet; capture what has loaded

        # JS-only mode: run script and print result
        if args.run_js:
            result = page.evaluate(args.run_js)
            if result is not None:
                print(result)
            browser.close()
            return

        # Markdown mode: extract the rendered page as Markdown and write it out.
        # Runs after the page has rendered (load, then the networkidle wait) so the
        # full-page fallback's getClientRects()/getComputedStyle checks see real
        # layout.
        if args.markdown:
            # Inject the libraries, the Markdown core, and websnap's wrapper over
            # the debugger's evaluate channel (indirect eval to define their
            # globals) rather than as <script> tags. This runs even when the
            # page's own JavaScript is disabled (--no-js) — add_script_tag
            # scripts would not — and is not subject to the page's CSP.
            # __websnapExtractMarkdown returns a Promise; page.evaluate awaits it.
            #
            # Wrap injection + extraction so a load-time fault (a broken script
            # leaving window.__websnapExtractMarkdown undefined) surfaces the
            # same clean "Markdown extraction failed" message as a runtime
            # failure, not a raw Playwright traceback.
            try:
                for script_path in MARKDOWN_SCRIPTS:
                    with open(script_path, "r", encoding="utf-8") as handle:
                        source = handle.read()
                    page.evaluate("(src) => { (0, eval)(src); }", source)
                result = page.evaluate("() => window.__websnapExtractMarkdown()")
            except Exception as error:  # surface a clean CLI error, not a traceback
                print("Markdown extraction failed: " + str(error), file=sys.stderr)
                browser.close()
                sys.exit(1)
            browser.close()

            if not result or not result.get("ok"):
                error = (result or {}).get("error", "unknown error")
                print("Markdown extraction failed: " + error, file=sys.stderr)
                sys.exit(1)

            markdown = result["markdown"]
            if args.output:
                with open(args.output, "w", encoding="utf-8") as handle:
                    handle.write(markdown)
                print(args.output)
            else:
                sys.stdout.write(markdown)
            return

        # Execute pre-screenshot JavaScript if provided
        if args.javascript:
            page.evaluate(args.javascript)

        # Take screenshot
        screenshot_opts = {}
        if args.output:
            screenshot_opts["path"] = args.output
        if args.full_page:
            screenshot_opts["full_page"] = True

        page.screenshot(**screenshot_opts)

        if args.output:
            print(args.output)

        browser.close()


if __name__ == "__main__":
    main()
