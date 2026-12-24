# LinkedIn Auto-Poster

Automated LinkedIn posting powered by GitHub Actions. Posts twice daily at **9 AM** and **6 PM IST**, with manual trigger support. Claude finds what is trending, writes the post, and Z-Image (running on Pranay's own server) makes its picture.

## How It Works

1. The **LinkedIn Writer** (`writer.yml`) wakes three times a day. If fewer than two fresh posts are waiting (`FRESH_TARGET`), it makes one:
   1. Claude looks for what is trending in AI right now, picks the hottest story Pranay has standing on, and writes the post and a picture prompt (`writer/LINKEDIN_RUN.md`)
   2. Z-Image on `api.sonytech.si` makes three versions of the picture (`writer/zimage.py`)
   3. Claude looks at them, picks the best one, or rewrites the prompt for one more round (`writer/IMAGE_REVIEW.md`)
   4. The post goes to the front of the queue (`fresh.json`), so it is published within a day
2. The **poster** (`post.yml`) publishes one post at 9 AM and one at 6 PM IST (see [Schedule](#schedule-ist)). Fresh posts go first
3. Older posts in `linkedin_posts.csv`, including the one a day the `pranay-mahendrakar.com` repo adds, are the **backup**: they are only used when no fresh post is ready, newest with an image first
4. `post_progress.json` records what has been published. Nothing is posted twice, and if everything runs out the poster skips the run

## Project Structure

```
linkedin-auto-poster/
├── .github/workflows/
│   ├── post.yml                 # Poster: checks every 20 min, posts 9 AM + 6 PM IST, or manual
│   └── writer.yml               # Writer: 3 runs a day, or manual (with dry run)
├── writer/
│   ├── LINKEDIN_RUN.md          # Brief Claude follows: trends, voice, rules, picture styles
│   ├── IMAGE_REVIEW.md          # How Claude picks the best picture
│   ├── zimage.py                # Makes the pictures with Z-Image
│   └── post_queue.py            # Builds Claude's context, checks its output, appends + pushes
├── images/                      # <post number>.jpg from Z-Image, .svg backup thumbnail
├── post_schedule.py             # Says whether a 9 AM / 6 PM IST post is due
├── post_next.py                 # Posts the next item & exits
├── renew_linkedin_token.py      # Gets a new LinkedIn token and saves it to GitHub
├── linkedin_posts.csv           # All posts
├── fresh.json                   # Posts on current news, published first (auto-updated)
├── post_progress.json           # What has been published (auto-updated)
└── requirements.txt
```

## Setup

### Secrets (Settings → Secrets and variables → Actions)

| Secret | Used by | How to get it |
|--------|---------|---------------|
| `LINKEDIN_ACCESS_TOKEN` | poster | `python renew_linkedin_token.py` (below) |
| `CLAUDE_CODE_OAUTH_TOKEN` | writer | run `claude setup-token`, then `gh secret set CLAUDE_CODE_OAUTH_TOKEN -R PranayMahendrakar/linkedin-auto-poster` and paste it |
| `ZIMAGE_API_KEY` | writer | create a key for `z-image-turbo` in the API gateway's admin panel, then `gh secret set ZIMAGE_API_KEY -R PranayMahendrakar/linkedin-auto-poster` and paste it |

### LinkedIn token (renew every 60 days)

LinkedIn access tokens expire after 60 days. When one does, the poster fails with
"LinkedIn rejected LINKEDIN_ACCESS_TOKEN (401 Unauthorized)". To renew, run this on your PC:

```bash
python renew_linkedin_token.py
```

The first time, it asks for your LinkedIn app's client secret. It then opens a LinkedIn sign-in window (tick **Keep me logged in**) and saves the new token to the GitHub secret. After that first run the client secret is kept in Windows Credential Manager (`--new-secret` asks for it again), and the sign-in stays in a browser profile used only for this, `~/.linkedin-auto-poster/browser`. It needs Python 3.8+, the GitHub CLI signed in (`gh auth login`), and `http://localhost:8080/callback` listed under the LinkedIn app's **Auth → Authorized redirect URLs**. Add `--no-save` to get and test a token without updating GitHub.

**Automatic renewal (Windows):** `python renew_linkedin_token.py --install` adds a Scheduled Task, "LinkedIn token renewal". It checks the token's age every day at 10:00, or when the PC is next on. From 7 days before expiry it renews by itself, out of sight, with nothing to click. Only if that fails, usually because LinkedIn signed that profile out, does it show a popup: **Yes** opens the sign-in, **No** tries again the next day. Run `--install` again if you move this folder. LinkedIn offers renewal without any browser (refresh tokens) only to approved marketing partners.

## Manual Runs

**Post now:** Actions → **LinkedIn Auto-Poster** → Run workflow (set how many posts).

**Write a post now:** Actions → **LinkedIn Writer** → Run workflow. Tick **dry run** to see what it would write (the post, pictures and Claude's transcript are in the run's artifact) without adding it to the queue.

## Pictures

Claude writes the picture prompt from the post, following "The picture" in `writer/LINKEDIN_RUN.md`: one visual joke or contradiction, a type that suits LinkedIn (surreal photo, contradicting object, words in the real world, whiteboard, split, two versions), at most six large words, 4:5 portrait. The prompt goes to Z-Image as it is. Claude then checks the results for misspelled words, wrong facts and broken anatomy before one is used.

The server is a PC. If it is busy or off, the writer waits 15 minutes and tries once more. If that fails too, the post goes out with the SVG thumbnail Claude draws as a backup (converted to PNG with `rsvg-convert`, since LinkedIn doesn't accept SVG).

To change the look, edit "The picture" in `writer/LINKEDIN_RUN.md`. To replace a picture by hand, overwrite `images/<post_number>.jpg`.

## Schedule (IST)

GitHub starts scheduled runs late, often by hours, and sometimes skips them. So the poster doesn't rely on exact cron times: it wakes up every 20 minutes, and `post_schedule.py` checks the clock in India.

| Slot | Posts any time from | until |
|------|---------------------|-------|
| Morning | 9:00 AM IST | 6:00 PM IST |
| Evening | 6:00 PM IST | midnight IST |

A slot is posted once, on the first wake-up after it opens, so a slow or skipped run is caught up by the next one. Nothing is posted between midnight and 9 AM: a missed evening post waits for the morning instead of going out at 1 AM. `post_progress.json` records each post's time in IST.

To change the times, edit `SLOTS` in `post_schedule.py`. The writer's cron lines in `writer.yml` are in UTC (IST − 5:30); each run stops at once if two fresh posts are already waiting.

## CSV Format

| Column | Required | Description |
|--------|----------|-------------|
| post_number | Yes | Post number (1, 2, 3...); also names the picture file |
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
