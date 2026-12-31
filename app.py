"""Resume Assistant Pro — web app.

Paste (or upload) a resume, pick a target role, and watch the optimizer
loop improve the ATS score live until it crosses your target.

    python app.py          # http://127.0.0.1:5000

Background jobs run in a worker thread; the UI polls /api/job/<id> for the
iteration stream. No database — jobs live in memory and are pruned.
"""
from __future__ import annotations

import io
import os
import threading
import time
import uuid

from flask import (Flask, jsonify, render_template, request, send_file)

from resume_assistant import llm, optimizer, report, scoring, taxonomy

MAX_TEXT = 40_000
JOB_TTL = 3600  # prune finished jobs after an hour

_jobs: dict = {}
_jobs_lock = threading.Lock()


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    # ---- pages ------------------------------------------------------------
    @app.get("/")
    def index():
        return render_template("index.html", roles=taxonomy.available_roles())

    @app.get("/healthz")
    def healthz():
        s = llm.status()
        return jsonify(ok=True, version="2.0.0", roles=taxonomy.available_roles(),
                       llm=s)

    # ---- upload -----------------------------------------------------------
    @app.post("/api/upload")
    def upload():
        f = request.files.get("file")
        if f is None:
            return jsonify(error="no file field"), 400
        name = (f.filename or "").lower()
        try:
            if name.endswith(".pdf"):
                from pypdf import PdfReader
                reader = PdfReader(io.BytesIO(f.read()))
                text = "\n".join((page.extract_text() or "") for page in reader.pages)
            elif name.endswith((".txt", ".md", "")):
                text = f.read().decode("utf-8", "replace")
            else:
                return jsonify(error="supported types: .txt, .md, .pdf"), 400
        except Exception as exc:
            return jsonify(error=f"could not read file: {exc}"), 400
        text = text.strip()
        if not text or len(text) < 80:
            return jsonify(error="file looks empty (is it a scanned PDF? extract the text and paste it)"), 400
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT]
        return jsonify(text=text, filename=f.filename)

    # ---- run the optimizer -------------------------------------------------
    @app.post("/api/optimize")
    def start_optimize():
        data = request.get_json(silent=True) or {}
        resume_text = (data.get("resume_text") or "").strip()
        jd_text = (data.get("jd_text") or "").strip()
        role = (data.get("role") or "Cloud Engineer").strip()[:60]
        try:
            target = float(data.get("target", 95))
        except (TypeError, ValueError):
            target = 95.0
        target = max(50.0, min(100.0, target))
        engine = data.get("engine", "auto")
        if engine not in ("auto", "rule", "llm"):
            engine = "auto"
        if not resume_text or len(resume_text) < 80:
            return jsonify(error="paste your full resume text first (or upload a .txt/.pdf)"), 400
        if len(resume_text) > MAX_TEXT:
            return jsonify(error=f"resume too long ({len(resume_text)} chars, max {MAX_TEXT})"), 400

        job_id = uuid.uuid4().hex[:12]
        job = {"id": job_id, "status": "queued", "events": [], "result": None,
               "started": time.time()}
        with _jobs_lock:
            _prune_jobs()
            _jobs[job_id] = job

        def emit(ev):
            with _jobs_lock:
                job["events"].append(ev)

        def worker():
            job["status"] = "running"
            try:
                run = optimizer.optimize(resume_text, role=role, jd_text=jd_text,
                                         target=target, engine=engine, progress_cb=emit)
                job["result"] = _public_run(run)
                job["status"] = "done"
            except Exception as exc:
                job["status"] = "error"
                job["error"] = f"{type(exc).__name__}: {exc}"

        threading.Thread(target=worker, daemon=True).start()
        return jsonify(job_id=job_id)

    @app.get("/api/job/<job_id>")
    def job_status(job_id):
        with _jobs_lock:
            job = _jobs.get(job_id)
            if job is None:
                return jsonify(error="unknown job"), 404
            payload = {
                "id": job_id,
                "status": job["status"],
                "events": job["events"][-60:],
                "elapsed": round(time.time() - job["started"], 1),
            }
            if job["status"] == "done":
                payload["result"] = job["result"]
            if job["status"] == "error":
                payload["error"] = job.get("error")
            return jsonify(payload)

    # ---- one-shot score (no loop) ------------------------------------------
    @app.post("/api/analyze")
    def analyze():
        data = request.get_json(silent=True) or {}
        resume_text = (data.get("resume_text") or "").strip()
        role = (data.get("role") or "Cloud Engineer").strip()[:60]
        jd_text = (data.get("jd_text") or "").strip()
        if not resume_text:
            return jsonify(error="resume_text is required"), 400
        res = scoring.score(resume_text[:MAX_TEXT], role, jd_text)
        return jsonify(res.to_dict())

    # ---- downloads ----------------------------------------------------------
    @app.get("/api/job/<job_id>/download/<fmt>")
    def download(job_id, fmt):
        with _jobs_lock:
            job = _jobs.get(job_id)
        if job is None or job["status"] != "done":
            return jsonify(error="job not finished"), 404
        run = job["result"]
        slug = run["role"].lower().replace(" ", "-") or "resume"
        if fmt == "resume":
            return _text_file(run["optimized_text"], f"optimized-resume-{slug}.txt")
        if fmt == "report-md":
            return _text_file(report.markdown_report(run), f"ats-report-{slug}.md")
        if fmt == "report-html":
            return _text_file(report.html_report(run), f"ats-report-{slug}.html")
        return jsonify(error="fmt must be resume, report-md or report-html"), 400

    def _text_file(content: str, filename: str):
        buf = io.BytesIO(content.encode("utf-8"))
        return send_file(buf, as_attachment=True, download_name=filename,
                         mimetype="text/plain")

    return app


def _public_run(run: dict) -> dict:
    """Trim the run to what the API/UI needs (drop raw events echo)."""
    return {
        "role": run["role"],
        "target": run["target"],
        "engine_used": run.get("engine_used", "rule"),
        "iterations": run["iterations"],
        "initial_score": run["initial_score"],
        "final_score": run["final_score"],
        "status": run["status"],
        "history": run["history"],
        "original_text": run["original_text"],
        "optimized_text": run["optimized_text"],
        "change_log": run["change_log"],
        "manual_suggestions": run["manual_suggestions"],
        "checks_final": run["checks_final"],
        "duration_sec": run.get("duration_sec", 0),
    }


def _prune_jobs():
    now = time.time()
    dead = [k for k, j in _jobs.items()
            if j["status"] in ("done", "error") and now - j["started"] > JOB_TTL]
    for k in dead:
        _jobs.pop(k, None)
    if len(_jobs) > 200:
        for k in list(_jobs)[: len(_jobs) - 200]:
            _jobs.pop(k, None)


app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", "5000")),
            debug=os.environ.get("FLASK_DEBUG") == "1")
