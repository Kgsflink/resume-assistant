"""Test suite — runs fully offline (rule engine, LLM disabled)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


def sample(name):
    with open(os.path.join(SAMPLES, name), encoding="utf-8") as fh:
        return fh.read()


KRISHNA = sample("input_resume.txt")
WEAK = sample("weak_resume.txt")


class ParsingTests(unittest.TestCase):
    def setUp(self):
        from resume_assistant import parsing
        self.parsing = parsing
        self.resume = parsing.parse_resume(KRISHNA)

    def test_contact_extracted(self):
        self.assertEqual(self.resume.name, "KRISHNA GOPAL SAHANI")
        self.assertIn("kgopalsahani8@gmail.com", self.resume.email)
        self.assertIn("7565861476", self.resume.phone)
        self.assertEqual(self.resume.location, "Agra, India")
        self.assertIn("linkedin.com", self.resume.linkedin)
        self.assertIn("github.com", self.resume.github)

    def test_sections_found(self):
        names = [s.name for s in self.resume.sections]
        for expected in ("PROFESSIONAL SUMMARY", "TECHNICAL SKILLS",
                         "WORK EXPERIENCE", "PROJECTS", "EDUCATION",
                         "CERTIFICATIONS", "ACHIEVEMENTS & LEADERSHIP"):
            self.assertIn(expected, names)
        # an all-caps name must never become a section
        self.assertNotIn("KRISHNA GOPAL SAHANI", names)

    def test_bullets_and_entries(self):
        bullets = self.resume.all_bullets
        self.assertGreater(len(bullets), 20)
        exp = self.resume.section("WORK EXPERIENCE")
        self.assertEqual(len(exp.entries), 3)

    def test_render_roundtrip_keeps_facts(self):
        from resume_assistant import parsing as p
        rendered = self.resume.render()
        again = p.parse_resume(rendered)
        self.assertEqual(again.email, self.resume.email)
        self.assertEqual(again.phone, self.resume.phone)


class ScoringTests(unittest.TestCase):
    def test_bounds_and_categories(self):
        from resume_assistant import scoring
        res = scoring.score(KRISHNA, "Cloud Engineer")
        self.assertTrue(0 <= res.score <= 100)
        cats = res.by_category()
        self.assertAlmostEqual(sum(v["max"] for v in cats.values()), 100.0)
        self.assertTrue(all(v["points"] <= v["max"] + 1e-6 for v in cats.values()))

    def test_weak_resume_scores_lower_than_strong(self):
        from resume_assistant import scoring
        weak = scoring.score(WEAK, "Cloud Engineer").score
        strong = scoring.score(KRISHNA, "Cloud Engineer").score
        self.assertLess(weak, strong)

    def test_jd_keywords_reduce_coverage_when_missing(self):
        from resume_assistant import scoring
        jd = "We need kubernetes, istio, service mesh, gitops and argocd experts."
        with_jd = scoring.score(KRISHNA, "Cloud Engineer", jd)
        self.assertTrue(any(k in " ".join(with_jd.coverage["missing_jd"])
                            for k in ("kubernetes", "istio", "argocd")))

    def test_unknown_role_uses_generic_pool(self):
        from resume_assistant import scoring
        res = scoring.score(KRISHNA, "Chef")
        self.assertTrue(0 <= res.score <= 100)


class FixTests(unittest.TestCase):
    def test_action_start_rewrites(self):
        from resume_assistant import fixes, parsing
        mini = """Sam Demo
sam@example.com | Delhi, India

WORK EXPERIENCE
Dev | ACME | Jan 2020 - Present
- Application supports 500 users with JWT auth and logging
- Consistently ranked among top contributors delivering fixes
"""
        resume = parsing.parse_resume(mini)
        changed, notes = fixes.fix_action_starts(resume)
        self.assertTrue(changed)
        text = resume.render()
        self.assertNotIn("Application supports", text)   # noun subject dropped
        self.assertIn("Supports 500 users", text)
        self.assertIn("Ranked consistently among", text)  # adverb fronted

    def test_weak_phrase_grammar_preserved(self):
        from resume_assistant import fixes, parsing
        resume = parsing.parse_resume(WEAK)
        fixes.fix_weak_phrases(resume)
        text = resume.render()
        self.assertNotIn("responsible for", text.lower())
        self.assertNotIn("managed managing", text.lower())  # grammar intact

    def test_pronouns_removed(self):
        from resume_assistant import fixes, parsing
        resume = parsing.parse_resume(WEAK)
        fixes.fix_pronouns(resume)
        bullets = [b.text for b in fixes.writable_bullets(resume)]
        self.assertFalse(any(" I " in f" {b} " for b in bullets))

    def test_cliche_sentence_removal(self):
        from resume_assistant import fixes, parsing
        resume = parsing.parse_resume(WEAK)
        changed, _ = fixes.fix_cliches(resume)
        self.assertTrue(changed)
        self.assertNotIn("team player", resume.render().lower())

    def test_no_facts_are_invented_or_lost(self):
        from resume_assistant import optimizer, parsing
        run = optimizer.optimize(WEAK, role="Cloud Engineer", target=95, engine="rule")
        original_facts = optimizer._critical_facts(WEAK)
        final_facts = optimizer._critical_facts(run["optimized_text"])
        self.assertTrue(original_facts <= final_facts,
                        f"lost facts: {original_facts - final_facts}")

    def test_employers_survive(self):
        from resume_assistant import optimizer
        run = optimizer.optimize(WEAK, role="Cloud Engineer", target=95, engine="rule")
        out = run["optimized_text"]
        for org in ("FinServe Cloud Labs", "TechNova Systems", "JNTU Hyderabad"):
            self.assertIn(org, out)


class OptimizerTests(unittest.TestCase):
    def test_weak_resume_reaches_target(self):
        from resume_assistant import optimizer
        run = optimizer.optimize(WEAK, role="Cloud Engineer", target=95, engine="rule")
        self.assertGreaterEqual(run["final_score"], 95)
        self.assertEqual(run["status"], "target-reached")
        self.assertGreater(run["iterations"], 1)
        self.assertLess(run["initial_score"], 90)
        self.assertGreater(run["final_score"], run["initial_score"])

    def test_strong_resume_reaches_target(self):
        from resume_assistant import optimizer
        run = optimizer.optimize(KRISHNA, role="Cloud Engineer", target=95, engine="rule")
        self.assertGreaterEqual(run["final_score"], 95)

    def test_history_is_monotonic(self):
        from resume_assistant import optimizer
        run = optimizer.optimize(WEAK, role="Cloud Engineer", target=95, engine="rule")
        for a, b in zip(run["history"], run["history"][1:]):
            self.assertGreaterEqual(b, a)

    def test_change_log_documented(self):
        from resume_assistant import optimizer
        run = optimizer.optimize(WEAK, role="Cloud Engineer", target=95, engine="rule")
        self.assertTrue(run["change_log"])
        self.assertTrue(all(c["notes"] for c in run["change_log"]))

    def test_llm_not_required(self):
        from resume_assistant import llm
        with mock.patch.dict(os.environ, {"LLM_ENABLED": "0"}):
            self.assertFalse(llm.is_available())


class ReportTests(unittest.TestCase):
    def test_markdown_and_html_reports(self):
        from resume_assistant import optimizer, report
        run = optimizer.optimize(WEAK, role="Cloud Engineer", target=95, engine="rule")
        md = report.markdown_report(run)
        html = report.html_report(run)
        self.assertIn("ATS Optimization Report", md)
        self.assertIn(f"{run['final_score']}", md)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("ATS Optimization Report", html)
        self.assertIn(f"{run['final_score']}", html)


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import create_app
        cls.app = create_app()
        cls.app.config["TESTING"] = True
        cls.client = cls.app.test_client()

    def test_healthz(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["ok"])

    def test_index_page(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Resume Assistant", r.data)

    def test_analyze_endpoint(self):
        r = self.client.post("/api/analyze", json={
            "resume_text": WEAK, "role": "Cloud Engineer"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("score", r.get_json())

    def test_optimize_job_flow(self):
        import time
        r = self.client.post("/api/optimize", json={
            "resume_text": WEAK, "role": "Cloud Engineer",
            "target": 95, "engine": "rule"})
        self.assertEqual(r.status_code, 200)
        jid = r.get_json()["job_id"]
        for _ in range(200):
            data = self.client.get(f"/api/job/{jid}").get_json()
            if data["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        self.assertEqual(data["status"], "done")
        self.assertGreaterEqual(data["result"]["final_score"], 95)
        self.assertGreater(len(data["events"]), 2)

    def test_download_endpoints(self):
        import time
        r = self.client.post("/api/optimize", json={
            "resume_text": WEAK, "role": "Cloud Engineer",
            "target": 95, "engine": "rule"})
        jid = r.get_json()["job_id"]
        for _ in range(200):
            data = self.client.get(f"/api/job/{jid}").get_json()
            if data["status"] in ("done", "error"):
                break
            time.sleep(0.05)
        for fmt in ("resume", "report-md", "report-html"):
            r = self.client.get(f"/api/job/{jid}/download/{fmt}")
            self.assertEqual(r.status_code, 200)
            self.assertGreater(len(r.data), 100)

    def test_upload_txt(self):
        from io import BytesIO
        r = self.client.post("/api/upload", data={
            "file": (BytesIO(WEAK.encode()), "weak.txt")})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Alex Johnson", r.get_json()["text"])

    def test_rejects_too_short_resume(self):
        r = self.client.post("/api/optimize", json={"resume_text": "hi"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/analyze", json={"resume_text": ""})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
