"""Measure the built directory in headless Chromium. See docs/vendors.md."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from threading import Thread

from playwright.sync_api import sync_playwright

DIST = Path(__file__).resolve().parents[1] / "site" / "dist"

# Install before the page module runs so automation latency doesn't enter timings.
OBSERVE = """
const observer = new MutationObserver(() => {
  if (!document.querySelector('#results tbody tr')) return;
  observer.disconnect();
  const inserted = performance.now();
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const frame = performance.now();
    const index = performance.getEntriesByType('resource')
      .find(entry => entry.name.endsWith('/data/vendors/index.json'));
    const mark = name => performance.getEntriesByName(name, "mark")[0].startTime;
    const parsed = mark("vendors-json-end");
    const grouped = mark("vendors-grouped");
    window.vendorTiming = [index.responseEnd, inserted - index.responseEnd, frame,
      parsed - mark("vendors-json-start"), grouped - parsed, inserted - grouped];
  }));
});
observer.observe(document, {childList: true, subtree: true});
"""


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def measure(browser, url, rate):
    samples = []
    for _ in range(5):
        page = browser.new_page(viewport={"width": 390, "height": 844})
        try:
            session = page.context.new_cdp_session(page)
            session.send("Emulation.setCPUThrottlingRate", {"rate": rate})
            page.add_init_script(OBSERVE)
            page.goto(url)
            page.wait_for_function("Boolean(window.vendorTiming)")
            samples.append(page.evaluate("window.vendorTiming"))
        finally:
            page.close()
    return [round(median(column)) for column in zip(*samples)]


def main():
    index = DIST / "data/vendors/index.json"
    print("Index bytes", index.stat().st_size)
    handler = partial(QuietHandler, directory=str(DIST))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch()
            print("Chromium", browser.version, "median ms: index end, DOM after index, total through frame,"
                  " response.json(), grouping, listing")
            url = f"http://127.0.0.1:{server.server_port}/vendors.html"
            for rate in (1, 4):
                for query in ("", "?q=Lower+Colorado"):
                    print(rate, query or "default", measure(browser, url + query, rate), flush=True)
            browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
