/* Resume Assistant Pro — front-end logic (vanilla JS, no deps). */
"use strict";

const $ = (id) => document.getElementById(id);
let currentJob = null;
let pollTimer = null;

/* ---------- boot ---------- */
window.addEventListener("DOMContentLoaded", () => {
  fetch("/healthz").then(r => r.json()).then(h => {
    const badge = $("llmBadge");
    const s = h.llm || {};
    const on = s.enabled && s.model_id;
    badge.textContent = s.enabled
      ? `LLM: ${s.model_id || "off"}${s.loaded ? " (loaded)" : " (on demand)"}`
      : "LLM: disabled";
    badge.title = s.last_error ? `load error: ${s.last_error}` : "optional polish engine";
  }).catch(() => {});

  $("runBtn").addEventListener("click", startOptimize);
  $("loadSample").addEventListener("click", loadSample);
  $("fileInput").addEventListener("change", uploadFile);
  document.querySelectorAll(".tab").forEach(t => t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(x => x.classList.toggle("active", x === t));
    $("beforeText").hidden = t.dataset.tab !== "before";
    $("afterText").hidden = t.dataset.tab !== "after";
  }));
});

async function loadSample() {
  const res = await fetch("/api/upload", {
    method: "POST",
    body: (() => {
      const fd = new FormData();
      fd.append("file", new Blob([SAMPLE], { type: "text/plain" }), "sample.txt");
      return fd;
    })(),
  }).catch(() => null);
  if (res && res.ok) {
    const data = await res.json();
    $("resumeText").value = data.text;
    return;
  }
  $("resumeText").value = SAMPLE;
}

async function uploadFile(e) {
  const file = e.target.files[0];
  if (!file) return;
  $("fileName").textContent = `reading ${file.name}…`;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const res = await fetch("/api/upload", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "upload failed");
    $("resumeText").value = data.text;
    $("fileName").textContent = `✓ ${file.name} (${data.text.length.toLocaleString()} chars)`;
  } catch (err) {
    $("fileName").textContent = `✗ ${err.message}`;
  }
}

/* ---------- run ---------- */
async function startOptimize() {
  const resumeText = $("resumeText").value.trim();
  if (resumeText.length < 80) {
    flashButton("Paste your full resume first ✗");
    return;
  }
  const payload = {
    resume_text: resumeText,
    jd_text: $("jdText").value.trim(),
    role: $("roleSelect").value,
    target: parseFloat($("targetScore").value) || 95,
    engine: $("engineSelect").value,
  };
  const btn = $("runBtn");
  btn.disabled = true;
  const oldLabel = btn.textContent;
  btn.textContent = "Starting…";

  showLive();
  addEvent({ message: "Submitting resume to the optimizer…" });

  try {
    const res = await fetch("/api/optimize", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "failed to start");
    currentJob = data.job_id;
    pollTimer = setInterval(poll, 700);
  } catch (err) {
    addEvent({ message: `✗ ${err.message}` });
    btn.disabled = false;
    btn.textContent = oldLabel;
  }
}

async function poll() {
  if (!currentJob) return;
  let data;
  try {
    const res = await fetch(`/api/job/${currentJob}`);
    data = await res.json();
  } catch { return; }
  if (data.status === "error") {
    stopPoll();
    addEvent({ message: `✗ ${data.error}` });
    resetButton();
    return;
  }
  data.events.forEach(addEvent);
  if (data.status === "done") {
    stopPoll();
    renderResults(data.result);
    resetButton();
  }
}

function stopPoll() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }
function resetButton() { const b = $("runBtn"); b.disabled = false; b.textContent = "⚡ Optimize my resume"; }
function flashButton(msg) { const b = $("runBtn"); b.textContent = msg; setTimeout(resetButton, 1600); }

/* ---------- rendering ---------- */
function showLive() {
  $("placeholder").hidden = true;
  $("results").hidden = true;
  $("liveLog").hidden = false;
  $("liveEvents").innerHTML = "";
  $("miniBar").style.width = "0%";
}

function addEvent(ev) {
  const box = $("liveEvents");
  box.querySelectorAll(".ev").forEach(e => e.classList.remove("latest"));
  const div = document.createElement("div");
  div.className = "ev latest";
  div.textContent = ev.message || "";
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
  if (typeof ev.score === "number") {
    $("miniBar").style.width = `${Math.min(100, ev.score)}%`;
  }
}

function renderResults(run) {
  $("liveLog").hidden = true;
  $("results").hidden = false;
  $("results").scrollIntoView({ behavior: "smooth", block: "start" });

  $("gaugeWrap").innerHTML = gauge(run.final_score, 200);
  $("finalScore").textContent = run.final_score;
  const delta = run.final_score - run.initial_score;
  $("scoreDelta").innerHTML =
    `initial <b>${run.initial_score}%</b> → final <b>${run.final_score}%</b> ` +
    `<b class="${delta >= 0 ? "good" : ""}">(${delta >= 0 ? "+" : ""}${delta.toFixed(1)})</b>` +
    ` · ${run.iterations} iteration${run.iterations === 1 ? "" : "s"} · ${run.duration_sec}s · engine: ${run.engine_used}`;

  const badge = $("statusBadge");
  const ok = run.final_score >= run.target;
  badge.textContent = ok ? `✓ Target reached (≥ ${run.target}%)` : `Stopped: ${run.status}`;
  badge.className = `status-badge ${ok ? "ok" : "part"}`;

  $("chartWrap").innerHTML = chart(run.history);

  const cats = run.checks_final.categories;
  $("catBars").innerHTML = Object.entries(cats).map(([cat, v]) => {
    const pct = v.max ? (100 * v.points / v.max) : 0;
    const color = pct > 92 ? "#34d399" : (pct > 70 ? "#fbbf24" : "#f87171");
    return `<div class="row"><div class="lbl">${esc(cat)}</div>
      <div class="track"><div class="fill" style="width:${pct.toFixed(0)}%;background:${color}"></div></div>
      <div class="val">${round(v.points)}/${round(v.max)}</div></div>`;
  }).join("");

  $("changeLog").innerHTML = run.change_log.map((c, i) =>
    `<details class="chg" open><summary><span class="n">#${i + 1}</span> ${esc(c.group)}</summary>` +
    `<ul>${c.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul></details>`
  ).join("") || "<p class='dim'>No changes were needed.</p>";

  const manual = run.manual_suggestions || [];
  $("manualWrap").hidden = manual.length === 0;
  $("manualList").innerHTML = manual.map(m =>
    `<li><b>${esc(m.title)}</b> — ${esc(m.detail)}</li>`).join("");

  $("beforeText").textContent = run.original_text;
  $("afterText").textContent = run.optimized_text;

  const base = `/api/job/${currentJob}/download`;
  $("dlResume").href = `${base}/resume`;
  $("dlReportHtml").href = `${base}/report-html`;
  $("dlReportMd").href = `${base}/report-md`;
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function round(n) { return Math.round(n * 10) / 10; }

function gauge(score, size) {
  const pct = Math.max(0, Math.min(100, score)) / 100;
  const r = 70, c = 2 * Math.PI * r, dash = c * pct;
  const color = score >= 90 ? "#34d399" : score >= 75 ? "#22d3ee" : "#fbbf24";
  return `<svg viewBox="0 0 180 180" width="${size}" height="${size}">
    <circle cx="90" cy="90" r="${r}" fill="none" stroke="#1e293b" stroke-width="14"/>
    <circle cx="90" cy="90" r="${r}" fill="none" stroke="${color}" stroke-width="14"
      stroke-linecap="round" stroke-dasharray="${dash.toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 90 90)"/>
    <text x="90" y="86" text-anchor="middle" font-size="34" font-weight="700" fill="${color}">${round(score)}%</text>
    <text x="90" y="110" text-anchor="middle" font-size="12" fill="#64748b">final ATS score</text></svg>`;
}

function chart(history) {
  const n = history.length, W = 640, H = 170, pad = 42;
  const xs = [...Array(n)].map((_, i) => pad + (W - pad - 20) * i / Math.max(n - 1, 1));
  const lo = Math.max(40, Math.min(...history) - 4);
  const y = (v) => H - 24 - (v - lo) / (100 - lo) * (H - 58);
  const pts = history.map((v, i) => `${xs[i].toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const dots = history.map((v, i) =>
    `<circle cx="${xs[i].toFixed(1)}" cy="${y(v).toFixed(1)}" r="4.5" fill="#22d3ee"/>`).join("");
  const vals = history.map((v, i) =>
    `<text x="${xs[i].toFixed(1)}" y="${y(v) - 11}" font-size="11.5" fill="#22d3ee" text-anchor="middle">${round(v)}</text>`).join("");
  const lbls = history.map((_, i) =>
    `<text x="${xs[i].toFixed(1)}" y="${H - 4}" font-size="10.5" fill="#64748b" text-anchor="middle">${i === 0 ? "start" : i}</text>`).join("");
  const area = `${pad},${H - 24} ` + pts + ` ${xs[n - 1].toFixed(1)},${H - 24}`;
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" style="background:#0e1628;border:1px solid #1e293b;border-radius:12px">
    <polyline points="${area}" fill="rgba(34,211,238,.08)"/>
    <polyline points="${pts}" fill="none" stroke="#22d3ee" stroke-width="2.5"/>
    ${dots}${vals}${lbls}</svg>`;
}

/* ---------- bundled sample (weak resume for a full demo journey) ---------- */
const SAMPLE = `Alex Johnson
alex.johnson.dev@example.com
Hyderabad, India
LinkedIn: https://linkedin.com/in/alex-johnson-dev | +91 9876543210

SUMMARY
I am a cloud person who has worked with AWS for 2 years. I am a hard worker and a
team player who is detail oriented.

TECHNICAL SKILLS
Cloud & Infrastructure: AWS EC2, S3, Lambda, IAM, VPC networking, CloudWatch
monitoring, RDS, automation, JSON, encryption basics
Observability: CloudWatch dashboards, logging, incident management, troubleshooting
Coding: Python, Bash scripting, SQL, YAML, REST APIs, Linux, security fundamentals
Tools: Terraform, Docker, Jenkins, GitHub Actions, Git, Nginx, Redis, load balancing,
backup tools, cost dashboards

WORK EXPERIENCE
Cloud Support Associate | FinServe Cloud Labs Pvt Ltd | Mar 2023 - Present
• I was responsible for managing EC2 instances and S3 storage buckets for client projects
• Worked on IAM user policies and VPC network setups, helping the security team
• Built a Python script that automated instance tagging, saving about 4 hours of manual
  work every week
• Monitor CloudWatch dashboards and raise incidents with detailed notes

Junior DevOps Trainee | TechNova Systems | Jun 2021 - Feb 2023
* Helped with CI/CD pipelines in Jenkins and GitHub Actions for 12 services
* I assisted in Terraform module refactoring for our staging AWS account
* Wrote Bash scripts to clean EBS volumes, saving 30% of storage cost

PROJECTS
Home Lab Cloud Deployment | Personal | 2024 - Present
• Deployed a 3-tier web application on EC2 with an S3 static front end and RDS database
• Automated the whole deployment with Python, Terraform, and a CI/CD pipeline in GitHub
  Actions
• Documented the VPC, security groups, and IAM roles in a runbook used by 5 friends

CERTIFICATIONS
* AWS Certified Cloud Practitioner | In Progress | Exam scheduled June 2026

EDUCATION
B.Tech Computer Science | JNTU Hyderabad | Aug 2017 - May 2021
`;
