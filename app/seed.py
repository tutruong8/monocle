"""Demo data for a stranger's first run of monocle. One user with one profile, 13 made up postings. Can run twice"""
from datetime import date
from sqlmodel import Session, col, select
from app.auth import hash_pass
from app.db import engine, init_db
from app.ingest import upsert_posting
from app.llm import extract_pending
from app.matches import refresh_matches
from app.models import Match, Posting, Profile, User, utc_now

DEMO_EMAIL, DEMO_PASSWORD = "demo@example.com", "monocle-demo"  #demo login for your own machine, not a secret
SOURCE = "seed_demo"

PROFILE = {"levels": ["new_grad", "intern"], "degree": "bachelors", "grad_date": date(2027, 5, 15), "ms_start": None,
           "max_years": 1, "locations": ["New York", "Chicago"], "remote_ok": True, "stack": ["Python", "SQL"],
           "roles": ["software", "data"]}

#One posting shaped like a board's row. Every row has the same keys, so they insert as one batch
def demo(n: int, company: str, title: str, level: str, role: str, locations: str, description: str | None, terms: str | None = None) -> dict:
    slug = company.lower().split(" (")[0].replace(" ", "-")
    return {"external_id": f"demo-{n}", "url": f"https://jobs.example.com/{slug}/{n}", "company": company,
            "title": title, "level": level, "role": role, "locations": locations, "description": description, "terms": terms}

POSTINGS = [
    demo(1, "Acme Robotics (demo)", "Software Engineer, New Grad 2027", "new_grad", "software", "New York, NY",
         "Join the platform team right after graduation. Build backend services in Python and SQL with a mentor. "
         "A bachelor's in computer science or a related field. Hybrid: three days a week in our New York office."),
    demo(2, "Lakeshore Health (demo)", "Data Analyst, New Grad", "new_grad", "data", "Chicago, IL",
         "Turn hospital data into weekly reports with SQL and Python. Recent graduates welcome; no prior experience "
         "needed. Onsite in our Chicago office."),
    demo(3, "Brightwater Cloud (demo)", "Backend Engineer, New Grad (Remote)", "new_grad", "software", "Remote - US",
         "A fully remote team across the US. Write Go and Python services that run on AWS. Open to recent graduates "
         "with a bachelor's degree."),
    demo(4, "Harbor Labs (demo)", "Software Engineering Co-op, Spring 2027", "intern", "software", "New York, NY",
         "A spring co-op for students finishing their degree in 2027. Ship features in TypeScript and React with a "
         "mentor. Hybrid in New York.", terms="Spring 2027"),
    demo(5, "Northwind Data (demo)", "Junior Data Engineer", "new_grad", "data", "Chicago, IL", None),  # a list row: no description
    # 8 that fail, each for a different reason
    demo(6, "Keystone Systems (demo)", "Software Engineer I (Entry Level)", "new_grad", "software", "New York, NY",
         "An entry-level title, but we need 3+ years of professional experience with Java and SQL. Hybrid in New York."),
    demo(7, "Summit Analytics (demo)", "Data Science Intern, Summer 2027", "intern", "data", "Chicago, IL",
         "A summer internship for students returning to school in the fall. Python, SQL and experiment analysis. "
         "Onsite in Chicago.", terms="Summer 2027"),
    demo(8, "Pioneer Software (demo)", "Senior Software Engineer", "unknown", "software", "New York, NY",
         "Own the design of our billing platform. 8+ years of experience."),
    demo(9, "Redwood Defense (demo)", "Software Engineer, New Grad", "new_grad", "software", "New York, NY",
         "Build mission software in C++ for government programs. An active security clearance is required on day one. "
         "Onsite in New York."),
    demo(10, "Cascade AI (demo)", "Data Scientist, New Grad", "new_grad", "data", "Seattle, WA",
         "Train ranking models in Python with our search team. Onsite in Seattle five days a week."),
    demo(11, "Ridge Capital (demo)", "Quantitative Research Analyst, New Grad", "new_grad", "finance", "New York, NY",
         "Research trading signals with Python and statistics. Recent graduates welcome. Hybrid in New York."),
    demo(12, "Atlas ML (demo)", "Machine Learning Engineer, New Grad", "new_grad", "data", "Chicago, IL",
         "A master's or PhD in machine learning is required. PyTorch and Python. Hybrid in Chicago."),
    demo(13, "Beacon Tech (demo)", "2027 New Grad Info Session", "event", "software", "Remote - US",
         "Meet our engineers at a virtual info session and hear about next year's openings."),
]

def main() -> None:
    init_db()  # tables exist already if the api has started; harmless if not
    with Session(engine) as session:
        user = session.exec(select(User).where(User.email == DEMO_EMAIL)).first()
        if user is None:
            user = User(email=DEMO_EMAIL, pass_hash=hash_pass(DEMO_PASSWORD))
            session.add(user)
            session.commit()
            session.refresh(user)
        profile = session.get(Profile, user.id) or Profile(user_id=user.id)
        for name, value in PROFILE.items():
            setattr(profile, name, value)
        session.add(profile)
        counts = upsert_posting(session, SOURCE, POSTINGS, utc_now())  # the same door real postings come through
        session.commit()
        extract_pending(session, SOURCE)  # the fake LLM unless your .env says ollama
        refresh_matches(session, user_id=user.id)

        rows = session.exec(
            select(Posting, Match).join(Match, col(Match.posting_id) == col(Posting.id))
            .where(Posting.source == SOURCE, Match.user_id == user.id).order_by(col(Posting.id))
        ).all()
        print(f"Seeded {counts['unique']} demo postings ({counts['new']} new) for {DEMO_EMAIL}:")
        for posting, match in rows:
            why = "" if match.passed and not match.reasons else f"  ({'; '.join(match.reasons)})"
            print(f"  {'pass' if match.passed else 'fail'}  {posting.company} | {posting.title}{why}")
        passed = sum(1 for _, match in rows if match.passed)
        print(f"{passed} of {len(rows)} pass. Log in at http://localhost:8000/docs as {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()