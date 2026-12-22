"""Writes results as JSON, CSV, a self-contained HTML report and (if openpyxl is installed) Excel."""
from __future__ import annotations

import csv
import html
import json
import platform
from pathlib import Path

from .quality import CATEGORIES, QUESTIONS

COLORS = ["#2f6f9f", "#d08c2c", "#3f8f6b", "#a54a3a", "#6b5aa6", "#4a8a96"]
FIELDS = [("label", "Engine and model"), ("quant", "File"), ("gen_tps", "Writing speed (tok/s)"), ("gen_tps_short", "Short prompt (tok/s)"),
          ("gen_tps_long", "Long prompt (tok/s)"), ("ttft_short", "First token, short (s)"), ("ttft_long", "First token, long (s)"),
          ("prompt_tps_long", "Prompt reading (tok/s)"), ("wait_s", "Answer starts (s)"), ("cold_start_s", "Warm-up (s)"), ("quality_pct", "Quality (%)"),
          ("gpu_peak_mib", "Peak video memory (MiB)"), ("ram_peak_gb", "Peak RAM (GB)"), ("errors", "Errors")]


def _fmt(v):
    if v is None or v == "":
        return "-"
    if isinstance(v, float):
        return f"{v:,.1f}" if v >= 10 else f"{v:.2f}"
    return f"{v:,}" if isinstance(v, int) else str(v)


def _bars(title: str, rows: list[tuple[str, float | None]], unit: str, better: str = "higher") -> str:
    """Horizontal bar chart as inline SVG."""
    vals = [v for _, v in rows if v is not None]
    if not vals:
        return ""
    top = max(vals) or 1
    w, lab, bar_h, gap = 760, 260, 26, 10
    h = len(rows) * (bar_h + gap) + 34
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(title)}" class="chart">',
             f'<text x="0" y="16" class="ct">{html.escape(title)} <tspan class="cs">({better} is better)</tspan></text>']
    for i, (name, v) in enumerate(rows):
        y = 30 + i * (bar_h + gap)
        parts.append(f'<text x="{lab - 10}" y="{y + bar_h * 0.68}" text-anchor="end" class="cl">{html.escape(name[:38])}</text>')
        if v is None:
            parts.append(f'<text x="{lab}" y="{y + bar_h * 0.68}" class="cv">no result</text>')
            continue
        bw = max(2, (w - lab - 90) * v / top)
        parts.append(f'<rect x="{lab}" y="{y}" width="{bw:.1f}" height="{bar_h}" rx="4" fill="{COLORS[i % len(COLORS)]}"/>')
        parts.append(f'<text x="{lab + bw + 8:.1f}" y="{y + bar_h * 0.68}" class="cv">{_fmt(v)} {unit}</text>')
    parts.append("</svg>")
    return "".join(parts)


def write_html(path: Path, data: dict, title: str) -> None:
    s = data["summary"]
    esc = html.escape
    rows = "".join("<tr>" + "".join(f"<td>{esc(_fmt(r.get(k)))}</td>" for k, _ in FIELDS) + "</tr>" for r in s)
    cats = "".join("<tr><td>" + esc(r["label"]) + "</td>" + "".join(f"<td>{_fmt(r['quality_by_category'].get(c))}</td>" for c in CATEGORIES) + "</tr>" for r in s)
    qhead = "".join(f"<th>{esc(r['label'])}</th>" for r in s)
    qrows = ""
    for qid, cat, question, _, _ in QUESTIONS:
        cells = ""
        for res in data["results"]:
            q = next((x for x in res.get("quality", []) if x["id"] == qid), None)
            if not q:
                cells += "<td>-</td>"
            else:
                cells += f'<td class="{"ok" if q["passed"] else "bad"}" title="{esc(q["answer"])}">{"Pass" if q["passed"] else "Fail"}<small>{esc(q["answer"][:60])}</small></td>'
        qrows += f"<tr><td><b>{esc(qid)}</b> <small>{esc(cat)}</small><br><small>{esc(question.splitlines()[0][:90])}</small></td>{cells}</tr>"
    errs = "".join(f"<li><b>{esc(r['name'])} \u00b7 {esc(r['model'])}</b>: {esc(e)}</li>" for r in data["results"] for e in r.get("errors", []))
    charts = (_bars("Writing speed", [(r["label"], r["gen_tps"]) for r in s], "tok/s")
              + _bars("Time to first token, long prompt", [(r["label"], r["ttft_long"]) for r in s], "s", "lower")
              + _bars("Quality score", [(r["label"], r["quality_pct"]) for r in s], "%"))
    settings = data.get("settings", {})
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title><style>
body{{font:15px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;color:#17222d;background:#f3f5f7;margin:0}}
main{{max-width:1100px;margin:0 auto;padding:24px 18px 40px}} h1{{margin:0 0 4px;font-size:1.6rem}} h2{{font-size:1.1rem;margin:28px 0 8px}}
.sub{{color:#5b6876;margin:0 0 16px}} .card{{background:#fff;border:1px solid #dce2e7;border-radius:12px;padding:16px;margin-top:12px;overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-size:.88rem}} th,td{{padding:7px 9px;border-bottom:1px solid #edf0f2;text-align:left;vertical-align:top}}
th{{font-size:.72rem;text-transform:uppercase;letter-spacing:.4px;color:#5b6876;background:#f7f9fa}}
td small{{display:block;color:#6a7682;font-size:.76rem}} td.ok{{color:#2f7a55;font-weight:600}} td.bad{{color:#b0442f;font-weight:600}}
.chart{{width:100%;max-width:760px;display:block;margin:10px 0 18px}} .ct{{font-weight:700;font-size:14px}} .cs{{font-weight:400;fill:#6a7682}}
.cl{{font-size:12.5px;fill:#17222d}} .cv{{font-size:12.5px;fill:#17222d;font-weight:600}} .fine{{color:#5b6876;font-size:.85rem}}
</style></head><body><main>
<h1>{esc(title)}</h1>
<p class="sub">Run {esc(data.get("started", ""))} on {esc(platform.system())} {esc(platform.machine())}. {settings.get("runs", "?")} run{"" if settings.get("runs") == 1 else "s"} per prompt size, up to {settings.get("max_tokens", "?")} tokens per reply, temperature 0.</p>
<div class="card">{charts}</div>
<h2>Summary</h2><div class="card"><table><thead><tr>{"".join(f"<th>{esc(n)}</th>" for _, n in FIELDS)}</tr></thead><tbody>{rows}</tbody></table>
<p class="fine">Writing speed is the median over all prompt sizes, counted from the first token to the last. First token time includes reading the prompt. Peak memory is for the whole computer during the test, so it includes anything else running.</p></div>
<h2>Quality by category (%)</h2><div class="card"><table><thead><tr><th>Engine and model</th>{"".join(f"<th>{c}</th>" for c in CATEGORIES)}</tr></thead><tbody>{cats}</tbody></table></div>
<h2>Every question</h2><div class="card"><table><thead><tr><th>Question</th>{qhead}</tr></thead><tbody>{qrows}</tbody></table>
<p class="fine">Each answer is checked by a fixed rule (a number, a word, a JSON shape, a word count), not by another AI, so the score is repeatable.</p></div>
{f'<h2>Errors</h2><div class="card"><ul>{errs}</ul></div>' if errs else ''}
<p class="fine">Made with Dyno.</p>
</main></body></html>"""
    path.write_text(doc, encoding="utf-8")


def write_all(out_dir: Path, data: dict, title: str = "Dyno") -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"json": out_dir / "results.json", "csv": out_dir / "summary.csv", "html": out_dir / "report.html"}
    paths["json"].write_text(json.dumps(data, indent=2), encoding="utf-8")
    with paths["csv"].open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([n for _, n in FIELDS] + [f"Quality: {c} (%)" for c in CATEGORIES])
        for r in data["summary"]:
            w.writerow([r.get(k) for k, _ in FIELDS] + [r["quality_by_category"].get(c) for c in CATEGORIES])
    write_html(paths["html"], data, title)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        ws.append([n for _, n in FIELDS])
        for r in data["summary"]:
            ws.append([r.get(k) for k, _ in FIELDS])
        q = wb.create_sheet("Quality")
        q.append(["Question", "Category"] + [r["label"] for r in data["summary"]])
        for qid, cat, *_ in QUESTIONS:
            q.append([qid, cat] + [next(("Pass" if x["passed"] else "Fail" for x in res.get("quality", []) if x["id"] == qid), "-") for res in data["results"]])
        runs = wb.create_sheet("Runs")
        runs.append(["Engine", "Model", "Prompt size", "Run", "Writing tok/s", "First token (s)", "Prompt tok/s", "Output tokens", "Total (s)"])
        for res in data["results"]:
            for size, v in res.get("speed", {}).items():
                for i, r in enumerate(v["runs"], 1):
                    runs.append([res["name"], res["model"], size, i, r["gen_tps"], r["ttft"], r["prompt_tps"], r["tokens"], r["total"]])
        for sheet in wb.worksheets:
            for c in sheet[1]:
                c.font = Font(bold=True)
        paths["xlsx"] = out_dir / "results.xlsx"
        wb.save(paths["xlsx"])
    except ImportError:
        pass
    return paths
