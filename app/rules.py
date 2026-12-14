"""Rules: Determines what facts mean without database, clock, model. Same inputs and verdict."""

import re 
from dataclasses import dataclass, field
from datetime import date

from app.llm import PostingFacts
from app.models import Posting, Profile

LEVEL_NAMES = {"new_grad": "new graduate", "intern": "internship"}
DEGREE_RANK = {"bachelors": 1, "masters": 2, "phd": 3}
DEGREE_NAMES = {"bachelors": "bachelor's", "masters": "master's", "phd": "PhD"}
TERM = re.compile(r"(winter|spring|summer|fall|autumn)\s+(\d{4})", re.IGNORECASE)
TERM_LAST_MONTH = {"winter": 3, "spring": 5, "summer": 8, "fall": 12, "autumn": 12}

@dataclass
class Verdict:
    passed: bool
    reasons: list[str] = field(default_factory=list)

def month(d: date) -> str:
    return d.strftime("%b %Y")

def internship_year(today: date) -> int:
    return today.year if today.month <= 5 else today.year + 1

def evaluate(posting: Posting, facts: PostingFacts | None, profile: Profile, today: date) -> Verdict:
    reasons = []

# Level check: Model's answer if  it has one, otherwise community list's
    level = posting.level if posting.level != "unknown" else (facts.level if facts else "unknown")
    level = "new_grad" if level == "entry" else level
    if level == "event":
        reasons.append("an event or interest form, not a job")
    elif level in ("mid", "senior"):
        reasons.append(f"{level}-level role")
    elif level in LEVEL_NAMES and level not in profile.levels:
        wanted = " or ".join(LEVEL_NAMES[x] for x in profile.levels)
        reasons.append(f"{LEVEL_NAMES[level]} role (wanted {wanted})")
    if posting.extract_status == "skipped":
        return Verdict(False, reasons or ["senior title"])

#Term: Community list says "summer <year> or fall <year>." Fail only when every term listed is already over
    terms = TERM.findall(posting.terms or "")
    if terms and all((int(year), TERM_LAST_MONTH[season.lower()]) < (today.year, today.month) for season, year in terms):
        reasons.append(f"term already over: {posting.terms}")

# Location: any of your places inside any of theirs, case insensitive. Remote is fine if allowed
    places = facts.locations if facts and facts.locations else [p.strip() for p in (posting.locations or "").split(";") if p.strip()]
    remote = facts.remote if facts else ("remote" if any("remote" in p.lower() for p in places) else "unknown")
    if remote == "remote" and not profile.remote_ok:
        reasons.append("remote role (not allowed)")
    elif profile.locations and places and remote != "remote":
        if not any(want.lower() in place.lower() for want in profile.locations for place in places):
            reasons.append(f"in {'; '.join(places[:3])}; you want {', '.join(profile.locations)}")

#Role and degree: Source's label first, then model
    role = posting.role or (facts.role if facts else None)
    if profile.roles and role and role not in profile.roles:
        reasons.append(f"role {role} not in your roles: {', '.join(profile.roles)}")

    degree = "masters" if level == "intern" and profile.ms_start else profile.degree #master student by then
    accepted = posting.degrees or (facts.degrees_accepted if facts else [])
    if accepted:
        lowest = min(accepted, key=DEGREE_RANK.__getitem__)
        if DEGREE_RANK[lowest] > DEGREE_RANK[degree]:
            reasons.append(f"{DEGREE_NAMES[lowest]} degree required (you have {DEGREE_NAMES[degree]})")

#No facts: only checks above were possible.
    if facts is None:
        note = ("unverified: no description to check" if posting.description is None else "unverified: facts need review")
        return Verdict(not reasons, reasons or [note])

    if facts.min_years_experience is not None and facts.min_years_experience > profile.max_years:
        reasons.append(f"{facts.min_years_experience} years experience (you want {profile.max_years})")

    start, end = facts.grad_window_start, facts.grad_window_end
    if profile.grad_date and (start or end) and not (level == "intern" and profile.ms_start):
        if (start and profile.grad_date < start) or (end and profile.grad_date > end):
            window = f"{month(start)} to {month(end)}" if start and end else f"from {month(start)}" if start else f"by {month(end)}"
            reasons.append(f"graduation date {month(profile.grad_date)} outside window {window}")

    if facts.must_return_to_school and profile.grad_date:
        year = internship_year(today)
        still_studying = profile.grad_date > date(year, 8, 31) or (profile.ms_start and profile.ms_start.year <= year)
        if not still_studying:
            plan = f"a master's starting {month(profile.ms_start)}" if profile.ms_start else "no master's planned"
            reasons.append(f"must return to school after Summer {year}; you graduate {month(profile.grad_date)} and have {plan}")

    if facts.clearance_required:
        reasons.append("clearance required")

    return Verdict(not reasons, reasons)