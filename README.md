<a id="readme-top"></a>

<!-- PROJECT LOGO -->
<br />
<div align="center">
  <h1 align="center">monocle</h1>

  <p align="center">
    <h2>1,000+ Job and Internship postings in one singular no bloat email</h2>
  </p>
</div>



<!-- TABLE OF CONTENTS -->
<details>
  <summary>Table of Contents</summary>
  <ol>
    <li>
      <a href="#so-what-is-monocle">About The Project</a>
      <ul>
        <li><a href="#built-with">Built With</a></li>
      </ul>
    </li>
    <li>
      <a href="#getting-started">Getting Started</a>
      <ul>
        <li><a href="#prerequisites">Prerequisites</a></li>
        <li><a href="#installation">Installation</a></li>
      </ul>
    </li>
    <li><a href="#usage-the-5-minute-demo">Usage</a></li>
    <li><a href="#roadmap">Roadmap</a></li>
    <li><a href="#contact">Contact</a></li>
  </ol>
</details>

<!-- ABOUT THE PROJECT -->
## So... what is monocle?
"monocle" watches new-grad and internship postings so a student only reads what they qualify for. It condenses thousands of postings into one singular email. No filler, no bloat, no BS.

# The Problem
One community list holds thousands of active new-grad software postings, with 100+ of them added in the last 7 days (New-Grad-Positions). Its internship list adds 1,300+ software internships (Summer2027-Internships); both counts are from Oct 23, 2026. Many "entry-level" postings quietly ask for 3+ years of experience, and many internships require you to return to school afterward. So most of the reading goes to jobs you can't get, and by the time a good one turns up, it is days old or already closed.

# Who has it?
Students who are graduating in 2027 who want an entry role with the computer science degree they worked hard for for 4+ years, which is describing me as well.

# 10x claim
Finding a posting that fits my resume takes me about 30 minutes to an hour daily; monocle turns this into a 2 minute email with only new postings that fits what I want.

# Core features
1. Profile and company watchlist: target levels (new grad, internship or both), degree and graduation date, a planned master's start if any, locations, remote, stack, max years of experience.
2. Ingest from both community lists (new grad and internships) plus Greenhouse, Ashby and Lever feeds; each posting saved once, vanished ones marked closed.
3. Extract facts from each posting with an LLM; plain Python rules decide pass or fail.
4. Daily 8:00 digest email of new postings that passed, with a full-time section and an internship section.
5. Application tracker (saved, applied, interviewing, rejected, offer) and a weekly PDF of the pipeline.

# Concepts used
| Concept | In monocle | Where it lives |
|-|-|-|
| API endpoints | Watchlist, postings feed, application status, job status (202 Accepted for slow work) | app/main.py, app/routes/ |
| Database | Postgres: postings, extractions, matches, jobs, digests, LLM cost log | app/models.py, app/ingest.py, app/matches.py |
| Authentication | Register and log in with JWT; every route except /health is protected and scoped to its user | app/auth.py, app/routes/auth.py |
| Background and cron jobs | A worker container: ingest every 6 hours, extraction queue, 8:00 digest, Sunday report | app/worker.py, app/jobs.py |
| Reporting | Daily digest email (Mailpit locally) and a weekly PDF of your applications | app/reports/ |
| Caching | Extractions stored by a hash of the posting text; ETags on the community lists | app/llm.py, app/sources/http.py |
| LLM integration | Posting text to validated JSON facts, every call logged with tokens, latency and cost | app/llm.py |

All 7 concepts come from the brief's main table: no swaps.

## Non-goals
- No auto applying
- No sites that forbid scraping (LinkedIn, Indeed, etc.)
- No fetching descriptions from Workday pages; those postings use the community list's fields only.
- No front end beyond Swagger UI and the emails.

Data. Public job postings only. No résumé is needed: the rules read your profile fields, and the demo seeds a made-up profile.
<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Built With
- FastAPI and SQLModel on Python 3.14, with Postgres 18
- A worker container: APScheduler for the schedule, a Postgres table as the job queue
- Ollama running qwen2.5:3b for extraction, or a regex "fake LLM" that needs no download
- Mailpit to catch email locally; fpdf2 and Be Vietnam Pro for the weekly PDF
- Docker Compose and uv

<p align="right">(<a href="#readme-top">back to top</a>)</p>

<!-- GETTING STARTED -->
# Getting Started

## Prerequisites

- Docker with Compose v2: Docker Desktop on macOS or Windows, Docker Engine on Linux
- git

Nothing else: Python, Postgres and the mail server all run in containers.

## Installation

```bash
git clone https://github.com/tutruong8/monocle.git
cd monocle
cp .env.example .env
docker compose up --build -d
docker compose exec api uv run python -m app.seed
```

First build takes a few minutes. `docker compose ps` should then show `api`, `db`, `mailpit` and `worker` as Up. The seed prints 13 made-up demo postings and says 5 of them pass for the demo user.

`.env.example` works as it is for a demo on your own machine. Before using Monocle for real, set your own `JWT_SECRET` (`openssl rand -hex 32`) and your time zone in `TZ`.

## Usage: the 5-minute demo

1. Open http://localhost:8000/docs.
2. Click **Authorize**, enter username `demo@example.com` and password `monocle-demo`, then click **Authorize** and **Close**.
3. **GET /postings**: click Try it out, set `passed` to `true`, and Execute. Five postings pass. Set it to `false`: eight fail, each with its reason (an "entry-level" job asking for 3+ years, an internship that requires returning to school, a security clearance, the wrong city, a finance role, a master's required, a senior title, and an info session).
4. **GET /me/profile**: Execute and copy the response body. **PUT /me/profile**: Try it out, paste it, add `"Seattle"` to `locations`, and Execute. Run step 3 again: now six pass, because Cascade AI's only problem was its city.
5. **POST /admin/reports/daily**: Execute. It answers `{"sent": 1, ...}`. Open http://localhost:8025: Mailpit shows "Monocle: 6 new postings worth your time", with a full-time and an internship section.
6. **PATCH /postings/{posting_id}/status**: use the `id` of any posting from step 3 and the body `{"status": "applied"}`. Then **GET /reports/weekly.pdf**: Execute, then Download file. The weekly report lists it under "You applied to 1".

The demo uses made-up postings. To fetch real ones now instead of waiting for the 6-hour schedule, run **POST /admin/schedule/ingest** and watch `docker compose logs worker -f`.

## Using the real LLM (optional)

The fake LLM is a few regexes. For real extraction, set these two lines in `.env`:

```
LLM_PROVIDER=ollama
COMPOSE_PROFILES=llm
```

Then start Ollama and download the model once (about 2 GB):

```bash
docker compose up -d
docker compose exec ollama ollama pull qwen2.5:3b
```

It runs on a CPU, at several seconds per posting. Facts are cached by the posting's text, so each text costs one call.

## Configuration

| Variable | In `.env.example` | What it does |
|-|-|-|
| `JWT_SECRET` | dev placeholder | Signs login tokens. 32+ characters; replace it for real use |
| `TZ` | `America/New_York` | Time zone for the 8:00 digest and Sunday 18:00 report |
| `CONTACT_EMAIL` | `you@example.com` | Sent in the User-Agent of every request to a job board, so sites can reach you |
| `SMTP_HOST`, `SMTP_PORT` | `mailpit`, `1025` | Where email goes; Mailpit catches all of it locally |
| `SMTP_USER`, `SMTP_PASSWORD` | empty | Only for a real mail server; use an app password, never your real one |
| `LLM_PROVIDER` | `fake` | `fake` (regexes, no download) or `ollama` |
| `COMPOSE_PROFILES` | empty | `llm` also starts Ollama container |
| `POSTGRES_PASSWORD`, `DATABASE_URL` | `change-me` | Database login. Postgres is reachable only inside Docker, and the password applies when its volume is first created |

## Stopping and resetting

- `docker compose down` stops everything and keeps your data.
- `docker compose down -v` not only stops, but also deletes the database, so the next `up` starts empty.

## Troubleshooting

- **The api keeps restarting:** run `docker compose logs api`. The usual cause is a `JWT_SECRET` shorter than 32 characters.
- **Port 8000 or 8025 is already in use:** stop whatever holds it, or change the left-hand number under `ports` in `compose.yaml`.
- **"Not logged in or tokens have expired":** tokens last 60 minutes. Click Authorize again.
- **The digest says `already_sent`:** each user gets at most one a day, and the worker sends today's when it starts after 8:00. Check Mailpit.
- **A code change didn't show up:** `docker compose up --build -d`.

## Known limitations

- Monocle trusts a source's own labels over the model, so a wrong label wins: an MBA internship listed as "Bachelor's" still passes.
- `remote_ok` accepts any remote role, including "Remote in Canada".
- Postings without a description (Workday ones, for example) pass as "unverified" when the list's own fields fit.
- The digest needs the computer on. If it's off at 8:00, the worker sends when it starts; a day it never starts gets no email, and the next digest covers the gap.

# Roadmap

- Accept remote roles only in your own country
- Re-read postings with the real LLM after switching from the fake one
- Let users choose their digest time
- Scary-case tests from the plan, runnable with one command
- Deploy the api, worker, and Postgres on a free tier
- Also focus on IT roles along with CompSci, my interest has leaned toward that as of late

See the [open issues](https://github.com/tutruong8/monocle/issues) for a full list of proposed features (and known issues).

<p align="right">(<a href="#readme-top">back to top</a>)</p>

# Credits

- Job data: SimplifyJobs' [New-Grad-Positions](https://github.com/SimplifyJobs/New-Grad-Positions) and [Summer2027-Internships](https://github.com/SimplifyJobs/Summer2027-Internships) lists, fetched at run time and never stored in this repo, plus the public Greenhouse, Ashby and Lever job board APIs.
- Font: [Be Vietnam Pro](https://github.com/bettergui/BeVietnamPro) by the Be Vietnam Pro Project Authors, under the SIL Open Font License 1.1 (`app/reports/fonts/OFL.txt`).

<!-- CONTACT -->
# Contact

Travis Tú Trương - travistu8@icloud.com

Project Link: [https://github.com/tutruong8/monocle](https://github.com/tutruong8/monocle)

<p align="right">(<a href="#readme-top">back to top</a>)</p>