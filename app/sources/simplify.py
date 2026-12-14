import os

from app.sources.http import polite_get
from app.sources.labels import degrees_from_list, role_from_category

LIST_URLS = {
    "new_grad": os.environ.get(
        "SIMPLIFY_NEW_GRAD_URL",
        "https://raw.githubusercontent.com/SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json",
    ),
    "intern": os.environ.get(
        "SIMPLIFY_INTERN_URL",
        "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json",
    ),
}

#List's rows and its new Etag, or raise NotModified when it hasn't changed since 'etag'
def fetch_simplify(level: str, etag: str | None) -> list[dict]:
    response = polite_get(LIST_URLS[level], etag=etag)
    rows = [
        {
            "external_id": item["id"],
            "url": item["url"],
            "company": item["company_name"],
            "title": item["title"],
            "level": level,
            "terms": "; ".join(item.get("terms") or []) or None,
            "locations": "; ".join(item.get("locations") or []) or None,
            "role": role_from_category(item.get("category")),
            "degrees": degrees_from_list(item.get("degrees")),
        }
        for item in response.json()
        if item.get("active") and item.get("is_visible", True)
    ]
    return rows, response.headers.get("etag")