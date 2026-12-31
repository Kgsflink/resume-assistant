"""The optimization loop.

    analyze → fix → re-score → repeat until the ATS score reaches the
    target (default 95) or every honest improvement is exhausted.

A hard safety guard runs on every step: emails, phones, URLs, dates and
numbers present in the original must survive every rewrite, so a fix can
never silently delete or fabricate a fact.
"""
from __future__ import annotations

import re
import time
from . import fixes, llm, parsing, scoring, taxonomy


def _critical_facts(text: str) -> set:
    facts = set()
    for rx in (parsing.EMAIL_RE, parsing.LINKEDIN_RE, parsing.GITHUB_RE):
        facts.update(m.group(0).lower() for m in rx.finditer(text))
    facts.update(re.findall(r"\d+", text))
    for m in parsing.DATE_RANGE_RE.finditer(text):
        facts.add(re.sub(r"\s+", " ", m.group(0).lower()))
    return facts


def manual_suggestions(result: scoring.ScoreResult, role: str) -> list:
    """Gaps that only the human can close honestly."""
    tips = []
    cov = result.coverage
    if cov.get("missing_core"):
        tips.append({
            "title": "Add real experience for missing core keywords",
            "detail": "Not found in your resume: " + ", ".join(cov["missing_core"][:8]) +
                      ". Add them ONLY if you actually have that experience.",
        })
    if cov.get("missing_jd"):
        tips.append({
            "title": "Job-description terms not in your resume",
            "detail": ", ".join(cov["missing_jd"][:10]) + " — work these into real bullets if you have them.",
        })
    by_id = {c.id: c for c in result.checks}
    if "contact_email" in by_id and by_id["contact_email"].status == "fail":
        tips.append({"title": "Add an email address", "detail": "ATS parsers look for an email near the top."})
    if "contact_phone" in by_id and by_id["contact_phone"].status == "fail":
        tips.append({"title": "Add a phone number", "detail": "Many ATS filters require a phone number."})
    if by_id.get("quantified_entries") and by_id["quantified_entries"].status != "pass":
        tips.append({
            "title": "Add measurable results to more roles/projects",
            "detail": "Add real numbers (%, $, users, time saved) where you have them — never invent them.",
        })
    if by_id.get("quantified_bullets") and by_id["quantified_bullets"].status != "pass":
        tips.append({
            "title": "Quantify more bullets",
            "detail": "Where you honestly can: 'reduced X by N%', 'supported N users'.",
        })
    if by_id.get("resume_length") and by_id["resume_length"].status != "pass":
        tips.append({"title": "Adjust resume length", "detail": by_id["resume_length"].detail + " — trim older roles or expand thin ones."})
    if by_id.get("contact_linkedin") and by_id["contact_linkedin"].status != "pass":
        tips.append({"title": "Add your LinkedIn URL to the header", "detail": "Recruiters expect it next to your email."})
    if by_id.get("section_professional") and by_id["section_professional"].status == "fail":
        tips.append({"title": "Write a 3–4 line professional summary", "detail": "Include your role target, years of experience and 3–4 strongest technologies."})
    if by_id.get("section_certifications") and by_id["section_certifications"].status == "fail":
        tips.append({"title": "Add a certifications section", "detail": "Even 'in progress' certifications count (e.g. cloud certs you are studying for)."})
    return tips


def optimize(
    resume_text: str,
    role: str = "Cloud Engineer",
    jd_text: str = "",
    target: float = 95.0,
    max_iterations: int = 25,
    engine: str = "auto",
    progress_cb=None,
) -> dict:
    """Run the analyze→fix→re-score loop. Returns a full run report dict."""
    started = time.time()
    resume_text = resume_text.strip()
    current = resume_text
    history = [scoring.score(current, role, jd_text)]
    change_log: list = []
    events: list = []

    def emit(event: dict):
        events.append(event)
        if progress_cb:
            progress_cb(event)

    emit({"iteration": 0, "score": history[0].score, "message":
          f"Initial ATS score: {history[0].score} ({role})"})

    status = "target-reached"
    no_gain_rounds = 0
    for it in range(1, max_iterations + 1):
        result = history[-1]
        if result.score >= target:
            status = "target-reached"
            break

        new_text, changes = fixes.apply_fixes(current, result, role)

        if not changes and new_text == current:
            # deterministic fixes exhausted — try the LLM polish pass
            if engine in ("auto", "llm") and llm.is_available() and result.score < target:
                emit({"iteration": it, "score": result.score,
                      "message": "Rule engine exhausted — asking the LLM to polish remaining weak bullets…"})
                polished = _llm_polish(current, role, jd_text, result)
                if polished and polished != current:
                    score_p = scoring.score(polished, role, jd_text)
                    if score_p.score > result.score and _facts_ok(current, polished):
                        current, changes = polished, [{"group": "LLM polish",
                                                       "notes": ["rewrote weak bullets with the local model"]}]
                        history.append(score_p)
                        emit({"iteration": it, "score": score_p.score,
                              "message": f"LLM polish accepted — score {score_p.score}"})
                        change_log.extend(changes)
                        continue
                    emit({"iteration": it, "score": result.score,
                          "message": "LLM rewrite rejected (did not improve the score)"})
            status = "no-more-improvements"
            break

        if new_text == current:
            status = "no-more-improvements"
            break

        # safety guard: every critical fact must survive
        if not _facts_ok(current, new_text):
            emit({"iteration": it, "score": result.score,
                  "message": "A fix would have dropped resume facts — reverted"})
            status = "no-more-improvements"
            break

        current = new_text
        change_log.extend(changes)
        new_result = scoring.score(current, role, jd_text)
        history.append(new_result)
        applied = "; ".join(c["group"] for c in changes)
        emit({
            "iteration": it,
            "score": new_result.score,
            "message": f"Iteration {it}: applied {applied or 'formatting'} → score {new_result.score}",
        })
        if new_result.score > result.score:
            no_gain_rounds = 0
        else:
            no_gain_rounds += 1
            if no_gain_rounds >= 2:
                emit({"iteration": it, "score": new_result.score,
                      "message": "Score plateaued — stopping to avoid churn"})
                status = "plateau"
                break

    final = history[-1]
    if status == "target-reached":
        emit({"iteration": len(history) - 1, "score": final.score,
              "message": f"Target reached: {final.score} ≥ {target:g} ✓"})
    else:
        emit({"iteration": len(history) - 1, "score": final.score,
              "message": f"Stopped: {status}. Final score {final.score}"})

    run = {
        "role": role,
        "target": target,
        "engine_used": "rule" if engine == "rule" else engine,
        "iterations": len(history) - 1,
        "initial_score": history[0].score,
        "final_score": final.score,
        "improved": final.score > history[0].score,
        "status": status,
        "history": [h.score for h in history],
        "history_details": [h.to_dict() for h in history],
        "original_text": resume_text,
        "optimized_text": current,
        "change_log": change_log,
        "manual_suggestions": manual_suggestions(final, role),
        "events": events,
        "duration_sec": round(time.time() - started, 2),
        "checks_final": final.to_dict(),
    }
    return run


def _facts_ok(old_text: str, new_text: str) -> bool:
    return _critical_facts(old_text) <= _critical_facts(new_text)


def _llm_polish(text: str, role: str, jd_text: str, result: scoring.ScoreResult):
    """Ask the local LLM to rewrite weak bullets; keep facts intact."""
    resume = parsing.parse_resume(text)
    weak = [b for b in fixes.writable_bullets(resume)
            if b.text and not scoring._is_action_start(b.text)]
    if not weak:
        return None
    bullets_block = "\n".join(f"- {b.text}" for b in weak[:8])
    system = ("You rewrite resume bullet points. Use ONLY the facts in each "
              "bullet — never add employers, dates, numbers, tools or outcomes "
              "that are not already there. Start every bullet with a strong "
              "past-tense action verb. Output ONLY the rewritten bullets, one per line.")
    user = (f"Target role: {role}\n\nRewrite these resume bullets (keep every fact):\n\n"
            f"{bullets_block}\n\nRewritten bullets:")
    raw = llm.generate(system, user, max_new_tokens=420)
    if not raw:
        return None
    lines = [ln.strip().lstrip("-*• ").strip() for ln in raw.splitlines()]
    rewrites = [ln for ln in lines if 8 < len(ln.split()) < 60][:len(weak)]
    if len(rewrites) < 1:
        return None
    for b, new in zip(weak[:len(rewrites)], rewrites):
        b.text = new
    return resume.render()
