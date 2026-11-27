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

# Evaluated in the loaded page: the document's HTTP status and its text.
PROBE_JS = (
    "JSON.stringify({"
    "status: performance.getEntriesByType('navigation')[0].responseStatus, "
    "text: document.documentElement.textContent"
    "})"
)

# (url, text the real page contains, why the site is in the list)
CASES = [
    ("https://example.com/", "Example Domain",
     "control: no bot protection"),
    ("https://en.wikipedia.org/wiki/Web_scraping", "Web scraping",
     "large site behind its own CDN"),
    ("https://github.com/", "GitHub",
     "large site behind its own CDN"),
    ("https://medium.com/", "Medium",
     "Cloudflare"),
    ("https://www.cloudflare.com/", "Cloudflare",
     "Cloudflare"),
    # Not /cars or the homepage: they often never reach networkidle, so
    # websnap times out on them whatever the user-agent.
    ("https://www.carmax.com/about-carmax", "CarMax",
     "Akamai bot detection: needs the browser-like HTTP headers"),
    ("https://swicorps.org/", "Southwest I-Corps",
     "nginx returns 403 to user-agents older than Chrome 140"),
    ("https://swicorps.org/news/", "Southwest I-Corps",
     "same site: a listing page"),
    ("https://swicorps.org/feed/", "Southwest I-Corps",
     "same site: the RSS feed, an XML document rather than HTML"),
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
                self.assertEqual(page["status"], 200)
                self.assertIn(expected_text, page["text"])


if __name__ == "__main__":
    unittest.main()
