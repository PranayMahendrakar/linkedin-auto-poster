# LinkedIn Auto-Poster

Automated LinkedIn posting powered by GitHub Actions. Posts twice daily at **9 AM** and **6 PM IST**, with manual trigger support. New posts, each with its own thumbnail, are written by Claude three times a day so the queue keeps growing.

## How It Works

1. Posts wait in `linkedin_posts.csv`; `post_progress.json` tracks which one is next
2. **Writers** add posts to the queue:
   - **LinkedIn Writer** (`writer.yml`, this repo) runs Claude Code three times a day. Each run researches current AI news for its slot (models and research, the market and industry, policy and practice), writes one post in Pranay's voice, and designs a thumbnail SVG for it
   - **Daily writer** (in the `pranay-mahendrakar.com` repo) adds one more post a day, alongside the blog post it publishes
3. The **poster** (`post.yml`) publishes the next post at 9 AM and 6 PM IST (see [Schedule](#schedule-ist)). If `images/<post_number>.svg` exists, it is converted to PNG and attached
4. Writing pauses while 30 posts are waiting (`MAX_BUFFER` in `writer.yml`), so news posts never sit for weeks. If the queue ever runs dry, the poster skips the run instead of re-posting old posts

## Project Structure

```
linkedin-auto-poster/
├── .github/workflows/
│   ├── post.yml                 # Poster: checks every 20 min, posts 9 AM + 6 PM IST, or manual
│   └── writer.yml               # Writer: 3 runs a day, or manual (with dry run)
├── writer/
│   ├── LINKEDIN_RUN.md          # Brief Claude follows: voice, rules, thumbnail spec
│   └── post_queue.py            # Builds Claude's context, checks its output, appends + pushes
├── images/                      # Thumbnails, one SVG per post number
├── post_schedule.py             # Says whether a 9 AM / 6 PM IST post is due
├── post_next.py                 # Posts the next item & exits
├── renew_linkedin_token.py      # Gets a new LinkedIn token and saves it to GitHub
├── linkedin_posts.csv           # The queue
├── post_progress.json           # Current position (auto-updated)
└── requirements.txt
```

## Setup

### Secrets (Settings → Secrets and variables → Actions)

| Secret | Used by | How to get it |
|--------|---------|---------------|
| `LINKEDIN_ACCESS_TOKEN` | poster | `python renew_linkedin_token.py` (below) |
| `CLAUDE_CODE_OAUTH_TOKEN` | writer | run `claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN -R PranayMahendrakar/linkedin-auto-poster` and paste it |

### LinkedIn token (renew every 60 days)

LinkedIn access tokens expire after 60 days. When one does, the poster fails with
"LinkedIn rejected LINKEDIN_ACCESS_TOKEN (401 Unauthorized)". To renew, run this on your PC:

```bash
python renew_linkedin_token.py
```

The first time, it asks for your LinkedIn app's client secret. It then opens the LinkedIn sign-in in your browser and saves the new token to the GitHub secret. After that first run the client secret is kept in Windows Credential Manager, so later renewals only need a click on LinkedIn (`--new-secret` asks for it again). It needs Python 3.8+, the GitHub CLI signed in (`gh auth login`), and `http://localhost:8080/callback` listed under the LinkedIn app's **Auth → Authorized redirect URLs**. Add `--no-save` to get and test a token without updating GitHub.

**Automatic reminder (Windows):** `python renew_linkedin_token.py --install` adds a Scheduled Task, "LinkedIn token renewal". It checks the token's age every day at 10:00, or when the PC is next on. From 7 days before expiry it shows a popup: **Yes** opens LinkedIn and saves the new token, **No** asks again the next day. Run `--install` again if you move this folder.

## Manual Runs

**Post now:** Actions → **LinkedIn Auto-Poster** → Run workflow (set how many posts).

**Write a post now:** Actions → **LinkedIn Writer** → Run workflow. Tick **dry run** to see what it would write (the post, thumbnail and Claude's transcript are in the run's artifact) without adding it to the queue.

## Thumbnails

Claude designs each thumbnail as a 1080×1080 SVG following the spec in `writer/LINKEDIN_RUN.md`: navy background, one accent colour, a short bold headline, a simple graphic, and the name in the footer. It renders each one and checks it before saving. `post_queue.py` then rejects anything unsafe or broken (scripts, external links, files over 30 KB, files that don't render). Thumbnails are stored as SVG to keep the repo small and converted to PNG with `rsvg-convert` at posting time, since LinkedIn doesn't accept SVG.

To change the look, edit the **Thumbnail spec** section of `writer/LINKEDIN_RUN.md`. To replace a thumbnail by hand, overwrite `images/<post_number>.svg`.

## Schedule (IST)

GitHub starts scheduled runs late, often by hours, and sometimes skips them. So the poster doesn't rely on exact cron times: it wakes up every 20 minutes, and `post_schedule.py` checks the clock in India.

| Slot | Posts any time from | until |
|------|---------------------|-------|
| Morning | 9:00 AM IST | 6:00 PM IST |
| Evening | 6:00 PM IST | midnight IST |

A slot is posted once, on the first wake-up after it opens, so a slow or skipped run is caught up by the next one. Nothing is posted between midnight and 9 AM: a missed evening post waits for the morning instead of going out at 1 AM. `post_progress.json` records each post's time in IST.

To change the times, edit `SLOTS` in `post_schedule.py`. The writer's cron lines in `writer.yml` are in UTC (IST − 5:30); its timing matters less because posts wait in the queue.

## CSV Format

| Column | Required | Description |
|--------|----------|-------------|
| post_number | Yes | Post number (1, 2, 3...); also names the thumbnail file |
| category | Yes | Topic label |
| post_text | Yes | The post content |
| hashtags | No | Hashtags (appended to post) |

## Research Papers (7 AM IST)

A separate module in `research/` posts Pranay's own research papers, one **every morning at 7:00 IST**, oldest first. Each post is a written hook and summary with **the paper's PDF attached** as a LinkedIn document, plus its Life of Research link, DOI and hashtags: up to 4 for the paper's topic, then the same research tags on every post, `#Research #ResearchPaper #OpenScience #LifeOfResearch` (`FIXED_HASHTAGS` in `research/config.py`). On **Sundays from 4 PM IST** a text roundup lists every paper published that week, with links. The news posting above is unchanged.

**Which papers:** every Zenodo record under ORCID `0009-0003-7224-029X` (never a name search, which also finds other people), minus records titled "DUPLICATE". Each is matched to its Life of Research page by DOI; a paper Life of Research doesn't have yet links to its DOI instead. `research/catalog.json` is the queue, refreshed on every run.

**Who writes the text:** the **Research Writer** workflow (`research_writer.yml`, about 05:00 IST) runs Claude on `research/RESEARCH_RUN.md`, keeping about a week of posts written ahead in `research/drafts/<concept_id>.json`. Every draft is checked before it is saved and again before it is posted: every number must appear in the paper, review papers can't be described as the author's own experiments, and there are no engagement-bait phrases, links or emoji in the body. If a draft is missing or fails, a plain template post built from the title and abstract goes out instead, so a day is never missed.

| File | What it is |
|------|------------|
| `research/catalog.json` | The queue: papers in posting order (auto-updated) |
| `research/posted.json` | What has been posted, keyed by Zenodo concept id (auto-updated) |
| `research/drafts/` | Upcoming posts. Edit one on GitHub to change it before it goes out |
| `research/overrides.json` | `start_from`: post only papers published on or after this date (currently 2026-09-29). `skip`: papers never to post. `priority`: papers to post next, in order |
| `research/RESEARCH_RUN.md` | The writing brief: voice, hook styles, rules |

**Secrets:** none new. It uses the same `LINKEDIN_ACCESS_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN`.

**Manual runs:** Actions → **Research Paper Poster** → Run workflow. **Dry run** is ticked by default: it builds the post and fetches the PDF without posting, and the run's artifact holds `preview.md` and the PDF. Untick it to post now. Pick `auto` to follow the schedule instead (it waits for 7:00 and the one-hour gap, then posts), `digest` for the weekly roundup, or give a concept id, record id or DOI to post a specific paper.

**Schedule:** GitHub runs only 3-5 of a workflow's scheduled wake-ups a day, often hours late, so the research poster wakes every 20 minutes all day *and* each time the news poster, the LinkedIn writer or the research writer finishes; `research/schedule.py` decides. The daily paper goes out at 7:00 IST, or on the first wake-up after it (any time until midnight), the roundup on the first after 16:00 on Sundays (until midnight), and neither goes out within an hour of another post, so they don't compete with the news posts. Nothing posts between midnight and 7:00. A wake-up that comes early (from 2:00) or inside that hour doesn't give up: it waits inside the run, up to 5 hours, and posts as soon as the slot opens. Times live in `research/config.py`, along with `SCHEDULE_START`, the first day automatic posts go out (manual runs ignore it).

**Tests:** `python -m unittest discover -s research/tests -t .`
