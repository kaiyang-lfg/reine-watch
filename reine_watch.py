"""
Reinefjorden Sjøhus watcher — 13 to 16 Feb 2027, 2 guests, any room, any price.
Runs on GitHub Actions every ~15 min. Checks the full 3-night stay plus every
shorter stay inside it (2 nights, 1 night) using the hotel's own search.
Pushes to your iPhone (ntfy). It only alerts; you book yourself.
"""
import json
import os
import urllib.request
from datetime import date, timedelta

from playwright.sync_api import sync_playwright

CHECK_IN = date(2027, 2, 13)
NIGHTS = 3
LAST_DAY = date(2027, 2, 15)          # stop once the last possible night has started
TOPIC = os.environ.get("NTFY_TOPIC", "")
TEST_RUN = os.environ.get("TEST") == "1"
STATE_FILE = "state.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def search_url(start, n):
    return ("https://booking.reinefjord.no/accommodation?channelid=&langid=2&roomconfig=a2"
            f"&year={start.year}&month={start.month}&day={start.day}&staylength={n}&nrnights={n}")


def windows():
    """Full stay first, then every shorter stay inside it."""
    out = []
    for n in range(NIGHTS, 0, -1):
        for offset in range(NIGHTS - n + 1):
            start = CHECK_IN + timedelta(days=offset)
            out.append((start, n))
    return out


def label(start, n):
    end = start + timedelta(days=n)
    return f"{start:%-d %b} - {end:%-d %b} ({n} night{'s' if n > 1 else ''})"


def push(title, body, priority="urgent", click=None):
    print(f"PUSH [{priority}] {title} | {body}")
    if not TOPIC:
        print("No NTFY_TOPIC set, skipping push")
        return
    headers = {"Title": title, "Priority": priority, "Tags": "house"}
    if click:
        headers["Click"] = click
    req = urllib.request.Request(f"https://ntfy.sh/{TOPIC}",
                                 data=body.encode("utf-8"), headers=headers)
    urllib.request.urlopen(req, timeout=15)


def check_once(page, url):
    page.goto(url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(12000)  # the "no rooms" redirect happens a few seconds after load
    final, title = page.url, page.title()
    main = page.query_selector("main")
    text = main.inner_text() if main else ""
    if "/no-availability/" in final or "no rooms available" in text.lower():
        return "none"
    if "/accommodation" in final and "choose room" in title.lower():
        return "available"
    return "unknown"


def main():
    if date.today() > LAST_DAY:
        print("Past the stay dates. Nothing to do.")
        return
    try:
        state = json.load(open(STATE_FILE))
        if "windows" not in state:
            state = {"windows": {}, "fails": 0}
    except Exception:
        state = {"windows": {}, "fails": 0}

    results, any_unknown = {}, False
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=UA, locale="en-GB")
        for start, n in windows():
            if start < date.today():
                continue
            key, url = f"{start}_{n}", search_url(start, n)
            try:
                status = check_once(page, url)
                if status == "available":          # double-check before waking you up
                    status = check_once(page, url)
            except Exception as e:
                print(f"{key} crashed: {e}")
                status = "unknown"
            print(f"{label(start, n)}: {status}")
            results[key] = (start, n, url, status)
        browser.close()

    newly_open = []
    for key, (start, n, url, status) in results.items():
        prev = state["windows"].get(key, "none")
        if status == "unknown":
            any_unknown = True
            continue
        if status == "available" and prev != "available":
            newly_open.append((start, n, url))
        state["windows"][key] = status

    for start, n, url in newly_open:
        if n == NIGHTS:
            push("Reinefjorden: FULL stay open (13-16 Feb)!",
                 "All 3 nights available. Tap to book now.", "urgent", url)
        else:
            push(f"Reinefjorden: {label(start, n)} open",
                 "Partial stay available. Tap to see which room.", "high", url)

    if TEST_RUN:
        summary = ", ".join(f"{label(s, n)}: {st}" for s, n, _, st in results.values())
        push("Reine watcher is live (v2)", summary, "default")

    if any_unknown:
        state["fails"] = state.get("fails", 0) + 1
        if state["fails"] == 3:
            push("Reine watcher can't read the site",
                 "3 runs in a row had failed checks. Look at the GitHub Actions log.", "high")
    else:
        state["fails"] = 0

    json.dump(state, open(STATE_FILE, "w"), indent=1)


if __name__ == "__main__":
    main()
