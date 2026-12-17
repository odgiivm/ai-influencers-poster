# AI influencers poster (cloud)

Posts one talking reel a day to each of @kai.plainmoney, @juno.greenflags and @wren.receipts from GitHub Actions, so the laptop can be off.

- `queue.json` - the reels waiting, per account, in order, with captions. Kai's `monday_only` reels (Dumb Money Monday) only go out on Mondays.
- `videos/` - the reel files.
- `posted_log.json` - what has been posted (the poster updates it itself).
- `log.txt` - run log. `last_run.txt` - time of the last run.

When it runs: every day at about 6:05 pm US Pacific time (9:05 pm Eastern; 10:05 the next morning in Ulaanbaatar), Kai -> Juno -> Wren, 4 minutes apart. GitHub often starts scheduled runs late, so the poster also checks every 2 hours: a posting day runs from 5 pm to 5 pm Pacific, and the first run in it posts (so a late run still posts, just later). Days are counted in Pacific time, so Kai's Monday reels go out on a US Monday (Tuesday morning in Ulaanbaatar). An account never posts twice in one Pacific day. In summer (US daylight time) everything is one hour later: 7:05 pm Pacific. Times in log.txt are Pacific. If a day is missed, that day is just skipped.

Tokens are the repository secrets `IG_TOKEN_KAI`, `IG_TOKEN_JUNO`, `IG_TOKEN_WREN` (Settings -> Secrets and variables -> Actions). They are never stored in the files. They expire around 22 Dec 2026: make new long-lived tokens and paste them into the same secrets before then.

Run by hand: Actions tab -> "AI influencers poster" -> Run workflow (normal / check / dry).

Adding reels: put the mp4 in `videos/` and add an item to that account's list in `queue.json`.

Video links (from 17 Dec 2026): Instagram fetches each reel straight from this public repo, with uguu.se / litterbox / catbox only as backup. If the repo is made private again, posting falls back to those hosts and uses up the limited private-repo minutes. After 2 failed tries in a posting day an account waits until the next day (`attempts.json`), and the run shows as failed.
