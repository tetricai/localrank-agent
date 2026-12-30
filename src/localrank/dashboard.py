"""Render an offline HTML report. All model and website data stays in text nodes."""

from html import escape

from . import insights

LABELS = {
    "calls": "More calls",
    "visits": "Store visits",
    "visibility": "Search visibility",
}

STYLE = """
*{box-sizing:border-box}
:root{--ink:#162f2b;--muted:#526b65;--line:#dce5de;--green:#08674e;--lime:#d5f68a}
body{margin:0;background:#f4f6f2;color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;overflow-wrap:anywhere}
header{background:#103b32;color:white}
.wrap{width:min(1120px,92%);margin:auto}
nav,.row,.group,summary,.filters,.brand{display:flex;align-items:center;gap:12px}
nav,.row,.group{justify-content:space-between}
nav{height:72px}
.brand{font-size:20px;font-weight:700;letter-spacing:-.6px}
.logo{display:flex;align-items:end;gap:3px;transform:skew(-10deg)}
.logo i{background:var(--lime);width:6px;height:12px;border-radius:2px}
.logo i+i{height:19px}.logo i:last-child{height:26px}
button{font:inherit;font-weight:600;cursor:pointer;color:inherit;background:none;border:0;padding:8px 14px;border-radius:8px;font-size:13px}
#print{background:var(--lime);color:var(--ink)}
button:hover,summary:hover{filter:brightness(.93);text-decoration:underline}
button:focus-visible,summary:focus-visible{outline:3px solid #ea9f35}
h1,h2,p{margin:0}
h1{font-size:clamp(30px,4vw,44px);letter-spacing:-.045em;line-height:1.16;margin:6px 0}
h2{font-size:21px;letter-spacing:-.6px}
small,p,.muted,footer{color:var(--muted)}
small{font-size:13px}
.intro{margin:32px 0 25px}
.kicker,th{font:600 11px/1.5 ui-monospace,monospace;letter-spacing:1.4px;text-transform:uppercase;color:var(--green)}
.grid{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,3fr);gap:20px}
section{padding:25px;background:white;border:1px solid var(--line);border-radius:18px;min-width:0}
.facts{margin-top:26px;padding-top:20px;border-top:1px solid var(--line)}
.facts p{margin-top:12px;font-size:14px}.facts b{display:block;color:var(--ink)}
.ring{margin:22px auto;position:relative;width:156px;height:156px;display:grid;place-items:center;text-align:center}
.ring svg{position:absolute;width:100%;inset:0;transform:rotate(-90deg)}
.ring b{display:block;font-size:50px;letter-spacing:-3px;line-height:1.1}
.group{font-size:14px;margin:12px 0 5px}
.track{height:7px;border-radius:6px;background:#e9efeb;overflow:hidden}
.track div{background:#148061;height:100%;border-radius:6px}
details{border-top:1px solid var(--line)}
summary{list-style:none;cursor:pointer;padding:16px 0;font-weight:650;font-size:16px}
summary::-webkit-details-marker{display:none}
summary:after{content:'+';margin-left:auto;color:var(--muted);font-size:20px}
details[open] summary:after{content:'−'}
.number,.pill{font-size:12px;color:#94480c;background:#fff0d8;padding:4px 9px;border-radius:6px;white-space:nowrap;font-weight:600}
.pill.ok{background:#e1f4e9;color:var(--green)}
.plan>p{margin:4px 0 17px;font-size:14px}
.task{padding:0 0 17px 44px;font-size:14px}
.task p{margin-bottom:10px}
label{display:inline-flex;align-items:center;gap:6px;color:var(--green);cursor:pointer;font-weight:600}
input{width:16px;height:16px;margin:0;accent-color:var(--green)}
details:has(input:checked) .number{background:#e1f4e9;color:var(--green)}
aside{padding:13px 16px;background:#eff7ee;border-radius:10px;margin:12px 0}
.notice{background:#fff0d8}
.evidence{margin:20px auto}
.filters{gap:3px;background:#f0f4ef;padding:4px;border-radius:11px}
.filters button[aria-pressed=true]{background:var(--ink);color:white}
table{border-spacing:0;width:100%;margin-top:18px;text-align:left;table-layout:fixed}
th,td{padding:13px 8px}td{border-top:1px solid var(--line);font-size:14px}
th:nth-child(1){width:24%}th:nth-child(2){width:17%}th:nth-child(3){width:12%}
td:last-child{color:var(--muted)}
footer{padding:0 0 32px;font-size:13px}
@media(max-width:780px){
.grid{grid-template-columns:1fr}.row{flex-wrap:wrap}section{padding:19px}
.filters button{padding:7px 9px}.brand{font-size:17px}
thead{display:none}tr{display:flex;align-items:center;gap:10px;flex-wrap:wrap;border-top:1px solid var(--line);padding:15px 0}
td{display:block;padding:0;border:none}td:first-child{margin-right:auto;font-weight:600}td:last-child{width:100%}
.task{padding-left:0}.intro{margin:23px 0}nav{height:62px}
}
[hidden]{display:none}
@media print{
body,header{background:white;color:black}.wrap{width:100%}
button,.filters{display:none}.grid{display:block}
section,details,tr{break-inside:avoid}tr[hidden]{display:table-row}
section{margin:10px 0;padding:14px}.ring{width:110px;height:110px}.ring b{font-size:32px}
}
"""
SCRIPT = """
const tasks = [...document.querySelectorAll('input[type=checkbox]')];
function update(){
  document.getElementById('progress').textContent = tasks.filter(t=>t.checked).length+' of '+tasks.length+' done';
}
tasks.forEach(t=>t.addEventListener('change',update));
update();
const filters = document.querySelectorAll('[data-filter]');
filters.forEach(b=>b.addEventListener('click',()=>{
  filters.forEach(f=>f.setAttribute('aria-pressed',String(f===b)));
  document.querySelectorAll('.evidence tbody tr').forEach(r=>{
    r.hidden = b.dataset.filter!=='all' && r.dataset.status!==b.dataset.filter;
  });
}));
let closed=[];
window.addEventListener('beforeprint',()=>{
  closed=[...document.querySelectorAll('details:not([open])')];
  closed.forEach(d=>d.open=true);
});
window.addEventListener('afterprint',()=>closed.forEach(d=>d.open=false));
document.getElementById('print').onclick=()=>window.print();
"""


def render(report):
    work = report["plan"]
    business = report["business"]
    name = escape(business["name"] or "Business name unconfirmed")
    source = escape(" · ".join(filter(None, [business["city"], report["url"]])))
    score = report["score"]
    checks = report["checks"]
    passed = sum(c["passed"] for c in checks)
    goal = LABELS[work["goal"]]
    planner = {
        "model": "AI priorities",
        "hybrid": "AI + goal rules",
        "rules": "Rule-based priorities",
    }[work["planner"]]
    tasks = []
    for i, t in enumerate(work["tasks"], 1):
        draft = ""
        if "draft" in t:
            draft = f"<aside><b>AI draft · verify before publishing</b><br>{escape(t['draft'])}</aside>"
        tasks.append(f"""<details {"open" if i == 1 or draft else ""}>
        <summary><span class="number">{i:02}</span>{escape(t["check"])}</summary>
        <div class="task"><p>{escape(t["action"])}</p>{draft}
        <p><b>Verify</b> · {escape(t["verify"])}</p>
        <label><input type="checkbox" autocomplete="off">Mark complete</label></div></details>""")
    if "warning" in work:
        tasks.insert(0, f'<aside class="notice">{escape(work["warning"])}</aside>')
    groups = {
        "Business details": {
            "Business phone",
            "Address or service area",
            "Business identity",
            "Local business markup",
        },
        "Page content": {
            "Local relevance",
            "Page title",
            "Main heading",
            "Search snippet",
        },
        "Technical setup": {"Indexing directive", "Canonical link", "Mobile viewport"},
    }
    bars = []
    for label, names in groups.items():
        n = sum(c["passed"] for c in checks if c["name"] in names)
        bars.append(
            f'<div class="group">{label}<b>{n} / {len(names)}</b></div><div class="track"><div style="width:{100 * n / len(names)}%"></div></div>'
        )
    rows = []
    for c in checks:
        ok = c["passed"]
        rows.append(f"""<tr data-status="{"pass" if ok else "review"}"><td>{escape(c["name"])}</td>
        <td><span class="pill {"ok" if ok else ""}">{"Passed" if ok else "Review"}</span></td>
        <td>{c["weight"] if ok else 0}/{c["weight"]}</td><td>{escape(c["evidence"] if ok else c["fix"])}</td></tr>""")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{name} · LocalRank audit</title><style>{STYLE}{insights.STYLE}</style></head>
<body><header><nav class="wrap"><div class="brand"><span class="logo" aria-hidden="true"><i></i><i></i><i></i></span>LocalRank Agent</div>
<button id="print">Print / Save PDF</button></nav></header>
<main class="wrap"><div class="intro"><div class="kicker">Local SEO audit</div>
<h1>{name}</h1><p>{source}</p></div>
{insights.insights(report)}
<div class="grid"><section><div class="row"><h2>Page score</h2><small>{passed} of {len(checks)} passed</small></div>
<div class="ring"><svg aria-hidden="true" viewBox="0 0 100 100" fill="none" stroke-width="8">
<circle cx="50" cy="50" r="45" stroke="#e9efeb"/>
<circle cx="50" cy="50" r="45" stroke="#11785b" stroke-linecap="round" pathLength="100" stroke-dasharray="{score} 100"/></svg>
<div><b>{score}</b><small>out of 100</small></div></div>
{"".join(bars)}
<div class="facts"><div class="kicker">Extracted details</div>
<p>Phone detected<b>{escape(business["phone"] or "Unconfirmed")}</b></p>
<p>Address or service area<b>{escape(business["location"] or "Unconfirmed")}</b></p>
</div></section>
<section class="plan"><div class="row"><h2>Action plan</h2><small id="progress" aria-live="polite"></small></div>
<p>{goal} · {planner}</p>{"".join(tasks) or "No failed checks to schedule."}</section></div>
<section class="evidence"><div class="row"><h2>Audit evidence</h2><div class="filters" role="group" aria-label="Filter checks">
<button data-filter="all" aria-pressed="true">All {len(checks)}</button>
<button data-filter="review" aria-pressed="false">Review {len(checks) - passed}</button>
<button data-filter="pass" aria-pressed="false">Passed {passed}</button></div></div>
<table><thead><tr><th>Check</th><th>Status</th><th>Points</th><th>Evidence or next step</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></section>
<footer>Points reflect this page’s HTML only. Task progress resets on reload. Rerun the audit after making changes to update the score.</footer></main>
<script>{SCRIPT}</script></body></html>
"""
