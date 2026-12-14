import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LANGUAGES = {"en": "English", "ta": "தமிழ்", "si": "සිංහල"}
COPY = {}
for line in (ROOT / "copy.txt").read_text(encoding="utf-8").splitlines():
    key, *values = line.split("|")
    COPY[key] = dict(zip(LANGUAGES, values, strict=True))

CATEGORIES = {}
for block in (ROOT / "categories.txt").read_text(encoding="utf-8").strip().split("\n\n"):
    slug, title, *role_lines = block.splitlines()
    roles = {}
    for line in role_lines:
        key, *labels = line.split("|")
        roles[key] = dict(zip(LANGUAGES, labels, strict=True))
    CATEGORIES[slug[1:-1]] = (dict(zip(LANGUAGES, title.split("|"), strict=True)), roles)

CATEGORY_IMAGES = {
    "engineering": "engineering", "technicians": "technicians", "skilled-trades": "training",
    "machinery": "machinery", "management": "civil", "general-support": "construction",
}
COUNTERS = {"labour": "training", "technician": "technicians", "handover": "handover", "processing": "construction"}
FINANCIAL_METRICS = ("tax_vat", "company_profit", "company_assets", "labour_share", "owners_profit")
SKILLS = ["masonry", "plastering", "painting", "carpentry", "welding", "steel_fixing", "plumbing", "electrical", "tiling", "roofing", "machine_operation"]
COMPANY = json.loads((ROOT / "company.json").read_text(encoding="utf-8"))


def strings(lang):
    return {key: pair[lang] for key, pair in COPY.items()}


def categories(lang):
    return [{
        "slug": slug, "label": title[lang], "roles": {key: item[lang] for key, item in roles.items()},
        "image": CATEGORY_IMAGES[slug],
    } for slug, (title, roles) in CATEGORIES.items()]


def company(lang):
    paragraphs = [p for p in COMPANY[lang] if p != "BIG PATH BUILDERS PRIVATE LIMITED"]
    if lang == "ta":
        paragraphs[2:4] = [" ".join(paragraphs[2:4])]
    return {
        "headline": paragraphs[0], "about": paragraphs[2:4], "mission": paragraphs[4:6],
        "reach": paragraphs[6], "commitment": paragraphs[7:9],
        "message_title": paragraphs[9], "message": paragraphs[10], "closing": paragraphs[11:],
    }
