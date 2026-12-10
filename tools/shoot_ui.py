#!/usr/bin/env python3
"""Screenshot the PEX88 web page, with the text scrubbed for a public figure.

The page is opened in a real browser (Playwright, Edge channel by default), the
required dialog is opened, and every text node, input value and title attribute
is run through the replacement table before the shot is taken.  The same script
produced the figures in docs/assets/.

  python3 tools/shoot_ui.py --url http://127.0.0.1:8901 --token 1234 \\
      --action plan --job-id 20261210-073044-dff972 --out plan.png

  python3 tools/shoot_ui.py --action details --job-id <job> --scrub scrub.json \\
      --out details.png --height 1500

  python3 tools/shoot_ui.py --action home --out home.png

--action
  home     the whole page
  details  .modal-card of the job's View details
  plan     .red-dialog of the job's Generate schematic with RC

--scrub takes a JSON list of [from, to] pairs, applied longest-first.  Without
it the page is captured as-is (fine for internal use, not for publication).

Requirements: pip install playwright, and either `playwright install chromium`
or a system Edge/Chrome.  Windows: the browser must be able to reach the URL,
so forward the account's port over SSH first.
"""

import argparse
import json
import sys


def parse_args():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:8901")
    p.add_argument("--token", default="")
    p.add_argument("--action", choices=("home", "details", "plan"), default="home")
    p.add_argument("--job-id", help="job id for --action details/plan")
    p.add_argument("--out", required=True)
    p.add_argument("--scrub", help="JSON file: [[from, to], ...]")
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1400)
    p.add_argument("--scale", type=float, default=2.0, help="device scale factor")
    p.add_argument("--wait", type=float, default=2.5, help="seconds after load")
    p.add_argument("--channel", default="msedge", help="msedge, chrome, or empty")
    return p.parse_args()


def load_scrub(path):
    if not path:
        return []
    with open(path, encoding="utf-8") as fh:
        pairs = [tuple(pair) for pair in json.load(fh)]
    return sorted(pairs, key=lambda pair: -len(pair[0]))


JS_SCRUB = """(mm) => {
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while (n = w.nextNode()) {
    let t = n.nodeValue, o = t;
    for (const [a, b] of mm) t = t.split(a).join(b);
    if (t !== o) n.nodeValue = t;
  }
  document.querySelectorAll('input,textarea').forEach(el => {
    let v = el.value || '', o = v;
    for (const [a, b] of mm) v = v.split(a).join(b);
    if (v !== o) { el.value = v; el.setAttribute('value', v); }
  });
  document.querySelectorAll('[title]').forEach(el => {
    let a = el.getAttribute('title');
    if (!a) return;
    let s = a;
    for (const [f, t] of mm) s = s.split(f).join(t);
    if (s !== a) el.setAttribute('title', s);
  });
}"""


def main():
    args = parse_args()
    if args.action != "home" and not args.job_id:
        sys.exit("--job-id is required for --action %s" % args.action)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("playwright is not installed: pip install playwright")

    url = args.url.rstrip("/") + "/"
    if args.token:
        url += "?token=" + args.token
    scrub = load_scrub(args.scrub)

    kwargs = {"headless": True}
    if args.channel:
        kwargs["channel"] = args.channel
    with sync_playwright() as p:
        browser = p.chromium.launch(**kwargs)
        page = browser.new_page(
            viewport={"width": args.width, "height": args.height},
            device_scale_factor=args.scale)
        page.goto(url, wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(int(args.wait * 1000))

        if args.action == "home":
            page.screenshot(path=args.out)
        else:
            card = page.locator(".job").filter(has_text=args.job_id).first
            if card.count() == 0:
                page.get_by_role("button", name="Show all").first.click()
                page.wait_for_timeout(3000)
                card = page.locator(".job").filter(has_text=args.job_id).first
            if args.action == "details":
                card.get_by_role("button", name="View details").click()
                target = page.locator(".modal-card").filter(has_text="Job details").first
            else:
                card.get_by_role("button",
                                 name="Generate schematic with RC").click()
                target = page.locator(".red-dialog").first
            target.wait_for(state="visible", timeout=60000)
            page.wait_for_timeout(2500)
            if scrub:
                page.evaluate(JS_SCRUB, scrub)
            target.screenshot(path=args.out)
        browser.close()
    print("wrote %s" % args.out)


if __name__ == "__main__":
    main()
