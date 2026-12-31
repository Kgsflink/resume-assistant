"""ATS scoring engine — a transparent 100-point rubric.

Seven weighted categories (like commercial ATS scanners, but every check
is visible in the report):

  A. Contact Information ........ 10   name/email/phone/location/LinkedIn
  B. Required Sections .......... 12   summary/skills/experience/education...
  C. Keyword Coverage ........... 25   vs role taxonomy + pasted job desc
  D. Action Verb Openings ....... 12   bullets that lead with strong verbs
  E. Quantified Impact .......... 13   metrics per entry + per bullet
  F. Formatting & Parseability .. 14   markers, dates, headers, length...
  G. Writing Quality ............ 14   bullet length, pronouns, filler...

Every check returns points, max, status and a human-readable detail, so the
optimizer knows exactly what to fix next.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import parsing, taxonomy

# ----------------------------------------------------------------------------
STRONG_VERBS = {
    "achieved", "acquired", "adapted", "addressed", "administered", "advanced",
    "advised", "advocated", "analyzed", "analysed", "architected", "audited",
    "automated", "benchmarked", "boosted", "broke", "built", "captured",
    "centralized", "centralised", "championed", "coached", "collaborated",
    "compiled", "completed", "conducted", "configured", "consolidated",
    "constructed", "converted", "coordinated", "created", "debugged",
    "decreased", "defined", "delivered", "deployed", "designed", "developed",
    "devised", "diagnosed", "directed", "documented", "drafted", "drove",
    "engineered", "enhanced", "ensured", "established", "evaluated",
    "executed", "expanded", "expedited", "facilitated", "finalized",
    "finalised", "fixed", "forecasted", "formulated", "founded", "generated",
    "guided", "headed", "identified", "implemented", "improved", "increased",
    "influenced", "initiated", "inspected", "installed", "instituted",
    "integrated", "interpreted", "introduced", "invented", "investigated",
    "launched", "led", "maintained", "managed", "marketed", "mentored",
    "migrated", "minimized", "minimised", "modeled", "modelled", "modernized",
    "modernised", "monitored", "negotiated", "operated", "optimized",
    "optimised", "orchestrated", "organized", "organised", "overhauled",
    "oversaw", "performed", "planned", "prepared", "presented",
    "prioritized", "prioritised", "produced", "programmed", "promoted",
    "proposed", "prototyped", "published", "raised", "rebuilt", "reconciled",
    "reduced", "refactored", "reengineered", "remediated", "rendered",
    "reorganized", "reorganised", "reported", "researched", "resolved",
    "restructured", "revamped", "reviewed", "scaled", "scheduled", "secured",
    "selected", "separated", "shaped", "shipped", "simplified", "solved",
    "spearheaded", "standardized", "standardised", "streamlined", "strengthened",
    "supervised", "supported", "surpassed", "sustained", "tested", "tracked",
    "trained", "tutored", "unified", "upgraded", "validated", "verified",
    "wrote", "identified", "reported", "ranked", "administered", "attended",
    "participated", "engaged", "enrolled", "completed", "published",
    # present-tense forms (current roles)
    "achieve", "administer", "advise", "analyze", "analyse", "architect",
    "audit", "automate", "build", "capture", "coach", "collaborate",
    "compile", "conduct", "configure", "consolidate", "construct", "convert",
    "coordinate", "create", "debug", "define", "deliver", "deploy", "design",
    "develop", "devise", "diagnose", "document", "draft", "engineer",
    "enhance", "ensure", "establish", "evaluate", "execute", "expand",
    "expedite", "facilitate", "finalize", "finalise", "fix", "forecast",
    "formulate", "generate", "guide", "head", "identify", "implement",
    "improve", "increase", "influence", "initiate", "inspect", "install",
    "institute", "integrate", "interpret", "introduce", "invent",
    "investigate", "launch", "lead", "maintain", "manage", "mentor",
    "migrate", "minimize", "minimise", "model", "modernize", "modernise",
    "monitor", "negotiate", "operate", "optimize", "optimise", "orchestrate",
    "organize", "organise", "overhaul", "oversee", "perform", "plan",
    "prepare", "present", "prioritize", "prioritise", "produce", "program",
    "promote", "propose", "prototype", "publish", "rebuild", "reconcile",
    "reduce", "refactor", "reengineer", "remediate", "render", "reorganize",
    "reorganise", "report", "research", "resolve", "restructure", "revamp",
    "review", "scale", "schedule", "secure", "select", "shape", "ship",
    "simplify", "solve", "spearhead", "standardize", "standardise",
    "streamline", "strengthen", "supervise", "support", "surpass", "sustain",
    "test", "track", "train", "unify", "upgrade", "validate", "verify",
    "write", "rank", "attend", "engage", "enroll", "enrol",
    "visualize", "visualise", "containerize", "containerise",
    "contributed", "contribute", "collaborated", "collaborate",
}

WEAK_PHRASES = {
    "responsible for managing": "managed",
    "responsible for maintaining": "maintained",
    "responsible for developing": "developed",
    "responsible for creating": "created",
    "responsible for monitoring": "monitored",
    "responsible for designing": "designed",
    "responsible for building": "built",
    "responsible for testing": "tested",
    "responsible for deploying": "deployed",
    "responsible for automating": "automated",
    "responsible for writing": "wrote",
    "responsible for leading": "led",
    "responsible for": "managed",
    "duties included": "delivered",
    "worked on": "contributed to",
    "worked with": "collaborated on",
    "helped with": "supported",
    "helped to": "supported",
    "assisted in": "supported",
    "assisted with": "supported",
    "participated in": "contributed to",
    "was involved in": "contributed to",
    "involved in": "contributed to",
    "was part of": "contributed to",
    "tasked with": "delivered",
    "familiar with": "experienced in",
    "in charge of": "managed",
    "took part in": "contributed to",
    "duties and responsibilities": "delivered",
}

CLICHES = [
    "team player", "hard worker", "hardworking individual", "go-getter",
    "think outside the box", "thinking outside the box", "people person",
    "results-driven professional", "self-starter", "detail-oriented team",
]

PRONOUN_RE = re.compile(r"\b(?:I|me|my|mine|we|our|ours|us)\b", re.I)


@dataclass
class Check:
    id: str
    category: str
    label: str
    points: float
    max: float
    detail: str = ""

    @property
    def status(self) -> str:
        if self.points >= self.max - 0.001:
            return "pass"
        if self.points <= 0.001:
            return "fail"
        return "partial"

    @property
    def hint(self) -> str:
        return f"{self.points:g}/{self.max:g}"


@dataclass
class ScoreResult:
    score: float
    checks: list = field(default_factory=list)
    coverage: dict = field(default_factory=dict)
    role: str = "Cloud Engineer"

    @property
    def grade(self) -> str:
        s = self.score
        if s >= 90:
            return "Excellent — ATS ready"
        if s >= 80:
            return "Good — a few fixes left"
        if s >= 65:
            return "Average — needs optimization"
        return "Weak — significant work needed"

    def by_category(self) -> dict:
        cats = {}
        for c in self.checks:
            cat = cats.setdefault(c.category, {"points": 0.0, "max": 0.0, "checks": []})
            cat["points"] += c.points
            cat["max"] += c.max
            cat["checks"].append(c)
        return cats

    def failed(self) -> list:
        return [c for c in self.checks if c.status != "pass"]

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "grade": self.grade,
            "role": self.role,
            "checks": [
                {
                    "id": c.id, "category": c.category, "label": c.label,
                    "points": round(c.points, 2), "max": c.max,
                    "status": c.status, "detail": c.detail,
                }
                for c in self.checks
            ],
            "categories": {
                k: {"points": round(v["points"], 2), "max": v["max"]}
                for k, v in self.by_category().items()
            },
            "coverage": {
                "coverage": round(self.coverage.get("coverage", 0), 4),
                "matched": self.coverage.get("matched", []),
                "missing_core": self.coverage.get("missing_core", []),
                "missing_secondary": self.coverage.get("missing_secondary", []),
                "missing_jd": self.coverage.get("missing_jd", []),
            },
        }


# ----------------------------------------------------------------------------
def score(resume_text: str, role: str = "Cloud Engineer", jd_text: str = "") -> ScoreResult:
    resume = parsing.parse_resume(resume_text)
    text = resume.body_text.lower()
    bullets = resume.all_bullets
    # Verb/quality checks target achievement bullets (experience/projects);
    # certification & education list items are facts, not verb statements.
    writable = [b for b in bullets
                if b.source in ("WORK EXPERIENCE", "PROJECTS")] if bullets else []
    n = len(writable)
    checks: list[Check] = []

    # ---- A. Contact information (10) --------------------------------------
    name = 2.0 if resume.name and re.match(r"[A-Za-z .]{3,60}$", resume.name) else 0.0
    checks.append(Check("contact_name", "Contact Information", "Full name at top", name, 2.0,
                       resume.name or "no name line found"))
    email = 3.0 if resume.email else 0.0
    checks.append(Check("contact_email", "Contact Information", "Email address", email, 3.0,
                       resume.email or "missing"))
    phone = 2.0 if resume.phone else 0.0
    checks.append(Check("contact_phone", "Contact Information", "Phone number", phone, 2.0,
                       resume.phone or "missing"))
    location = 1.5 if resume.location else 0.0
    checks.append(Check("contact_location", "Contact Information", "City / location", location, 1.5,
                       resume.location or "missing"))
    linkedin = 1.5 if resume.linkedin else 0.0
    checks.append(Check("contact_linkedin", "Contact Information", "LinkedIn URL", linkedin, 1.5,
                       resume.linkedin or "missing"))

    # ---- B. Required sections (12) -----------------------------------------
    def has_section(canon, min_chars=60):
        s = resume.section(canon)
        return s is not None and len(s.render()) >= min_chars

    sec_specs = [
        ("PROFESSIONAL SUMMARY", 2.0), ("TECHNICAL SKILLS", 3.0),
        ("WORK EXPERIENCE", 3.0), ("EDUCATION", 2.0),
        ("PROJECTS", 1.0), ("CERTIFICATIONS", 1.0),
    ]
    for canon, mx in sec_specs:
        pts = mx if has_section(canon) else 0.0
        checks.append(Check(f"section_{canon.split()[0].lower()}", "Required Sections",
                            f"'{canon.title()}' section present", pts, mx,
                            "present" if pts else "missing"))

    # ---- C. Keyword coverage (25) -------------------------------------------
    cov = taxonomy.keyword_coverage(text, role, jd_text)
    # Banded like commercial scanners: >=85% effective coverage earns full marks.
    kw_points = round(25.0 * min(1.0, cov["coverage"] / 0.85), 2)
    checks.append(Check(
        "keyword_coverage", "Keyword Coverage",
        f"Role keywords matched ({role})", kw_points, 25.0,
        f"{len(cov['matched'])} matched, {len(cov['missing_core'])} core missing"
        + (f", {len(cov['missing_jd'])} JD terms missing" if cov.get("jd_coverage") is not None else ""),
    ))

    # ---- D. Action verb openings (12) ---------------------------------------
    strong = [b for b in writable if b.text and _is_action_start(b.text)]
    frac = len(strong) / n if n else 0.0
    pts = 12.0 if frac >= 0.9 else round(12.0 * frac / 0.9, 2)
    weak_examples = [b.text.split()[0] for b in writable
                     if b.text and not _is_action_start(b.text)][:6]
    checks.append(Check(
        "action_verbs", "Action Verb Openings",
        "Experience bullets open with action verbs", pts, 12.0,
        f"{len(strong)}/{n} bullets strong" + (f" — weak starts: {', '.join(weak_examples)}" if weak_examples else ""),
    ))

    # ---- E. Quantified impact (13) ------------------------------------------
    entries = [e for s in resume.sections for e in s.entries]
    entries_with_metric = [e for e in entries if e.quantified]
    entry_cov = len(entries_with_metric) / len(entries) if entries else 1.0
    e_pts = 6.0 if entry_cov >= 0.6 else round(6.0 * entry_cov / 0.6, 2)
    quant_bullets = [b for b in writable if b.has_number]
    b_frac = len(quant_bullets) / n if n else 0.0
    b_pts = 7.0 if b_frac >= 0.4 else round(7.0 * b_frac / 0.4, 2)
    checks.append(Check(
        "quantified_entries", "Quantified Impact",
        "Roles/projects with measurable results", e_pts, 6.0,
        f"{len(entries_with_metric)}/{len(entries)} entries quantified",
    ))
    checks.append(Check(
        "quantified_bullets", "Quantified Impact",
        "Bullets contain numbers / metrics", b_pts, 7.0,
        f"{len(quant_bullets)}/{n} bullets quantified",
    ))

    # ---- F. Formatting & parseability (14) ---------------------------------
    raw_lines = [ln for ln in resume_text.splitlines() if ln.strip()]
    bullet_lines = [ln for ln in raw_lines if parsing.BULLET_RE.match(ln)]
    markers = {re.match(r"\s*([-*•▪◦●·o])\s", ln).group(1) for ln in bullet_lines} if bullet_lines else set()
    marker_pts = 2.5 if len(markers) <= 1 else (1.5 if len(markers) <= 2 else 0.5)
    checks.append(Check(
        "bullet_markers", "Formatting & Parseability",
        "Single consistent bullet marker", marker_pts, 2.5,
        f"markers used: {', '.join(sorted(markers)) if markers else 'none'}",
    ))

    date_styles = set()
    for d in re.finditer(parsing.DATE_RANGE_RE, resume_text):
        date_styles.add("full" if re.search(r"January|February", d.group(0)) else "abbr")
    date_pts = 2.5 if len(date_styles) <= 1 else 1.0
    checks.append(Check(
        "date_consistency", "Formatting & Parseability",
        "Consistent date format (Mon YYYY)", date_pts, 2.5,
        f"styles: {', '.join(date_styles) if date_styles else 'none found'}",
    ))

    unknown_headers = [s.name for s in resume.sections
                       if s.name not in set(parsing.SECTION_ALIASES.values())]
    header_pts = 1.5 if not unknown_headers else (0.5 if len(unknown_headers) <= 1 else 0.0)
    checks.append(Check(
        "standard_headers", "Formatting & Parseability",
        "Standard section headers", header_pts, 1.5,
        "; ".join(unknown_headers) or "all headers standard",
    ))

    word_count = len(resume_text.split())
    length_pts = 2.0 if 300 <= word_count <= 1000 else (1.0 if 200 <= word_count <= 1200 else 0.0)
    checks.append(Check(
        "resume_length", "Formatting & Parseability",
        "Healthy resume length (300–1000 words)", length_pts, 2.0,
        f"{word_count} words",
    ))

    # Tabs, box-drawing characters or column-grid spacing defeat parsers.
    artifact_lines = [
        ln for ln in raw_lines
        if "\t" in ln
        or re.search(r"[─│┌┐└┘├┤╔╗╚╝]", ln)
        or re.search(r"\S {4,}\S", ln)
    ]
    artifact_pts = 1.5 if not artifact_lines else max(0.0, 1.5 - 0.75 * len(artifact_lines))
    checks.append(Check(
        "no_artifacts", "Formatting & Parseability",
        "No tabs / grid / box-drawing artifacts", round(artifact_pts, 2), 1.5,
        f"{len(artifact_lines)} artifact lines",
    ))

    # Hard line-wraps (common after copy/paste from PDFs) split one bullet into
    # fragments; line-based ATS parsers can drop the tail pieces.
    wrapped = [
        ln for prev, ln in zip(raw_lines, raw_lines[1:])
        if parsing.BULLET_RE.match(prev)
        and not parsing.BULLET_RE.match(ln)
        and not parsing._norm_header(ln)
        and not parsing._is_entry_header(ln)
    ]
    wrapped_pts = 4.0 if not wrapped else max(0.0, 4.0 - 0.6 * len(wrapped))
    checks.append(Check(
        "no_wrapped_bullets", "Formatting & Parseability",
        "No hard-wrapped bullet fragments", round(wrapped_pts, 2), 4.0,
        f"{len(wrapped)} wrapped fragment lines",
    ))

    # ---- G. Writing quality (14) --------------------------------------------
    good_len = [b for b in writable if b.text and 12 <= b.words <= 38]
    len_frac = len(good_len) / n if n else 0.0
    len_pts = 4.0 if len_frac >= 0.85 else round(4.0 * len_frac / 0.85, 2)
    checks.append(Check(
        "bullet_length", "Writing Quality",
        "Bullets 12–38 words (focused)", len_pts, 4.0,
        f"{len(good_len)}/{n} bullets in range",
    ))

    pronoun_hits = sum(len(PRONOUN_RE.findall(b.text)) for b in writable)
    pron_pts = 3.0 if pronoun_hits == 0 else (1.5 if pronoun_hits <= 2 else 0.0)
    checks.append(Check(
        "no_pronouns", "Writing Quality",
        "No first-person pronouns in bullets", pron_pts, 3.0,
        f"{pronoun_hits} occurrences",
    ))

    weak_hits = []
    for b in writable:
        for phrase in WEAK_PHRASES:
            if phrase in b.text.lower():
                weak_hits.append(phrase)
                break
    weak_pts = 3.0 if not weak_hits else max(0.0, 3.0 - 0.6 * len(weak_hits))
    checks.append(Check(
        "no_weak_phrases", "Writing Quality",
        "No weak filler phrases", round(weak_pts, 2), 3.0,
        ", ".join(sorted(set(weak_hits))) or "clean",
    ))

    cliche_hits = [c for c in CLICHES if c in text]
    cliche_pts = 2.0 if not cliche_hits else max(0.0, 2.0 - 0.7 * len(cliche_hits))
    checks.append(Check(
        "no_cliches", "Writing Quality",
        "No cliché filler language", round(cliche_pts, 2), 2.0,
        ", ".join(cliche_hits) or "clean",
    ))

    starts_capital = [b for b in writable if b.text and b.text[0].isupper()]
    cap_frac = len(starts_capital) / n if n else 0.0
    cap_pts = 2.0 if cap_frac >= 0.95 else round(2.0 * cap_frac / 0.95, 2)
    checks.append(Check(
        "parallel_start", "Writing Quality",
        "Parallel, capitalized bullet starts", cap_pts, 2.0,
        f"{len(starts_capital)}/{n} bullets capitalized",
    ))

    total = min(100.0, sum(c.points for c in checks))
    return ScoreResult(score=round(total, 1), checks=checks, coverage=cov, role=role)


def _first_word(text: str) -> str:
    words = re.findall(r"[A-Za-z']+", text)
    return words[0].lower().replace("'", "") if words else ""


def _is_action_start(text: str) -> bool:
    """True when the first word is (an inflection of) a strong action verb."""
    w = _first_word(text)
    if not w:
        return False
    if w in STRONG_VERBS:
        return True
    # crude inflection strip: 'supports'->'support', 'automating'->'automat..e'
    for suffix, cut in (("s", 1), ("es", 2), ("ed", 2), ("d", 1), ("ing", 3)):
        if w.endswith(suffix) and len(w) - cut >= 4:
            stem = w[: len(w) - cut]
            if stem in STRONG_VERBS:
                return True
            if suffix == "ing" and stem + "e" in STRONG_VERBS:
                return True
    return False
