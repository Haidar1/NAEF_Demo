"""HTML report from stored analyses. Every table carries its provenance banner: simulated data is never presented as results."""
import html, json
from datetime import datetime, timezone
f = lambda v, d=3: "n/a" if v is None else (f"{v:.{d}g}" if isinstance(v, float) else str(v))
e = html.escape

def table(head, rows):
    return "<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows) + "</table>"

def build(exp, stats, val, warnings):
    prov = ", ".join(stats["provenance"]) if stats else "unknown"
    simulated = any(p in ("simulated", "demo") for p in (stats or {}).get("provenance", [])) or bool(warnings)
    h = [f"<h1>Network-Aware Energy-efficient Framework report: {e(exp['name'])}</h1><p>Experiment {exp['experiment_id']}, mode <b>{e(exp['mode'])}</b>, seed {exp['master_seed']}, {exp['replicates']} replicates, generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}.</p>"]
    if simulated:
        h.append("<div class='warn'><b>SIMULATED / DEMONSTRATION DATA.</b> Network is virtual, power and prices are placeholders"
                 + (": " + "; ".join(e(w) for w in warnings) if warnings else "") + ". These numbers are not thesis results.</div>")
    h.append(f"<p>Provenance of run data: <b>{e(prov)}</b>. Cloud energy is <i>estimated</i> from a linear power model, never measured on a VM. e_occ includes idle power for the time the resource is held (ADR 0001-A); e_active has the idle baseline subtracted.</p>")
    if stats:
        h.append("<h2>1. Energy, response time and cost (median over replicates)</h2>")
        h.append(table(["Workload", "Profile", "Config", "E_occ J/inf [low-high]", "E_active J/inf", "Resp. mean ms", "p95 ms", "USD/1000", "NGN/1000", "Within limit"],
                       [[c["w"], c["p"], c["c"], f"{f(c['e_occ'])} [{f(c['e_low'])}-{f(c['e_high'])}]", f(c["e_active"]), f(c["rt_mean"], 4), f(c["rt_p95"], 4), f(c["usd"]), f(c["ngn"]), "yes" if c["feasible"] else "NO"] for c in stats["cells"]]))
        h.append("<h2>2. Hypotheses</h2>")
        h1 = stats["H1"]; h.append(f"<h3>H1 profile effect on energy (C1): {'supported' if h1['supported'] else 'not supported'}</h3>" +
                                   table(["Workload", "Friedman chi2", "p (Holm)", "Kendall W [95% CI]", "Kruskal p"], [[t["w"], f(t["friedman_chi2"]), f(t["p_holm"]), f"{f(t['kendall_w'])} [{f(t['w_ci95'][0])}-{f(t['w_ci95'][1])}]", f(t["kruskal_p"])] for t in h1["tests"]]))
        h.append("<h4>Aligned rank transform ANOVA (A = profile, B = configuration)</h4>" + table(["Workload", "Effect", "F", "p"], [[w, k, f(v["F"]), f(v["p"])] for w, d in stats["ART"].items() for k, v in d.items()]))
        h2 = stats["H2"]; h.append(f"<h3>H2 degraded profiles, quantised/batched vs default: {h2['n_supported']} of {h2['n']} comparisons supported (energy lower, within limit and accuracy floor)</h3>" +
                                   table(["Workload", "Profile", "Config", "Median saving", "p (Holm)", "r_rb [95% CI]", "Within limit", "Supported"],
                                         [[t["w"], t["p"], t["c"], f"{100*t['median_saving']:.1f}%", f(t["p_holm"]), f"{f(t['r_rb'])} [{f(t['r_ci95'][0])}, {f(t['r_ci95'][1])}]", t["within_limit"], t["supported"]] for t in h2["tests"]]))
        h3 = stats["H3"]; h.append(f"<h3>H3 energy-optimal configuration changes with the network: {'supported' if h3['supported'] else 'not supported'}</h3>")
        for w, x in h3["crossovers"].items():
            h.append(f"<p><b>{w}</b> best feasible by profile: " + ", ".join(f"{p}={x['best'][p]}" for p in x["profiles"]) + "</p>" +
                     (table(["From", "To", "Between", "Severity index", "95% bootstrap band"], [[q["from"], q["to"], "-".join(q["between"]), f(q["severity"], 5), "n/a" if not q["ci95"] else f"{f(q['ci95'][0],5)}-{f(q['ci95'][1],5)}"] for q in x["points"]]) if x["points"] else "<p>no crossover</p>"))
        h.append("<h2>3. Sensitivity</h2>" + table(["Scenario", "Median USD/1000 (cheapest feasible)"], [[s["scenario"], f(s["median_usd_1000"])] for s in stats["sensitivity"]["pricing_scenarios"]]))
        h.append(table(["Electricity", "Tariff NGN/kWh", "Median NGN/1000 (C1)"], [[k, v["tariff_ngn_kwh"], f(v["median_ngn_per_1000_C1"])] for k, v in stats["sensitivity"]["electricity"].items()]))
    if val:
        h.append(f"<h2>4. Network-Aware Energy-efficient Framework validation (H4)</h2><p>Train replicates 1-{val['train_replicates']}, test {val['test_replicates'][0]}-{val['test_replicates'][-1]}. Regret = extra energy over the oracle (relative).</p>")
        for scheme in ("held_out", "leave_one_profile_out", "dynamic"):
            h.append(f"<h3>{scheme}</h3>" + table(["Strategy", "Mean regret", "Median regret", "Selection accuracy", "Limit breach rate"], [[s, f"{100*v['mean_regret_rel']:.1f}%", f"{100*v['median_regret_rel']:.1f}%", f"{100*v['selection_accuracy']:.0f}%" if scheme != "dynamic" else "n/a", f"{100*v['limit_breach_rate']:.1f}%"] for s, v in val[scheme].items()]))
        o = val["overhead"]; h.append(f"<p>Decision overhead: mean {o['mean_pct_of_rt']:.3f}% of response time (max {o['max_pct_of_rt']:.2f}%), target below 5%: <b>{'met' if o['met'] else 'NOT met'}</b>. Mean decision {o['mean_decision_ms']:.2f} ms.</p>")
        h.append("<h3>Paired Wilcoxon on regret (one-sided, Holm; the test specified in the proposal) with the mean difference as a supplement</h3><p>The rank test ignores magnitude: many tiny losses by Network-Aware Energy-efficient Framework can outweigh a few large losses by the fixed configuration. Both views are shown; neither is hidden. The best single configuration is chosen per workload, a stronger baseline than one global configuration.</p>" + table(["Scheme", "A", "B", "n", "p (Holm)", "r_rb", "Median diff", "Mean diff [95% CI]"], [[t["scheme"], t["a"], t["b"], t["n"], f(t["p_holm"]), f(t["r_rb"]), f(t["median_diff"]), f"{f(t['mean_diff'])} [{f(t['mean_diff_ci95'][0])}, {f(t['mean_diff_ci95'][1])}]"] for t in val["H4_tests"]]))
        h.append(f"<p>H4 regret lower than best single configuration: <b>{val['H4']['regret_lower_than_best_single']}</b>; overhead target: <b>{val['H4']['overhead_ok']}</b>.</p>")
    h.append("<h2>Limitations</h2><p>Emulated networks approximate field conditions; cloud energy is estimated; results depend on the models, serving engine, hardware and region. See docs/adr/0001-interpretations.md.</p>")
    css = "body{font:14px/1.5 system-ui;max-width:1100px;margin:20px auto;padding:0 12px}table{border-collapse:collapse;margin:8px 0;font-size:12px}td,th{border:1px solid #bbb;padding:3px 6px;text-align:right}th{background:#eef}.warn{background:#fff1c9;border:1px solid #c9a227;padding:8px;margin:8px 0}"
    return f"<!doctype html><meta charset='utf-8'><title>Network-Aware Energy-efficient Framework report</title><style>{css}</style>" + "".join(h)
