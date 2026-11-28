#!/usr/bin/env python3
"""Live checks that websnap can still fetch real sites.

Anything that changes how websnap looks to a server (the user-agent, the HTTP
headers, the browser launch flags) can get it blocked by a site that used to
work. Run this after such a change:

    python3 tests/test_fetch.py

Each case loads a URL with `websnap -r` and checks the HTTP status of the
document and a piece of text the real page contains, since a block page can
also come back as 200. These hit the network, so a failure can also mean the
site is down or has changed: check the URL in a browser before blaming websnap.
"""

import json
import os
import subprocess
import unittest

WEBSNAP = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "websnap"
)

# Evaluated in the loaded page: the document's HTTP status, its text, and
# enough of it to tell a block page apart in a failure message.
PROBE_JS = (
    "JSON.stringify({"
    "status: performance.getEntriesByType('navigation')[0].responseStatus, "
    "title: document.title, "
    "text: document.documentElement.textContent, "
    "excerpt: document.body ? document.body.innerText.slice(0, 300) : ''"
    "})"
)

# (url, text the real page contains, why the site is in the list)
#
# The expected text comes from the page body, never just the site's name: a
# block or challenge page usually shows the name too ("Performance & security
# by Cloudflare"), so the name can't tell the real page from a block page.
CASES = [
    ("https://example.com/", "Example Domain",
     "control: no bot protection"),
    ("https://en.wikipedia.org/wiki/Web_scraping", "web harvesting",
     "large site behind its own CDN"),
    ("https://github.com/git/git", "Git Source Code Mirror",
     "large site behind its own CDN"),
    ("https://medium.com/", "A place to read, write, and deepen your understanding",
     "Cloudflare"),
    ("https://www.cloudflare.com/learning/ddos/what-is-a-ddos-attack/",
     "distributed denial-of-service",
     "Cloudflare"),
    # CarMax pages keep making background requests and often never go quiet,
    # so this case usually also covers websnap capturing a page once its
    # networkidle wait runs out (NETWORK_IDLE_TIMEOUT_MS), rather than
    # failing. Not always: on some runs this page does go idle in time.
    ("https://www.carmax.com/about-carmax", "largest retailer of used cars",
     "Akamai bot detection: needs the browser-like HTTP headers"),
    ("https://swicorps.org/", "Gather insight on invention and innovation",
     "nginx returns 403 to user-agents older than Chrome 140"),
    ("https://swicorps.org/news/", "Older posts",
     "same site: a listing page"),
    ("https://swicorps.org/feed/", "<rss version=",
     "same site: the RSS feed, served as application/rss+xml, which "
     "Chromium shows as a plain-text page of the raw XML"),
]


class FetchTest(unittest.TestCase):
    def test_sites_load(self):
        for url, expected_text, reason in CASES:
            with self.subTest(url=url, reason=reason):
                result = subprocess.run(
                    [WEBSNAP, url, "-r", PROBE_JS],
                    capture_output=True, text=True, timeout=120,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                page = json.loads(result.stdout)
                # Not assertIn: its message would print the whole page text,
                # which runs to hundreds of KB on these sites.
                seen = f"title {page['title']!r}, text starts {page['excerpt']!r}"
                self.assertEqual(page["status"], 200, seen)
                if expected_text not in page["text"]:
                    self.fail(f"{expected_text!r} not found; {seen}")


if __name__ == "__main__":
    unittest.main()
