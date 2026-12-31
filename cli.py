"""Resume Assistant Pro — command line interface.

    python cli.py optimize --input resume.txt --role "Cloud Engineer" --target 95
    python cli.py score    --input resume.txt --role "Cloud Engineer"
    python cli.py roles
"""
from __future__ import annotations

import argparse
import os
import sys

from resume_assistant import report, scoring, taxonomy

try:
    from rich.console import Console
    from rich.table import Table as RichTable
    console = Console()
    HAVE_RICH = True
except ImportError:
    console = None
    HAVE_RICH = False


def _print(msg: str = "", style: str = ""):
    if HAVE_RICH:
        console.print(msg, style=style or None)
    else:
        print(msg)


def _read(path: str) -> str:
    if path.lower().endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _jd(path: str | None) -> str:
    if not path:
        return ""
    return _read(path)


def cmd_score(args):
    text = _read(args.input).strip()
    if not text:
        sys.exit("resume file is empty")
    res = scoring.score(text, args.role, _jd(args.jd))
    if HAVE_RICH:
        table = RichTable(title=f"ATS Score — {res.score}%  ({res.grade})")
        table.add_column("Category")
        table.add_column("Points", justify="right")
        table.add_column("Status")
        for cat, v in res.by_category().items():
            status = "✅" if v["points"] >= v["max"] - 0.01 else "🟡"
            table.add_row(cat, f"{v['points']:g}/{v['max']:g}", status)
        console.print(table)
        table2 = RichTable(title="Failed / partial checks")
        table2.add_column("Check")
        table2.add_column("Pts", justify="right")
        table2.add_column("Detail", overflow="fold")
        for c in res.failed():
            table2.add_row(c.label, c.hint, c.detail[:70])
        if any(c.status != "pass" for c in res.checks):
            console.print(table2)
        else:
            console.print("[green]All checks pass ✅[/green]")
    else:
        print(f"ATS Score: {res.score}% ({res.grade})")
        for cat, v in res.by_category().items():
            print(f"  {cat}: {v['points']:g}/{v['max']:g}")


def cmd_optimize(args):
    from resume_assistant import optimizer
    text = _read(args.input).strip()
    if not text:
        sys.exit("resume file is empty")
    if HAVE_RICH:
        from rich.live import Live
        from rich.panel import Panel
        from rich.text import Text
        lines: list = []

        with Live(Text(""), console=console, refresh_per_second=4) as live:
            def cb(ev):
                lines.append(ev["message"])
                out = Text()
                for msg in lines:
                    out.append(msg + "\n",
                               style="cyan" if "Iteration" in msg else "dim")
                live.update(Panel(out, title="Optimization loop"))
            run = optimizer.optimize(text, role=args.role, jd_text=_jd(args.jd),
                                     target=args.target, engine=args.engine,
                                     progress_cb=cb)
    else:
        def cb(ev):
            print(f"  - {ev['message']}")
        run = optimizer.optimize(text, role=args.role, jd_text=_jd(args.jd),
                                 target=args.target, engine=args.engine, progress_cb=cb)

    _print()
    color = "green" if run["final_score"] >= run["target"] else "yellow"
    _print(f"Initial ATS score : {run['initial_score']}%", "bold white")
    _print(f"Final ATS score   : {run['final_score']}%  ({run['status']})", f"bold {color}")
    _print(f"Iterations        : {run['iterations']}   Engine: {run.get('engine_used', 'rule')}")
    _print(f"History           : {' → '.join(f'{h:g}' for h in run['history'])}")

    _print()
    if HAVE_RICH:
        table = RichTable(title="What the optimizer changed")
        table.add_column("#", justify="right")
        table.add_column("Fix group", style="cyan")
        table.add_column("Edits", overflow="fold")
        for i, c in enumerate(run["change_log"], 1):
            table.add_row(str(i), c["group"],
                         "\n".join(f"• {n}" for n in c["notes"][:6]))
        console.print(table)
    else:
        for i, c in enumerate(run["change_log"], 1):
            print(f"  {i}. {c['group']}")
            for n in c["notes"][:6]:
                print(f"     - {n}")

    if run["manual_suggestions"]:
        _print()
        _print("Manual suggestions (only you can close these honestly):", "bold yellow")
        for m in run["manual_suggestions"]:
            _print(f"  • {m['title']}: {m['detail']}", "yellow")

    # outputs
    out_dir = args.output or os.path.join(os.path.dirname(os.path.abspath(args.input or ".")),
                                          "out")
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, "optimized-resume")
    with open(base + ".txt", "w", encoding="utf-8") as fh:
        fh.write(run["optimized_text"])
    with open(base + ".md", "w", encoding="utf-8") as fh:
        fh.write(report.markdown_report(run))
    with open(base + ".html", "w", encoding="utf-8") as fh:
        fh.write(report.html_report(run))
    _print()
    _print(f"Outputs written to {out_dir}:", "bold")
    _print("  optimized-resume.txt   (ATS-ready resume)")
    _print("  optimized-resume.md    (full report)")
    _print("  optimized-resume.html  (score card report)")


def cmd_roles(_args):
    roles = taxonomy.available_roles()
    _print("Supported target roles (edit data/roles.json to add more):")
    for r in roles:
        _print(f"  • {r}")


def main():
    ap = argparse.ArgumentParser(description="Resume Assistant Pro — ATS optimizer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_score = sub.add_parser("score", help="score a resume without optimizing")
    p_score.add_argument("--input", "-i", required=True, help="resume file (.txt/.md/.pdf)")
    p_score.add_argument("--role", "-r", default="Cloud Engineer")
    p_score.add_argument("--jd", help="optional job description file")
    p_score.set_defaults(func=cmd_score)

    p_opt = sub.add_parser("optimize", help="run the optimize-until-target loop")
    p_opt.add_argument("--input", "-i", required=True, help="resume file (.txt/.md/.pdf)")
    p_opt.add_argument("--role", "-r", default="Cloud Engineer")
    p_opt.add_argument("--jd", help="optional job description file")
    p_opt.add_argument("--target", "-t", type=float, default=95.0)
    p_opt.add_argument("--engine", choices=["auto", "rule", "llm"], default="auto")
    p_opt.add_argument("--output", "-o", help="output directory (default: ./out next to input)")
    p_opt.set_defaults(func=cmd_optimize)

    p_roles = sub.add_parser("roles", help="list supported roles")
    p_roles.set_defaults(func=cmd_roles)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
