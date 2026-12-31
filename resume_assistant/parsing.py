"""Parse pasted resume text into a structured Resume object.

The parser is deliberately line based (ATS systems read resumes the same
way), joins bullet continuation lines, and keeps every fact in place —
nothing is invented, deleted or re-ordered beyond formatting.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Canonical section names -> aliases a resume may use.
SECTION_ALIASES = {
    "summary": "PROFESSIONAL SUMMARY",
    "objective": "PROFESSIONAL SUMMARY",
    "profile": "PROFESSIONAL SUMMARY",
    "professional summary": "PROFESSIONAL SUMMARY",
    "summary of qualifications": "PROFESSIONAL SUMMARY",
    "about me": "PROFESSIONAL SUMMARY",
    "skills": "TECHNICAL SKILLS",
    "technical skills": "TECHNICAL SKILLS",
    "core competencies": "TECHNICAL SKILLS",
    "competencies": "TECHNICAL SKILLS",
    "key skills": "TECHNICAL SKILLS",
    "technologies": "TECHNICAL SKILLS",
    "experience": "WORK EXPERIENCE",
    "work experience": "WORK EXPERIENCE",
    "professional experience": "WORK EXPERIENCE",
    "employment": "WORK EXPERIENCE",
    "employment history": "WORK EXPERIENCE",
    "work history": "WORK EXPERIENCE",
    "projects": "PROJECTS",
    "academic projects": "PROJECTS",
    "personal projects": "PROJECTS",
    "key projects": "PROJECTS",
    "education": "EDUCATION",
    "education and training": "EDUCATION",
    "academic background": "EDUCATION",
    "certifications": "CERTIFICATIONS",
    "certification": "CERTIFICATIONS",
    "licenses and certifications": "CERTIFICATIONS",
    "courses": "CERTIFICATIONS",
    "achievements": "ACHIEVEMENTS & LEADERSHIP",
    "achievements and leadership": "ACHIEVEMENTS & LEADERSHIP",
    "awards": "ACHIEVEMENTS & LEADERSHIP",
    "awards and honors": "ACHIEVEMENTS & LEADERSHIP",
    "leadership": "ACHIEVEMENTS & LEADERSHIP",
    "volunteer experience": "ACHIEVEMENTS & LEADERSHIP",
    "extracurricular": "ACHIEVEMENTS & LEADERSHIP",
    "publications": "ACHIEVEMENTS & LEADERSHIP",
    "languages": "ACHIEVEMENTS & LEADERSHIP",
    "interests": "ACHIEVEMENTS & LEADERSHIP",
    "additional information": "ACHIEVEMENTS & LEADERSHIP",
}

MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
MONTH_FULL = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DATE_RANGE_RE = re.compile(
    rf"(?:{MONTH}|{MONTH_FULL})\s+\d{{4}}\s*(?:-|–|to)\s*(?:(?:{MONTH}|{MONTH_FULL})\s+\d{{4}}|Present|present|CURRENT|current)|"
    rf"\d{{4}}\s*(?:-|–|to)\s*\d{{4}}"
)
BULLET_RE = re.compile(r"^\s*(?:[-*•▪◦●·o])\s+(.*)$")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3,5}\)?[\s-]?)\d{3}[\s-]?\d{3,4}")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/\S+", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/\S+", re.I)
PORTFOLIO_RE = re.compile(r"(?:https?://)?(?:www\.)?(?!linkedin|github)[\w.-]+\.(?:com|dev|io|in|me|tech)\b\S*", re.I)


@dataclass
class Bullet:
    text: str = ""
    source: str = ""      # canonical section the bullet lives in

    @property
    def words(self) -> int:
        return len(self.text.split())

    @property
    def has_number(self) -> bool:
        return bool(re.search(r"\d", self.text))


@dataclass
class Entry:
    """One experience/project/education block: header line + bullets."""
    header: str = ""
    bullets: list = field(default_factory=list)  # list[Bullet]

    @property
    def quantified(self) -> bool:
        return any(b.has_number for b in self.bullets)


@dataclass
class Section:
    name: str = ""                # canonical header, e.g. WORK EXPERIENCE
    lines: list = field(default_factory=list)   # non-bullet lines (raw)
    bullets: list = field(default_factory=list)  # list[Bullet] outside entries
    entries: list = field(default_factory=list)  # list[Entry]

    @property
    def all_bullets(self) -> list:
        out = list(self.bullets)
        for e in self.entries:
            out.extend(e.bullets)
        return out

    def render(self) -> str:
        parts = [self.name] if self.name else []
        parts.extend(self.lines)
        for e in self.entries:
            parts.append(e.header)
            parts.extend(f"- {b.text}" for b in e.bullets)
        parts.extend(f"- {b.text}" for b in self.bullets)
        return "\n".join(parts)


@dataclass
class Resume:
    name: str = ""
    contact_lines: list = field(default_factory=list)
    sections: list = field(default_factory=list)  # list[Section]
    raw_text: str = ""

    # ---- contact helpers -------------------------------------------------
    @property
    def email(self) -> str:
        m = EMAIL_RE.search(self.contact_text())
        return m.group(0) if m else ""

    @property
    def phone(self) -> str:
        # strip emails first so a shared line doesn't hide the number
        text = EMAIL_RE.sub(" ", self.contact_text())
        m = PHONE_RE.search(text)
        return m.group(0).strip() if m else ""

    @property
    def location(self) -> str:
        m = re.search(r"\b[A-Z][a-zA-Z .]+,\s*(?:[A-Z]{2}|[A-Z][a-z]+)\b", self.contact_text())
        return m.group(0) if m else ""

    @property
    def linkedin(self) -> str:
        m = LINKEDIN_RE.search(self.contact_text())
        return m.group(0) if m else ""

    @property
    def github(self) -> str:
        m = GITHUB_RE.search(self.contact_text())
        return m.group(0) if m else ""

    def contact_text(self) -> str:
        return " | ".join(self.contact_lines)

    # ---- section helpers -------------------------------------------------
    def section(self, canonical: str):
        for s in self.sections:
            if s.name == canonical:
                return s
        return None

    @property
    def all_bullets(self) -> list:
        out = []
        for s in self.sections:
            out.extend(s.all_bullets)
        return out

    @property
    def body_text(self) -> str:
        """Everything except the name/contact header."""
        parts = [s.render() for s in self.sections]
        return "\n\n".join(p for p in parts if p)

    def render(self) -> str:
        """Emit clean, ATS-friendly plain text."""
        head = self.name
        contact = " | ".join(self.contact_lines)
        if contact:
            head += "\n" + contact
        body = "\n\n".join(s.render() for s in self.sections)
        return (head + "\n\n" + body).strip() + "\n"

    # ---- facts guard -----------------------------------------------------
    def fact_set(self) -> set:
        """Emails, phones, URLs, dates, numbers and ALL-CAPS org names —
        used by the optimizer to guarantee no fact disappears."""
        text = self.raw_text
        facts = set()
        for rx in (EMAIL_RE, LINKEDIN_RE, GITHUB_RE, PHONE_RE):
            facts.update(m.group(0) for m in rx.finditer(text))
        facts.update(re.findall(r"\d+", text))
        facts.update(w for w in text.split() if w.isupper() and len(w) > 2)
        return facts


def _norm_header(line: str, known_only: bool = False) -> str:
    """Return canonical section name if the line is a section header.

    ``known_only=True`` is used while scanning the top-of-file header block:
    only recognized aliases (PROFESSIONAL SUMMARY, SKILLS, ...) close that
    block, so an ALL-CAPS person name is never mistaken for a section.
    """
    s = line.strip()
    if not s or len(s) > 60:
        return ""
    core = s.rstrip(":").strip()
    if not core or any(ch.isdigit() for ch in core):
        return ""
    letters = re.sub(r"[^A-Za-z& ]", "", core)
    if not letters or len(letters.split()) > 5:
        return ""
    key = core.lower().strip().rstrip(":").strip()
    if key in SECTION_ALIASES:
        return SECTION_ALIASES[key]
    if known_only:
        return ""
    if core.isupper():  # unknown but header-looking all-caps line
        return core
    return ""


def _is_entry_header(line: str) -> bool:
    """A line that names a role/degree: has a date range or '|' separators."""
    s = line.strip()
    if not s or len(s) > 150:
        return False
    if BULLET_RE.match(s):
        return False
    return bool(DATE_RANGE_RE.search(s)) or s.count("|") >= 1


def parse_resume(text: str) -> Resume:
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    resume = Resume(raw_text=text)

    # 1) header block (name + contacts) until the first KNOWN section header
    idx, first_header = 0, -1
    for i, ln in enumerate(lines):
        if i > 0 and _norm_header(ln, known_only=True):
            first_header = i
            break
    if first_header == -1:
        first_header = min(6, len(lines))

    head_lines = [ln.strip() for ln in lines[:first_header] if ln.strip()]
    if head_lines:
        # Name: first line without digits/@/URLs; the rest are contact lines.
        name_line = ""
        contact = []
        for ln in head_lines:
            if not name_line and not re.search(r"[\d@/]", ln) and len(ln) <= 60:
                name_line = ln
            else:
                contact.append(ln)
        resume.name = name_line
        resume.contact_lines = contact

    # 2) sections
    current: Section | None = None
    current_entry: Entry | None = None
    pending_bullet: Bullet | None = None

    def flush_bullet():
        nonlocal pending_bullet
        if pending_bullet is not None and current is not None:
            if current_entry is not None:
                current_entry.bullets.append(pending_bullet)
            else:
                current.bullets.append(pending_bullet)
        pending_bullet = None

    for ln in lines[first_header:]:
        if not ln.strip():
            flush_bullet()
            continue
        canon = _norm_header(ln)
        if canon:
            flush_bullet()
            current_entry = None
            if current is not None:
                resume.sections.append(current)
            current = Section(name=canon)
            continue
        if current is None:
            continue  # stray line before any header
        m = BULLET_RE.match(ln)
        if m:
            flush_bullet()
            pending_bullet = Bullet(text=m.group(1).strip(),
                                    source=current.name if current else "")
            continue
        if _is_entry_header(ln):
            flush_bullet()
            current_entry = Entry(header=ln.strip())
            current.entries.append(current_entry)
            continue
        # continuation line
        if pending_bullet is not None:
            pending_bullet.text = (pending_bullet.text + " " + ln.strip()).strip()
        elif current_entry is not None:
            current_entry.header = (current_entry.header + " " + ln.strip()).strip()
        else:
            current.lines.append(ln.strip())
    flush_bullet()
    if current is not None:
        resume.sections.append(current)
    return resume
