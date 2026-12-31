"""Role keyword taxonomy loader.

Roles live in ``data/roles.json`` so users can extend them without touching
code. A role defines ``core`` (must-have, weight 1.0) and ``secondary``
(weight 0.5) keywords. Keyword coverage is the biggest ATS category.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
ROLES_PATH = os.path.join(DATA_DIR, "roles.json")

STOPWORDS = frozenset("""
a about above after again against all also am an and any are as at be because
been before being below between both but by can could did do does doing down
during each few for from further had has have having he her here hers him his
how i if in into is it its itself just me more most my no nor not now of off on
once only or other our out over own same she should so some such than that the
their them then there these they this those through to too under until up us
very was we were what when where which while who whom why will with would you
your years year experience experienced work working role team strong ability
skills knowledge including etc using use used must plus new good need looking
join candidate opportunity responsibilities requirements preferred ideal
apply company benefits salary equal employer diverse gender race veteran
disability religion orientation sexual identity national origin visa
sponsorship relocation remote hybrid onsite full-time part-time contract
""".split())

_TOKEN_RE = re.compile(r"[a-z][a-z0-9+#./-]*[a-z0-9+#]")


def _load() -> dict:
    try:
        with open(ROLES_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}


_ROLES = _load()


def available_roles() -> list:
    return list(_ROLES.keys())


def role_keywords(role: str) -> tuple:
    """Return (core, secondary) keyword lists for a role (case-insensitive)."""
    data = _ROLES.get(role) or _ROLES.get(role.title())
    if not data:
        # Unknown role: fall back to a generic tech keyword pool.
        data = {
            "core": ["python", "aws", "docker", "git", "linux", "sql", "rest api",
                     "ci/cd", "automation", "monitoring", "security", "agile"],
            "secondary": ["terraform", "kubernetes", "jenkins", "github actions",
                           "javascript", "java", "testing", "documentation"],
        }
    return [k.lower() for k in data["core"]], [k.lower() for k in data["secondary"]]


def job_description_keywords(jd_text: str, limit: int = 25) -> list:
    """Most frequent meaningful tokens in a pasted job description."""
    tokens = [t for t in _TOKEN_RE.findall(jd_text.lower())
              if len(t) > 2 and t not in STOPWORDS]
    return [t for t, _ in Counter(tokens).most_common(limit)]


def keyword_coverage(resume_lower: str, role: str, jd_text: str = "") -> dict:
    """Weighted coverage of the role taxonomy (+ JD terms when provided).

    Must-have (core) keywords carry 75% of the weight, nice-to-have
    (secondary) 25% — mirroring how ATS filters rank hard requirements
    over nice-to-haves.
    """
    core, secondary = role_keywords(role)
    matched_core = [k for k in core if k in resume_lower]
    matched_sec = [k for k in secondary if k in resume_lower]
    missing_core = [k for k in core if k not in resume_lower]
    missing_sec = [k for k in secondary if k not in resume_lower]

    core_frac = len(matched_core) / len(core) if core else 1.0
    sec_frac = len(matched_sec) / len(secondary) if secondary else 1.0
    tax_cov = 0.75 * core_frac + 0.25 * sec_frac

    jd_cov, jd_missing = None, []
    if jd_text and jd_text.strip():
        jd_keys = job_description_keywords(jd_text)
        jd_missing = [k for k in jd_keys if k not in resume_lower]
        jd_cov = 1 - (len(jd_missing) / len(jd_keys)) if jd_keys else 0.0
        coverage = 0.7 * tax_cov + 0.3 * jd_cov
    else:
        coverage = tax_cov

    return {
        "coverage": coverage,
        "taxonomy_coverage": tax_cov,
        "jd_coverage": jd_cov,
        "matched": matched_core + matched_sec,
        "missing_core": missing_core,
        "missing_secondary": missing_sec,
        "missing_jd": jd_missing,
    }
