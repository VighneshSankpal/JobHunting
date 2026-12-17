# Job alert bot - Pune / Maharashtra, AI/ML & data, internships and freshers

Checks job sources every 30 minutes and sends a Telegram message the moment a matching **new** posting appears.
Free to run on GitHub Actions (private repo: roughly 1,100-1,500 of the 2,000 free minutes/month).

```
career-site APIs ─┐
Gmail alert mails ─┤                                   ┌─> 🔥 instant Telegram (score >= 70, Pune/Maharashtra)
Adzuna API ────────┼─> normalize ─> dedupe ─> filter ──┤
Apify (LinkedIn,   │      (SQLite)          + score    └─> 📋 daily digest (score 40-69, remote, other)
 Naukri, Glassdoor)┤
Careers-page watch ┘
```

## One-time setup (about 20 minutes)

1. **Telegram bot.** In Telegram open **@BotFather** -> `/newbot` -> copy the token. Send any message to your new bot, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ...}`.
2. **GitHub.** Create a **private** repo, push this folder to it. Settings -> Secrets and variables -> Actions -> add:

   | Secret | Needed for | Required |
   |---|---|---|
   | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | alerts | **yes** |
   | `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | LinkedIn/Naukri/Glassdoor alert emails (free, safest) | strongly recommended |
   | `APIFY_TOKEN` | LinkedIn/Naukri/Glassdoor scraping via Apify actors | optional |
   | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Adzuna API (developer.adzuna.com, free) | optional |
   | `ANTHROPIC_API_KEY` | LLM re-scoring of borderline jobs (also set `scoring.use_llm: true`) | optional |

3. **Gmail alerts (best way to get LinkedIn / Naukri / Glassdoor instantly, no ban risk).** On each site save a search
   (Pune or Maharashtra, entry level / 0-1 years, one per role: data scientist, ML, data analyst, data engineer) and turn on
   **instant or daily email alerts**. Create a Gmail *App Password* (Google Account -> Security -> 2-Step Verification -> App passwords).
   The bot reads those emails read-only and never marks them as read.
4. **Edit `companies.yaml`.** Slugs are best guesses. Open `jobs.lever.co/<slug>` / `boards.greenhouse.io/<slug>` in a browser to
   verify; the log prints a warning for each slug that fails. Add every company you care about.
5. **Run it once:** Actions tab -> *job-alerts* -> *Run workflow*. The first run sends a **starter list** of everything that
   matches right now; after that you only get new postings.

## The company list (640 companies included)
Three sources are merged automatically, earlier ones winning on duplicates:
1. `companies.yaml` - hand-picked, Pune-targeted (e.g. Amazon / Barclays / Mastercard pages pre-filtered to Pune).
2. `companies_extra.yaml` - your three lists (`pune`, `verified`, `watchlist`), merged and cleaned:
   **30 companies on job-board APIs** (Greenhouse / Lever / Workable: real job titles, locations, dates, so you get real alerts)
   and **610 careers pages** (change-watch only). 44 pages were dropped because the URL was clearly wrong
   (an FTC scam-warning page, `.js` files, blog posts, non-India job boards ...) - see `data/dropped_entries.txt`.
3. `companies_discovered.yaml` - optional, written by `python -m jobalert.discover` (below).

Add more lists any time: `python -m jobalert.companies --import my_new_list.yaml --out companies_extra.yaml`
(same `name / ats / slug-or-url` format; it merges, de-duplicates and cleans).

**Upgrade page-only companies to real job data.** Most of the 610 are only watched for "page changed". Many of them probably use
Greenhouse/Lever/Ashby/SmartRecruiters/Workable under the hood. On your laptop (needs internet):
`python -m jobalert.discover --names data/company_names_extra.txt --out companies_discovered_extra.yaml`
then rename/merge the result into `companies_discovered.yaml`. Each line ends with an example job URL - delete lines for the wrong company.
For more names use `data/company_names.txt` (219 seed names) or your own list.

## How careers-page watching behaves (read this)
- A page change arrives as **one separate message** ("Careers pages that changed") in the 8:00 AM digest, never mixed with job alerts.
- A page that changes on *every* visit (rotating banners, timestamps) is muted automatically until it is stable again.
- **Big blind spot:** many large employers load their job list with JavaScript, so the bot only sees an empty shell and cannot notice new jobs.
  That is normal. For those companies your coverage comes from LinkedIn / Naukri / Adzuna / alert emails, which search *all* companies.
  Treat the page watchers as a bonus, and the API boards + aggregators as the backbone.

## Cost / limits
- Apify actors cost about **$0.40 per 1,000 jobs + $0.001 per run**. With the defaults (2 sites x 4 keywords x Pune, twice a day,
  max 30 jobs per run) expect roughly **$3-6/month**; Apify's free plan includes $5 of monthly credit. Add `glassdoor` or more
  locations in `config.yaml -> apify` only if you need them. Gmail alerts already cover those sites for free.
- GitHub may delay scheduled runs by several minutes, and pauses schedules on a repo with no activity for 60 days (re-enable in the Actions tab).
- The "already seen" database lives in the Actions cache. If it is ever evicted you will get one repeat starter list, never a missed job.

## Tuning
Everything is in `config.yaml`: target roles, excluded words, Pune/Maharashtra locations, fresher signals, thresholds.
`python -m pytest tests` runs the checks. Try it locally without any accounts:
`python -m jobalert --dry-run --from-json tests/fixtures/demo_run1.json`

## Known limits (read these)
- **Career-page watching** only says "page changed", not what changed. Prefer companies on Greenhouse/Lever/Ashby/SmartRecruiters.
- **Apify output field names are not documented by the actors.** The mapper tries many common names and logs `could not map item keys=...`
  if it fails. Check the first run's log and adjust `FIELD_CANDIDATES` in `collectors/apify_jobs.py`.
- Experience parsing is regex-based; odd wording can slip through (that is what the optional LLM scoring step is for).
- Respect each site's terms: this bot uses public APIs, email alerts you receive yourself, and third-party actors; it never logs into your accounts.
