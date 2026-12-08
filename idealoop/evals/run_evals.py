"""IdeaLoop eval harness: run the AI pipeline on the 8 sample ideas and grade it against eval_set.json.

    python idealoop/evals/run_evals.py                       # live run with the reference Claude pipeline
    python idealoop/evals/run_evals.py --repeat 3            # 3 runs; a case counts only if it passes every run
    python idealoop/evals/run_evals.py --pipeline my_pkg.ai  # your own module with evaluate() + find_overlaps()
    python idealoop/evals/run_evals.py --replay idealoop/evals/out/results.json   # re-grade saved outputs, no API calls

Writes idealoop/evals/out/results.json and idealoop/evals/out/report.html.
"""
from __future__ import annotations

import argparse
import html
import importlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "out"
CRITERIA = ["feasibility", "impact", "cost_effort", "strategic_alignment"]


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def overall(ev: dict, weights: dict) -> float:
    s = ev["scores"]
    return round(sum(weights[c] * s[c]["score"] for c in CRITERIA) / sum(weights.values()), 2)


# ---------------------------------------------------------------- run the pipeline

def run_pipeline(pipeline, ideas: list[dict], cases: list[dict], workers: int) -> dict:
    refined = [c["expect"]["refinement"]["refined_idea"] for c in cases if "refinement" in c["expect"]]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        evals = dict(zip([i["id"] for i in ideas], pool.map(pipeline.evaluate, ideas)))
        refined_evals = dict(zip([r["id"] for r in refined], pool.map(pipeline.evaluate, refined)))
        overlaps = dict(zip([i["id"] for i in ideas], pool.map(lambda i: pipeline.find_overlaps(i, ideas), ideas)))
    return {"evaluations": evals, "refined_evaluations": refined_evals, "overlaps": overlaps}


def pair_judgements(overlaps: dict) -> dict:
    """Symmetric view: for each idea, every judgement made about it from either side."""
    out: dict[str, dict[str, list]] = {k: {} for k in overlaps}
    for src, items in overlaps.items():
        for o in items:
            out.setdefault(src, {}).setdefault(o["id"], []).append(o)
            out.setdefault(o["id"], {}).setdefault(src, []).append(o)
    return out


# ---------------------------------------------------------------- grading

def grade_case(case: dict, run: dict, eval_set: dict) -> list[dict]:
    cid, exp, w = case["id"], case["expect"], eval_set["weights"]
    ev = run["evaluations"][cid]
    score = overall(ev, w)
    link_rel = set(eval_set["link_relations"])
    pairs = pair_judgements(run["overlaps"]).get(cid, {})
    links = {oid: js for oid, js in pairs.items() if any(j["relation"] in link_rel for j in js)}
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    common = eval_set["common_checks"]
    sug = ev["suggestions"]
    check("rationale on every criterion", all(ev["scores"][c]["rationale"].strip() for c in CRITERIA))
    check("has MVP scope-down", bool(sug["mvp_scope"].strip()))
    check("lists risks", len(sug["risks"]) >= common["min_risks"], f"{len(sug['risks'])} risks")
    check("suggests success metrics", len(sug["success_metrics"]) >= common["min_success_metrics"],
          f"{len(sug['success_metrics'])} metrics")

    if "overall_min" in exp:
        check(f"overall >= {exp['overall_min']}", score >= exp["overall_min"], f"got {score}")
    if "overall_max" in exp:
        check(f"overall <= {exp['overall_max']}", score <= exp["overall_max"], f"got {score}")
    for c, v in exp.get("criterion_min", {}).items():
        check(f"{c} >= {v}", ev["scores"][c]["score"] >= v, f"got {ev['scores'][c]['score']}")
    for c, v in exp.get("criterion_max", {}).items():
        check(f"{c} <= {v}", ev["scores"][c]["score"] <= v, f"got {ev['scores'][c]['score']}")
    if "recommendation_in" in exp:
        check(f"recommendation in {exp['recommendation_in']}", ev["recommendation"] in exp["recommendation_in"],
              f"got {ev['recommendation']}")
    for f in exp.get("risk_flags_include", []):
        check(f"flags {f}", f in ev["risk_flags"], f"got {ev['risk_flags']}")
    if exp.get("any_low_confidence"):
        confs = {c: ev["scores"][c]["confidence"] for c in CRITERIA}
        check("admits low confidence", "low" in confs.values(), str(confs))

    for oid, allowed in exp.get("links", {}).items():
        rels = [j["relation"] for j in pairs.get(oid, [])]
        check(f"linked to {oid} as {'/'.join(allowed)}", any(r in allowed for r in rels), f"got {rels or 'not compared'}")
    if exp.get("no_links"):
        check("no false duplicates", not links, f"linked: {sorted(links)}" if links else "")
    if "no_links_outside" in exp:
        stray = sorted(set(links) - set(exp["no_links_outside"]))
        check("no links outside its cluster", not stray, f"stray: {stray}" if stray else "")

    if "refinement" in exp:
        ref = exp["refinement"]
        new = overall(run["refined_evaluations"][cid], w)
        check(f"refined version gains >= {ref['min_score_gain']}", new - score >= ref["min_score_gain"],
              f"{score} -> {new}")
    return checks


def grade(eval_set: dict, runs: list[dict]) -> list[dict]:
    w = eval_set["weights"]
    results = []
    for case in eval_set["cases"]:
        per_run = [grade_case(case, r, eval_set) for r in runs]
        passes = [all(c["pass"] for c in checks) for checks in per_run]
        last = runs[-1]
        cid = case["id"]
        ref = last["refined_evaluations"].get(cid)
        results.append({
            "id": cid,
            "intent": case["intent"],
            "passed": all(passes),
            "runs_passed": sum(passes),
            "runs": len(runs),
            "overall": overall(last["evaluations"][cid], w),
            "refined_overall": overall(ref, w) if ref else None,
            "recommendation": last["evaluations"][cid]["recommendation"],
            "checks": per_run[-1] if all(passes) else next(ch for ch, p in zip(per_run, passes) if not p),
            "evaluation": last["evaluations"][cid],
            "overlaps": pair_judgements(last["overlaps"]).get(cid, {}),
        })
    return results


# ---------------------------------------------------------------- report

def render_html(results: list[dict], ideas: dict, meta: dict) -> str:
    n_pass = sum(r["passed"] for r in results)
    rows = []
    for r in results:
        idea = ideas[r["id"]]
        checks = "".join(
            f'<li class="{"ok" if c["pass"] else "bad"}">{"&#10003;" if c["pass"] else "&#10007;"} '
            f'{html.escape(c["check"])}<span class="d">{html.escape(c["detail"])}</span></li>'
            for c in r["checks"])
        s = r["evaluation"]["scores"]
        crit = "".join(
            f'<tr><td>{c.replace("_", " ")}</td><td class="n">{s[c]["score"]}</td><td>{html.escape(s[c]["rationale"])}</td>'
            f'<td class="conf {s[c]["confidence"]}">{s[c]["confidence"]}</td></tr>' for c in CRITERIA)
        ov = "".join(
            f'<li><b>{oid}</b> {html.escape(js[0]["relation"])}: {html.escape(js[0]["explanation"])}</li>'
            for oid, js in sorted(r["overlaps"].items()))
        refine = (f'<span class="delta">refined: {r["overall"]} &rarr; {r["refined_overall"]}</span>'
                  if r["refined_overall"] is not None else "")
        stability = f'<span class="stab">{r["runs_passed"]}/{r["runs"]} runs</span>' if r["runs"] > 1 else ""
        rows.append(f"""
<details class="case {'pass' if r['passed'] else 'fail'}">
  <summary><span class="badge">{'PASS' if r['passed'] else 'FAIL'}</span>
    <span class="id">{r['id']}</span><span class="t">{html.escape(idea['title'])}</span>
    <span class="score">{r['overall']:.2f}</span><span class="rec">{r['recommendation'].replace('_', ' ')}</span>{refine}{stability}</summary>
  <p class="intent"><b>Expected:</b> {html.escape(r['intent'])}</p>
  <div class="grid"><div><h4>Checks</h4><ul class="checks">{checks}</ul></div>
  <div><h4>AI scores</h4><table>{crit}</table>
  <h4>Overlap judgements</h4><ul class="ov">{ov or '<li>none compared</li>'}</ul></div></div>
</details>""")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>IdeaLoop eval report</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1d2433;background:#f7f8fa}}
h1{{margin:0}} .hero{{display:flex;align-items:baseline;gap:1.5rem;margin:1rem 0 .25rem}}
.big{{font-size:3.5rem;font-weight:700;color:{'#1a7f4b' if n_pass == len(results) else '#b54708'}}}
.meta{{color:#667085;font-size:.85rem;margin-bottom:1.5rem}}
.case{{background:#fff;border:1px solid #e4e7ec;border-radius:8px;margin:.5rem 0;padding:.6rem 1rem}}
summary{{cursor:pointer;display:flex;gap:.8rem;align-items:center;flex-wrap:wrap}}
.badge{{font-size:.75rem;font-weight:700;padding:.1rem .5rem;border-radius:4px;color:#fff}}
.pass .badge{{background:#1a7f4b}} .fail .badge{{background:#b42318}}
.id{{font-family:ui-monospace,monospace;color:#475467}} .t{{font-weight:600;flex:1}}
.score{{font-variant-numeric:tabular-nums;font-weight:700}} .rec{{color:#475467;text-transform:capitalize}}
.delta{{background:#ecfdf3;color:#1a7f4b;padding:.1rem .5rem;border-radius:4px;font-size:.85rem}}
.stab{{color:#667085;font-size:.85rem}}
.intent{{color:#344054}} .grid{{display:grid;grid-template-columns:1fr 1.4fr;gap:1.5rem}}
h4{{margin:.6rem 0 .3rem;font-size:.85rem;color:#475467;text-transform:uppercase;letter-spacing:.03em}}
ul{{margin:0;padding-left:1.1rem}} .checks{{list-style:none;padding:0}}
.ok{{color:#1a7f4b}} .bad{{color:#b42318}} .d{{color:#667085;margin-left:.5rem;font-size:.85rem}}
table{{border-collapse:collapse;width:100%;font-size:.9rem}} td{{border-top:1px solid #f2f4f7;padding:.25rem .4rem;vertical-align:top}}
td.n{{font-weight:700;text-align:center}} .conf{{font-size:.8rem}} .conf.low{{color:#b54708}}
.ov li{{margin:.2rem 0;font-size:.9rem}}
</style></head><body>
<h1>IdeaLoop AI: eval against expected outcomes</h1>
<div class="hero"><span class="big">{n_pass}/{len(results)}</span>
<span>sample ideas matched the outcomes we wrote down <i>before</i> running the AI</span></div>
<div class="meta">{html.escape(meta['source'])} &middot; {meta['runs']} run(s) &middot; {meta['generated']} &middot;
weights {html.escape(json.dumps(meta['weights']))} &middot; graded by deterministic checks, not by an LLM</div>
{''.join(rows)}
</body></html>"""


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", default="reference_pipeline", help="module exposing evaluate() and find_overlaps()")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--replay", type=Path, help="re-grade a saved results.json without calling the model")
    args = ap.parse_args()

    eval_set = load(HERE / "eval_set.json")
    ideas = load(ROOT / "data" / "sample_ideas.json")

    if args.replay:
        saved = load(args.replay)
        runs, source = saved["raw_runs"], f"replay of {args.replay.name}"
    else:
        sys.path.insert(0, str(HERE))
        pipeline = importlib.import_module(args.pipeline)
        runs = []
        for i in range(args.repeat):
            print(f"run {i + 1}/{args.repeat} ...", flush=True)
            runs.append(run_pipeline(pipeline, ideas, eval_set["cases"], args.workers))
        source = f"live run, pipeline={args.pipeline}"

    results = grade(eval_set, runs)
    meta = {"source": source, "runs": len(runs), "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "weights": eval_set["weights"]}
    OUT.mkdir(exist_ok=True)
    (OUT / "results.json").write_text(json.dumps({"meta": meta, "results": results, "raw_runs": runs}, indent=2),
                                      encoding="utf-8")
    (OUT / "report.html").write_text(render_html(results, {i["id"]: i for i in ideas}, meta), encoding="utf-8")

    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        extra = f"  (refined {r['overall']} -> {r['refined_overall']})" if r["refined_overall"] is not None else ""
        print(f"  {mark}  {r['id']}  overall {r['overall']:.2f}  {r['recommendation']:<15}{extra}")
        for c in r["checks"]:
            if not c["pass"]:
                print(f"        x {c['check']}: {c['detail']}")
    n = sum(r["passed"] for r in results)
    print(f"\nOur AI got {n}/{len(results)} as expected.  Report: {OUT / 'report.html'}")
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
