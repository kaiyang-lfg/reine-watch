"""
Reinefjorden Sjøhus watcher — 13 to 16 Feb 2027, 3 nights, 2 guests, any room, any price.
Runs on GitHub Actions every ~15 min. Pushes to your iPhone (ntfy) when the hotel's own
search starts returning rooms. It only alerts; you book yourself.
"""
import json
import os
import urllib.request
from datetime import date

from playwright.sync_api import sync_playwright

SEARCH_URL = ("https://booking.reinefjord.no/accommodation?channelid=&langid=2&roomconfig=a2"
              "&year=2027&month=2&day=13&staylength=3&nrnights=3")
LAST_DAY = date(2027, 2, 13)
TOPIC = os.environ.get("NTFY_TOPIC", "")
TEST_RUN = os.environ.get("TEST") == "1"
STATE_FILE = "state.json"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def push(title, body, priority="urgent"):
    print(f"PUSH [{priority}] {title} | {body}")
    if not TOPIC:
        print("No NTFY_TOPIC set, skipping push")
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{TOPIC}", data=body.encode("utf-8"),
        headers={"Title": title, "Priority": priority, "Click": SEARCH_URL, "Tags": "house"})
    urllib.request.urlopen(req, timeout=15)


def check_once(page):
    page.goto(SEARCH_URL, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(12000)  # the "no rooms" redirect happens a few seconds after load
    url, title = page.url, page.title()
    main = page.query_selector("main")
    text = main.inner_text() if main else ""
    print(f"url={url}\ntitle={title}")
    if "/no-availability/" in url or "no rooms available" in text.lower():
        return "none"
    if "/accommodation" in url and "choose room" in title.lower():
        return "available"
    return "unknown"


def check():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=UA, locale="en-GB")
        status = check_once(page)
        if status == "available":  # double-check before waking you up
            status = check_once(page)
        browser.close()
    return status


def main():
    if date.today() > LAST_DAY:
        print("Past the check-in date. Nothing to do.")
        return
    try:
        state = json.load(open(STATE_FILE))
    except Exception:
        state = {"status": "none", "fails": 0}

    try:
        status = check()
    except Exception as e:
        print(f"Check crashed: {e}")
        status = "unknown"
    print(f"STATUS: {status}")

    if TEST_RUN:
        push("Reine watcher is live", f"Test run OK. Current status: {status}.", priority="default")

    if status == "available":
        if state["status"] != "available":
            push("Reinefjorden: rooms open for 13-16 Feb!",
                 "Tap to open the booking page and grab it.")
        state["fails"] = 0
    elif status == "none":
        state["fails"] = 0
    else:
        state["fails"] = state.get("fails", 0) + 1
        if state["fails"] == 3:
            push("Reine watcher can't read the site",
                 "3 failed checks in a row. Check the GitHub Actions log.", priority="high")
        status = state["status"]  # keep last known status

    state["status"] = status
    json.dump(state, open(STATE_FILE, "w"))


if __name__ == "__main__":
    main()
