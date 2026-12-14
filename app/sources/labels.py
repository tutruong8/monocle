"""Turn each source's own labels into Monocle's words. Data the company wrote beats a model's guess."""
import re

ROLE_WORDS = [("software", r"software"), ("data", r"\bdata\b|\bai\b|\bml\b|machine learning"), ("hardware", r"hardware"),
              ("product", r"product"), ("finance", r"quant")]
DEGREE_WORDS = {"bachelor's": "bachelors", "master's": "masters", "mba": "masters", "phd": "phd"}
LEVEL_WORDS = [("event", r"\bevent\b|interest form"), ("intern", r"\bintern(ship)?\b|working student|co-?op"),
               ("new_grad", r"\bgraduate\b|new grad|early career|entry"), ("mid", r"\bexperienced\b|\bsenior\b")]


def first_match(text: str, table: list[tuple[str, str]]) -> str | None:
    return next((label for label, pattern in table if re.search(pattern, text, re.IGNORECASE)), None)

#Community list category ("Software", "AI/ML/Data", "Quant", ...) as one of your roles
def role_from_category(category: str | None) -> str | None:
    return first_match(category or "", ROLE_WORDS)

#["Bachelor's", "Master's"] -> ["bachelors", "masters"], MBA is masters.
def degrees_from_list(degrees: list[str] | None) -> list[str]:
    words = [d.lower().replace("’", "'") for d in degrees or []]
    return sorted({DEGREE_WORDS[w] for w in words if w in DEGREE_WORDS})

#Greenhouse board's own level label where it publishes one (IMC: "Worker Sub Type": "Experienced"). Only dropdown fields count: values are short labels, not free text
def level_from_metadata(metadata: list[dict] | None) -> str:
    for field in metadata or []:
        value = field.get("value")
        if field.get("value_type") in ("single_select", "multi_select") and value:
            text = value if isinstance(value, str) else " ".join(value)
            if level := first_match(text, LEVEL_WORDS):
                return level
    return "unknown"