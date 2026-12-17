"""
Juno / Wren / Kai - automatic Instagram reel poster (GitHub Actions).

Each run, every account that has not posted yet in the current posting day (5 pm to 5 pm US Pacific) posts the
next reel in its queue (queue.json), Kai -> Juno -> Wren, 4 minutes apart.
Kai's "monday_only" reels (Dumb Money Monday) only go out on Mondays; on other
days Kai posts his next regular reel. A missed day is simply skipped - nothing
has to be rescheduled.

Tokens come from repository secrets IG_TOKEN_KAI / IG_TOKEN_JUNO / IG_TOKEN_WREN.
They are never printed or written to any file.

  python post.py            post what is due today
  python post.py --check    test the three tokens
  python post.py --dry-run  show what would be posted today, post nothing
  python post.py --only kai  post for one account only (ignores the daily try limit)
"""
import datetime as dt
import json
import os
import sys
import time
import traceback

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUE = os.path.join(HERE, "queue.json")
POSTED = os.path.join(HERE, "posted_log.json")
LOG_TXT = os.path.join(HERE, "log.txt")
ATTEMPTS = os.path.join(HERE, "attempts.json")
MAX_TRIES = 2              # failed tries per account per posting day, so a fault cannot burn run after run
REPO = os.environ.get("GITHUB_REPOSITORY", "odgiivm/ai-influencers-poster")
API = "https://graph.instagram.com/v23.0"
DAY_START_HOUR = 17       # a "posting day" runs from 5 pm Pacific to 5 pm the next day
# GitHub often starts scheduled runs hours late, so any run inside the posting day still posts.
GAP_MINUTES = 4
TOKENS = []                # filled in at start so scrub() can hide them


def scrub(text):
    for t in TOKENS:
        if t:
            text = text.replace(t, "***")
    return text


def log(msg):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {scrub(str(msg))}"
    print(line, flush=True)
    with open(LOG_TXT, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def api(method, path, token, **params):
    params["access_token"] = token
    r = requests.request(method, f"{API}/{path}", params=params if method == "GET" else None,
                         data=params if method != "GET" else None, timeout=60)
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code >= 400 or "error" in body:
        raise RuntimeError(f"Instagram API error on {path.split('?')[0]}: {json.dumps(body.get('error', body))[:400]}")
    return body


def github_url(item):
    """The repo is public, so Instagram can fetch the video straight from it."""
    url = f"https://raw.githubusercontent.com/{REPO}/main/{item['file']}"
    h = requests.head(url, timeout=60)
    if not h.ok:
        raise RuntimeError(f"GitHub link not reachable (HTTP {h.status_code})")
    log("  video link: GitHub")
    return url


def upload_public(path):
    """Backup only: put the video on a free temporary host."""
    name = os.path.basename(path)

    def uguu(f):
        r = requests.post("https://uguu.se/upload", files={"files[]": (name, f)}, timeout=300)
        return r.json()["files"][0]["url"]

    def litterbox(f):
        r = requests.post("https://litterbox.catbox.moe/resources/internals/api.php",
                          data={"reqtype": "fileupload", "time": "72h"}, files={"fileToUpload": (name, f)}, timeout=300)
        return r.text.strip()

    def catbox(f):
        r = requests.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"},
                          files={"fileToUpload": (name, f)}, timeout=300)
        return r.text.strip()

    errors = []
    for label, fn in (("uguu.se", uguu), ("litterbox", litterbox), ("catbox", catbox)):
        for _ in range(2):
            try:
                with open(path, "rb") as f:
                    url = fn(f)
                if url.startswith("https://"):
                    h = requests.get(url, stream=True, timeout=60)
                    ok = h.ok and "text/html" not in h.headers.get("content-type", "")
                    h.close()
                    if ok:
                        log(f"  video hosted via {label}")
                        return url
                    url = "link not reachable"
                errors.append(f"{label}: {url[:100]}")
            except Exception as e:
                errors.append(f"{label}: {e}")
            time.sleep(3)
    raise RuntimeError("Could not host the video (" + " | ".join(errors[-4:]) + ")")


class Uncertain(RuntimeError):
    pass


class Rejected(RuntimeError):
    pass


def make_container(token, ig_id, item, url):
    c = api("POST", f"{ig_id}/media", token, media_type="REELS", video_url=url, caption=item["caption"],
            share_to_feed="true", is_ai_generated="true")["id"]
    end = time.time() + 600
    while True:
        info = api("GET", c, token, fields="status_code,status")
        st = info.get("status_code")
        if st == "FINISHED":
            return c
        if st in ("ERROR", "EXPIRED") or time.time() > end:
            raise Rejected(f"Instagram could not process the video (status {st}: {info.get('status', '')}).")
        time.sleep(10)


def post_reel(token, ig_id, item):
    try:
        c = make_container(token, ig_id, item, github_url(item))
    except Exception as e:   # nothing is published yet, so a second source is safe
        log(f"  GitHub link failed: {e} Trying a temporary host.")
        c = make_container(token, ig_id, item, upload_public(os.path.join(HERE, item["file"])))
    try:
        mid = api("POST", f"{ig_id}/media_publish", token, creation_id=c)["id"]
    except Exception as first:
        # Instagram sometimes errors even though the post went live: check before giving up
        for _ in range(4):
            time.sleep(15)
            try:
                if api("GET", c, token, fields="status_code").get("status_code") == "PUBLISHED":
                    for m in api("GET", f"{ig_id}/media", token, fields="id,caption", limit=5).get("data", []):
                        if (m.get("caption") or "")[:60] == item["caption"][:60]:
                            mid = m["id"]
                            break
                    else:
                        mid = "published-" + c
                    break
            except Exception:
                pass
        else:
            raise Uncertain(str(first))
    link = api("GET", mid, token, fields="permalink").get("permalink", "") if not str(mid).startswith("published-") else ""
    return mid, link


def next_item(acct, posted, today):
    left = [i for i in acct["items"] if i["key"] not in posted]
    if today.weekday() == 0:
        mon = [i for i in left if i.get("monday_only")]
        if mon:
            return mon[0], len(left)
    reg = [i for i in left if not i.get("monday_only")]
    return (reg[0] if reg else None), len(left)


def main(args):
    queue = load(QUEUE, {"accounts": []})
    posted = load(POSTED, {})
    now = dt.datetime.now()
    today = (now - dt.timedelta(hours=DAY_START_HOUR)).date()   # the posting day this run belongs to
    for a in queue["accounts"]:
        TOKENS.append(os.environ.get(a["secret"], "").strip())

    if "--check" in args:
        for a, tok in zip(queue["accounts"], TOKENS):
            if not tok:
                log(f"@{a['username']}: secret {a['secret']} is MISSING")
                continue
            try:
                me = api("GET", "me", tok, fields="user_id,username")
                log(f"@{a['username']}: token works (account @{me.get('username')})")
            except Exception as e:
                log(f"@{a['username']}: token FAILED - {e}")
        return

    dry = "--dry-run" in args
    only = args[args.index("--only") + 1] if "--only" in args else None
    day = today.isoformat()
    tries = load(ATTEMPTS, {}).get(day, {})   # older days are dropped

    did_post = failed = False
    for a, tok in zip(queue["accounts"], TOKENS):
        name = a["name"]
        if only and name != only:
            continue
        if any(v.get("account") == name and v.get("date") == today.isoformat() for v in posted.values()):
            continue  # already posted today
        item, left = next_item(a, posted, today)
        if not item:
            log(f"@{a['username']}: nothing left in the queue for today" +
                (" (only Monday reels left)" if left else " - QUEUE EMPTY, add new reels"))
            continue
        if dry:
            print(f"Would post @{a['username']}: {item['key']} ({left} left)\n{item['caption']}\n")
            continue
        if not tok:
            log(f"@{a['username']}: secret {a['secret']} is missing, skipped")
            continue
        if not only and tries.get(name, 0) >= MAX_TRIES:
            log(f"@{a['username']}: already failed {MAX_TRIES} times today, waiting until tomorrow")
            failed = True
            continue
        if did_post:
            time.sleep(GAP_MINUTES * 60)
        log(f"Posting {item['key']} to @{a['username']}...")
        try:
            ig_id = api("GET", "me", tok, fields="user_id")["user_id"]
            mid, link = post_reel(tok, ig_id, item)
            posted[item["key"]] = {"account": name, "media_id": mid, "date": today.isoformat(),
                                   "posted_at": dt.datetime.now().isoformat(timespec="seconds"), "link": link}
            save(POSTED, posted)
            log(f"POSTED {item['key']} to @{a['username']} {link}")
            if left - 1 <= 3:
                log(f"@{a['username']}: only {left - 1} reels left in the queue")
        except Uncertain as e:
            posted[item["key"]] = {"account": name, "date": today.isoformat(), "status": "UNCERTAIN - check Instagram"}
            save(POSTED, posted)
            log(f"UNCERTAIN {item['key']}: {e}. Not retried, to avoid a duplicate. Check the profile; "
                "to retry, remove it from posted_log.json.")
        except Exception as e:
            log(f"FAILED {item['key']} for @{a['username']}: {e} (try {tries.get(name, 0) + 1} of {MAX_TRIES} today)")
            failed = True
            tries[name] = tries.get(name, 0) + 1
            save(ATTEMPTS, {day: tries})
            with open(LOG_TXT, "a", encoding="utf-8") as f:
                f.write(scrub(traceback.format_exc()) + "\n")
        did_post = True

    with open(os.path.join(HERE, "last_run.txt"), "w") as f:
        f.write(f"{now:%Y-%m-%d %H:%M} Pacific\n")
    if failed:
        sys.exit(1)   # show the run as failed, so GitHub can email the owner


if __name__ == "__main__":
    main(sys.argv[1:])
