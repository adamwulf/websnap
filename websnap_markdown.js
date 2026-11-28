// websnap_markdown.js — websnap's wrapper around freezedry-webpage's Markdown
// core. Runs in the rendered page context.
//
// websnap_capture.py injects, in order, freezedry-webpage's vendored
// readability.js, turndown.js, and turndown-plugin-gfm.js, then its
// extension/src/lib/markdown-core.js (all unmodified, from the git submodule at
// vendor/freezedry-webpage), then this file. The core does all of the
// extraction and conversion: the article-or-full-page choice, Readability, the
// visible-page cleanup, and Turndown. It returns the Markdown body with no
// header. This file adds only what websnap does differently from the
// extension: a title fallback for a page with no title, and YAML frontmatter.
// websnap passes no prepareContainer hook, so images are not inlined and keep
// the absolute URLs the core leaves them with.
//
// It defines ONE global, window.__websnapExtractMarkdown(), which
// websnap_capture.py calls with page.evaluate. It returns a Promise of
// { ok: true, markdown, title, mode, chars } or { ok: false, error }.

(function () {
  "use strict";

  window.__websnapExtractMarkdown = async function () {
    const capturedAt = new Date();

    try {
      if (
        typeof FDMarkdown !== "object" ||
        typeof FDMarkdown.pageToMarkdown !== "function"
      ) {
        throw new Error("freezedry-webpage's Markdown core could not be loaded.");
      }

      const result = await FDMarkdown.pageToMarkdown(document);
      const title = result.title || location.hostname || localFileName();

      return {
        ok: true,
        markdown: composeDocument(result.body, title, result.byline, capturedAt),
        title: title,
        mode: result.mode,
        chars: result.articleTextLength
      };
    } catch (error) {
      return {
        ok: false,
        error: error instanceof Error ? error.message : String(error)
      };
    }
  };

  // The title of last resort for a file:// page, which has no hostname. Other
  // hostless pages, such as data: URLs, have no filename to use.
  function localFileName() {
    return location.protocol === "file:"
      ? decodeURIComponent(location.pathname.split("/").pop())
      : "";
  }

  // YAML frontmatter (title, source url, fetch timestamp, and author when
  // Readability found a byline), then the converted body.
  function composeDocument(body, title, byline, capturedAt) {
    const front = ["---"];
    front.push("title: " + yamlString(title));
    front.push("url: " + yamlString(document.URL));
    front.push("date: " + capturedAt.toISOString());
    if (byline) {
      front.push("author: " + yamlString(byline));
    }
    front.push("---");
    return front.join("\n") + "\n\n" + body.trim() + "\n";
  }

  // Encode a value as a double-quoted YAML scalar: escape backslashes and double
  // quotes and flatten newlines, so a title or URL that contains ':', '"', '#',
  // or a line break can't break the frontmatter block.
  function yamlString(value) {
    const s = String(value == null ? "" : value);
    return (
      '"' +
      s.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/[\r\n]+/g, " ") +
      '"'
    );
  }
})();
