# My 10x Solution - Travis Trương

Monocle watches new-grad and internship postings and sends me one 8:00 email with only the ones I qualify for. For every thousands of postings, I just get one short email out.

## The Problem

On October 23, 2026, come community list (SimplifyJobs' New-Grad-Positions) held 1,107 active new-grad software postings, 112 of them added that week, and its internship list (Summer2027-Internships) held 1,359 software internships. Many "entry-level" postings quietly ask for 3+ years of experience, and many internships require returing to college. So most of my readings went up to jobs I wasn't able to get, and by the time something great turned up, it was old or closed.

## Who has it?

Students graduating in spring 2027 who are applying for entry-level roles, or internships before a master's. That includes me unfortunately.

## The 10x claim

Before, around half an hour to a whole hour a day going through list and openings to find and apply to few that fit or loosely fit. After: a 5-minute read of one morning email that only lists new postings that passes my rules. This was tested through a timer I set searching for a job to apply to, and afterwards, I check the mailpit.

## What it does?

1. **Profile and watchlist:** target levels (new grad, internship, or both), degree, graduation date, a planned master's start, location, remote, roles, and number of years of experience.
2. **Ingest:** Both community list every 6 hours, plus Greenhouse, Ashby, and Lever boards for companies on my watchlist. Each posting is saved once, and vanished ones are marked closed.
3. **Extract and decide:** an LLM turns each description into facts; plain Python rules decide pass or fail, with a reason for every failure.
4. **Daily digest:** an 8:00 email of new passes, in a full-time and internship section.
5. **Tracker and weekly PDF:** saved, appied, interviewing, rejected, offer, with a Sunday report
On my own profile, 257 of 3053 open new-grad postings pass, and 290 of 5057 internships

## How is it built?

A `docker compose up` starts four containers:
1. api (FastAPI)
2. worker (APScheduler and a job queue)
3. db (Postgres 18)
4. mailpit (local inbox)
There's a fifth one, ollama, if you want to turn on the real LLM. Slow work travels as a row in a jobs table: The API writes it and the worker claims it, so a slow job board or model never holds up a request. Postings are shared and saved once; what personal (verdict. reasons, application status) lives in a per-user matches table.

| Concept | In Monocle | Where it lives |
|-|-|-|
| API endpoints | Watchlist, postings feed, application status, job status (202 Accepted for slow work) | `app/main.py`, `app/routes/` |
| Database | Postgres: postings, extractions, matches, jobs, digests, LLM cost log | `app/models.py`, `app/ingest.py`, `app/matches.py` |
| Authentication | JWT login; every route except /health is protected and scoped to its user | `app/auth.py`, `app/routes/auth.py` |
| Background and cron jobs | Worker: ingest every 6 hours, extraction queue, 8:00 digest, Sunday report | `app/worker.py`, `app/jobs.py` |
| Reporting | Daily digest email and a weekly PDF of my applications | `app/reports/` |
| Caching | Extractions stored by a hash of the posting text; ETags on the community lists | `app/llm.py`, `app/sources/http.py` |
| LLM integration | Posting text to validated JSON facts, every call logged with tokens, latency and cost | `app/llm.py` |

All 7 concepts come from the brief's main table: no swaps.

## Decisions that mattered

- **The LLM Model reads, but python rules decide** Using qwen2.5:3b through Ollama due to taking only 2GB, this LLM only fills in a validated form of facts: years required, degrees, graduation window, return to school, clearance, remote. The decision to pass or fail is plain Python with a reason for each failure, so every verdict can be tested and explained.
- **A source's facts beats the model.** Spot-checking IMC's passes, although 4 were right, the fifth was a role IMC's own board labels "Experienced" that the model called entry-level. Monocle now reads Greenhouse metadata and Simplify's categories first and then asks the model for missing data.
- **Cache by text, not by posting.** Keys extracted facts the extractor version and the cleaned text, so the same description costs only one singular LLM call, bringing a board's first extraction from 21.9 minutes to 0.5 seconds on the rerun because every text was cached. One `/extract` call drops from 9.6 s to 0.003 s. The community lists use ETags, so an unchanged list costs a 304 and no work.
- **One email a day, even if the job runs twice.** Each digest first claims a (user, kind, day) row with a unique constraint, so a retry or a restart can't send a duplicate.

## What broke, and what I learned

- **The worker saved no verdicts.** `refresh_matches` filtered on `Profile.user_id == user_id`. Called from the worker, `user_id` is `None`, and SQLAlchemy turns `== None` into `IS NULL`, which matched zero profiles. Saving my profile passed a real id, so the bug hid until my first digest came back empty. A filter on `None` is not "no filter".
- **A fresh-clone test caught two things my machine hid.** The placeholder `JWT_SECRET` in `.env.example` was 29 characters and the API requires 32, so a stranger's first `docker compose up` would've crashed. And the weekly PDF couldn't be downloaded from Swagger, because the route sent it as `inline`. Both are fixed.

## Known limitations

- A wrong label from a source wins: an MBA internship listed as "Bachelor's" still passes.
- "Remote" passes even when it means remote in another country.
- The digest needs the computer on. If it's off at 8:00, the worker sends when it starts.

## Run it

You need Docker with Compose v2, and git.

```bash
git clone https://github.com/tutruong8/monocle.git
cd monocle
cp .env.example .env
docker compose up --build -d
docker compose exec api uv run python -m app.seed
```

Then open http://localhost:8000/docs, log in as `demo@example.com` / `monocle-demo`, and follow the 5-minute demo in the README. Mailpit shows the emails at http://localhost:8025.