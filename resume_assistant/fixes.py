"""Deterministic, fact-preserving resume rewriting engine.

Every fix only reformats or rephrases facts that are ALREADY in the resume.
Nothing is invented: no new employers, dates, numbers or skills. When a gap
can only be closed by the human (missing phone, missing real experience with
a tool), the optimizer surfaces it as a manual suggestion instead.
"""
from __future__ import annotations

import re

from . import parsing, scoring, taxonomy

WRITABLE = ("WORK EXPERIENCE", "PROJECTS")

ADVERBS = {
    "consistently", "actively", "successfully", "regularly", "routinely",
    "continuously", "frequently", "often", "annually", "daily",
}

MONTH_ABBR = {
    "January": "Jan", "February": "Feb", "March": "Mar", "April": "Apr",
    "May": "May", "June": "Jun", "July": "Jul", "August": "Aug",
    "September": "Sep", "October": "Oct", "November": "Nov", "December": "Dec",
    "Sept": "Sep",
}


def writable_bullets(resume: parsing.Resume) -> list:
    return [b for s in resume.sections if s.name in WRITABLE for b in s.all_bullets]


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _apply_case(template: str, replacement: str) -> str:
    if template[:1].isupper():
        return _cap(replacement)
    return replacement


# ---------------------------------------------------------------------------
# Fix groups. Each returns (changed, notes) and mutates the parsed resume.
# ---------------------------------------------------------------------------

def fix_normalize(resume: parsing.Resume) -> tuple:
    """Re-render the resume: joins wrapped fragments, unifies bullet markers,
    canonicalizes section headers. THE fix for PDF copy-paste damage."""
    notes = []
    raw = resume.raw_text
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    markers = set()
    for ln in lines:
        m = parsing.BULLET_RE.match(ln)
        if m:
            markers.add(re.match(r"\s*(\S)", ln).group(1))
    if markers - {"-"}:
        notes.append("unified bullet markers to a single '-' style")
    wrapped = []
    for prev, ln in zip(lines, lines[1:]):
        if (parsing.BULLET_RE.match(prev) and not parsing.BULLET_RE.match(ln)
                and not parsing._norm_header(ln) and not parsing._is_entry_header(ln)):
            wrapped.append(ln)
    if wrapped:
        notes.append(f"joined {len(wrapped)} hard-wrapped bullet fragments (PDF paste damage)")
    unknown = [s.name for s in resume.sections
               if s.name not in set(parsing.SECTION_ALIASES.values())]
    if unknown:
        notes.append(f"canonicalized headers ({', '.join(unknown[:3])})")
    if "\t" in raw:
        notes.append("removed tab characters")
    return bool(notes), notes


def fix_action_starts(resume: parsing.Resume) -> tuple:
    """Rewrite weak bullet openings into action-verb-first form."""
    notes = []
    for b in writable_bullets(resume):
        if not b.text:
            continue
        words = b.text.split()
        if not words:
            continue
        first = re.sub(r"[^a-z]", "", words[0].lower())
        if scoring._is_action_start(b.text):
            continue
        original = b.text
        # 1) adverb fronting: "Consistently ranked among ..." -> "Ranked consistently among ..."
        if first in ADVERBS and len(words) > 1 and scoring._is_action_start(" ".join(words[1:2])):
            verb, rest = words[1], words[2:]
            b.text = _cap(f"{verb} {first} {' '.join(rest)}".strip())
        else:
            # 2) leading noun subject: "Application supports 500+ users" -> "Supports 500+ users"
            second = re.sub(r"[^a-z]", "", words[1].lower()) if len(words) > 1 else ""
            if second and scoring._is_action_start(words[1]) and not first in ADVERBS:
                b.text = _cap(" ".join(words[1:]))
        if b.text != original:
            notes.append(f'"{original.split(".")[0][:48]}…" → "{b.text.split(".")[0][:48]}…"')
    return bool(notes), notes


def fix_weak_phrases(resume: parsing.Resume) -> tuple:
    """'Responsible for' → 'Managed', 'assisted in' → 'Supported', ...

    Longer patterns win over shorter ones ("responsible for managing"
    before "responsible for") so grammar stays intact. Leading 'I was/is'
    prefixes are stripped first for the same reason.
    """
    notes = []
    ordered = sorted(scoring.WEAK_PHRASES.items(), key=lambda kv: -len(kv[0]))
    for b in writable_bullets(resume):
        hit = None
        for phrase, strong in ordered:
            m = re.compile(re.escape(phrase), re.I).search(b.text)
            if m:
                hit = (m, phrase, strong)
                break
        if hit is None:
            continue
        m, phrase, strong = hit
        t = b.text
        t = re.sub(r"^I\s+(?:was|am|is)\s+(?=[A-Za-z])", "", t)
        t = re.sub(r"^I\s+(?=[A-Za-z])", "", t)
        repl = _apply_case(m.group(0), strong)
        t = re.compile(re.escape(phrase), re.I).sub(repl, t, count=1).strip()
        b.text = t
        notes.append(f'replaced "{m.group(0)}" with "{repl}"')
    return bool(notes), notes


def fix_pronouns(resume: parsing.Resume) -> tuple:
    """Strip first-person pronouns from bullets (ATS convention)."""
    notes = []
    for b in writable_bullets(resume):
        original = b.text
        t = b.text
        t = re.sub(r"^I\s+was\s+(?=[A-Za-z])", "", t)
        t = re.sub(r"^I\s+(?=[A-Za-z])", "", t)
        t = re.sub(r"\s+I\s+", " ", t)
        t = re.sub(r"\b[Mm]y\b", "the", t)
        t = re.sub(r"\b[Oo]ur\b", "the", t)
        t = re.sub(r"\s+[Mm]e\b", "", t)
        t = re.sub(r"\s{2,}", " ", t).strip()
        b.text = t
        if b.text != original:
            notes.append(f'removed first-person pronoun from "{b.text[:40]}…"')
    return bool(notes), notes


def fix_cliches(resume: parsing.Resume) -> tuple:
    """Remove cliché filler. In section lines the whole sentence goes, so
    grammar survives; in bullets only the phrase is stripped."""
    notes = []
    for b in writable_bullets(resume):
        if any(c in b.text.lower() for c in scoring.CLICHES):
            original = b.text
            for phrase in scoring.CLICHES:
                b.text = re.sub(re.escape(phrase), "", b.text, flags=re.I)
            b.text = re.sub(r"\s*(,|\.)\s*", lambda m: m.group(0).strip(), b.text)
            b.text = re.sub(r"\s{2,}", " ", b.text).strip(" ,;.")
            if b.text != original:
                notes.append(f"removed cliché filler from a bullet")
    for s in resume.sections:
        for i, ln in enumerate(s.lines):
            if ln and any(c in ln.lower() for c in scoring.CLICHES):
                sentences = [sent for sent in re.split(r"(?<=[.!?])\s+", ln)
                             if not any(c in sent.lower() for c in scoring.CLICHES)]
                new_ln = " ".join(sentences).strip()
                if new_ln != ln.strip():
                    s.lines[i] = new_ln
                    notes.append(f"removed a cliché sentence from {s.name}")
    return bool(notes), notes


def fix_bullet_length(resume: parsing.Resume) -> tuple:
    """Split >38-word bullets at sentence boundaries; merge stubs <8 words."""
    notes = []
    for s in resume.sections:
        if s.name not in WRITABLE:
            continue
        for e in s.entries:
            out = []
            for b in e.bullets:
                if b.words > 38 and "; " in b.text:
                    head, tail = b.text.split("; ", 1)
                    out.append(parsing.Bullet(_cap(head.strip()), b.source))
                    out.append(parsing.Bullet(_cap(tail.strip()), b.source))
                    notes.append(f'split a {b.words}-word bullet at ";" boundary')
                elif b.words > 38 and ". " in b.text:
                    head, tail = b.text.split(". ", 1)
                    out.append(parsing.Bullet(_cap(head.strip()) + ".", b.source))
                    out.append(parsing.Bullet(_cap(tail.strip()), b.source))
                    notes.append(f'split a {b.words}-word bullet at sentence boundary')
                else:
                    out.append(b)
            merged = []
            for b in out:
                if merged and (b.words < 12 and merged[-1].words + b.words <= 38):
                    merged[-1].text = (merged[-1].text.rstrip(".") + "; " +
                                       b.text[0].lower() + b.text[1:])
                    notes.append("merged a stub bullet into the previous one")
                else:
                    merged.append(b)
            e.bullets = merged
    return bool(notes), notes


def fix_dates(resume: parsing.Resume) -> tuple:
    """Normalize month names to 3-letter form and dashes in ranges."""
    notes = []
    def _norm_line(ln: str) -> str:
        new = ln
        for full, abbr in MONTH_ABBR.items():
            new = re.sub(rf"\b{full}\b", abbr, new)
        new = re.sub(r"\s+[–—]\s+|\s+to\s+(?=\w+ ?\d{4}|Present)", " - ", new, flags=re.I)
        return new
    for s in resume.sections:
        for e in s.entries:
            new = _norm_line(e.header)
            if new != e.header:
                notes.append(f"normalized dates in '{e.header[:40]}…'")
                e.header = new
    return bool(notes), notes


def fix_capitalization(resume: parsing.Resume) -> tuple:
    notes = []
    for b in writable_bullets(resume):
        if b.text and b.text[0].islower():
            b.text = _cap(b.text)
            notes.append("capitalized a bullet opening")
    return bool(notes), notes


def fix_core_competencies(resume: parsing.Resume, role: str) -> tuple:
    """Add a 'Core Competencies' line to TECHNICAL SKILLS using ONLY keywords
    that already appear somewhere in the resume (frequency/density boost)."""
    notes = []
    skills = resume.section("TECHNICAL SKILLS")
    if skills is None:
        return False, notes
    body = resume.body_text.lower()
    if "core competencies" in body:
        return False, notes
    core, _secondary = taxonomy.role_keywords(role)
    present = [k for k in core if k in body]
    if len(present) < 5:
        return False, notes
    pretty = ", ".join(_kw_pretty(k, body) for k in present[:24])
    skills.lines.insert(0, f"Core Competencies: {pretty}")
    notes.append(f"added a Core Competencies line with {min(len(present), 24)} "
                 f"role keywords already present in the resume")
    return True, notes


_KW_DISPLAY = {
    "ci/cd": "CI/CD", "aws": "AWS", "ec2": "EC2", "s3": "S3", "iam": "IAM",
    "vpc": "VPC", "sql": "SQL", "json": "JSON", "yaml": "YAML",
    "rest api": "REST APIs", "iac": "IaC", "api": "API", "devops": "DevOps",
    "sre": "SRE", "elk": "ELK", "ci": "CI", "cd": "CD",
    "github actions": "GitHub Actions", "route53": "Route53", "rds": "RDS",
    "elb": "ELB", "ecr": "ECR", "eks": "EKS", "ecs": "ECS",
    "cloudwatch": "CloudWatch", "lambda": "Lambda", "terraform": "Terraform",
    "docker": "Docker", "jenkins": "Jenkins", "python": "Python",
    "bash": "Bash", "linux": "Linux", "git": "Git", "nginx": "Nginx",
    "javascript": "JavaScript", "postgresql": "PostgreSQL",
    "mongodb": "MongoDB", "dynamodb": "DynamoDB", "redis": "Redis",
}


def _kw_pretty(kw: str, body: str) -> str:
    if kw in _KW_DISPLAY:
        return _KW_DISPLAY[kw]
    # find the original casing in the document when possible
    m = re.search(re.escape(kw.replace(" ", r"\s+")), body, re.I)
    if m and any(ch.isupper() for ch in m.group(0)):
        return m.group(0)
    return kw.title()


# ---------------------------------------------------------------------------
def _combine(*fix_fns):
    """Run several fix functions over one Resume and merge their notes."""
    def runner(resume):
        changed, notes = False, []
        for fx in fix_fns:
            c, n = fx(resume)
            changed = changed or c
            notes.extend(n)
        return changed, notes
    return runner


FIX_GROUPS = [
    ("formatting", ["no_wrapped_bullets", "bullet_markers", "standard_headers",
                    "no_artifacts", "date_consistency"],
     _combine(fix_normalize, fix_dates)),
    ("action-verb rewrites", ["action_verbs", "parallel_start"],
     _combine(fix_action_starts, fix_capitalization)),
    ("weak-phrase rewrites", ["no_weak_phrases"], fix_weak_phrases),
    ("pronoun cleanup", ["no_pronouns"], fix_pronouns),
    ("cliché cleanup", ["no_cliches"], fix_cliches),
    ("bullet sizing", ["bullet_length"], fix_bullet_length),
    ("keyword density", ["keyword_coverage"], None),  # role-aware, special-cased
]


def apply_fixes(resume_text: str, result: scoring.ScoreResult, role: str) -> tuple:
    """Apply the highest-impact fix group that can actually improve something.

    Groups are tried in order of points lost (most first) until one produces
    a real change. Returns (new_text, changes); new_text == resume_text when
    nothing could be improved.
    """
    resume = parsing.parse_resume(resume_text)
    failed = {c.id: c for c in result.failed()}

    def lost(ids):
        return sum(failed[i].max - failed[i].points for i in ids if i in failed)

    ranked = sorted(
        ((name, ids, fn) for name, ids, fn in FIX_GROUPS if lost(ids) > 0.01),
        key=lambda g: lost(g[1]), reverse=True)

    # normalization happens implicitly on every re-render; report it when real
    _n1, normalize_notes = fix_normalize(resume)

    changes = []
    for name, _ids, fn in ranked:
        if name == "keyword density":
            changed, notes = fix_core_competencies(resume, role)
        else:
            changed, notes = fn(resume)
        if changed:
            changes.append({"group": name, "notes": notes})
            if normalize_notes and name != "formatting":
                changes.append({"group": "formatting (bundled)",
                                "notes": normalize_notes})
            break

    if not changes:
        changed, notes = fix_normalize(resume)
        if not changed:
            n1, note1 = fix_dates(resume)
            changed, notes = n1, note1
        if changed:
            changes.append({"group": "formatting", "notes": notes})
        else:
            return resume_text, []

    new_text = resume.render()
    if new_text.strip() == resume_text.strip():
        return resume_text, []
    return new_text, changes


def _needs_normalize(resume: parsing.Resume) -> bool:
    return resume.render().strip() != resume.raw_text.strip()
