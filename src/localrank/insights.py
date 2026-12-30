"""Comparison panels shared by the web and offline reports."""

from html import escape

STYLE = """
.bench{margin-bottom:20px}
.bench h2{margin-bottom:5px}
.bench .hint{font-size:14px}
.bars{margin:19px 0;display:grid;gap:15px}
.compare-row{display:grid;grid-template-columns:minmax(120px,30%) 1fr 45px 65px;align-items:center;gap:13px}
.compare-row strong{font-size:19px;text-align:right}
.compare-row .track{height:12px}.compare-row .track div{background:#83bcb0}
.compare-row:first-child .track div{background:#096749}
.compare-row b,.compare-row small{display:block}
.compare-row small{font-size:12px}
.bench .delta{text-align:right;font-size:13px;color:var(--muted)}
.bench summary{font-size:14px}
.bench .matrix{overflow:auto}
.bench .matrix table{margin:0 0 16px;table-layout:auto;min-width:520px}
.bench .matrix th{width:auto}
.bench .matrix td{color:var(--ink)}
.listrow{display:grid;grid-template-columns:1fr 2fr 2fr 1fr;gap:12px;align-items:center;padding:14px 0;border-bottom:1px solid var(--line);font-size:14px}
.listrow:last-child{border:0}.listrow span:last-child{justify-self:end}
.listrow small{display:block;font-size:12px}
@media(max-width:780px){
.compare-row{grid-template-columns:1fr 40px 62px;gap:5px}
.compare-row .track{grid-row:2;grid-column:1/-1;height:8px}
.listrow{grid-template-columns:1fr 1fr}.listrow span:last-child{grid-column:2;grid-row:1}.listrow b{grid-column:1;grid-row:1}
.bench .matrix thead{display:table-header-group}
.bench .matrix tr{display:table-row}.bench .matrix td{display:table-cell;width:auto;padding:8px}
}
@media print{.bench{break-inside:auto}.bench .matrix{overflow:visible}.bench .matrix table{min-width:0}.bench td,.bench th{font-size:11px}}
"""


def comparison(report):
    comp = report["comparison"]
    peers = comp["peers"]
    lead = report["business"]["name"] or "Your page"
    hint = "Fictional sample · " if comp["demo"] else ""
    hint += (
        "Each bar shows a page score out of 100. Differences are relative to your page."
    )
    out = [
        '<section class="bench"><h2>Competitor comparison</h2>',
        f'<p class="hint">{hint}</p><div class="bars">',
    ]
    primary = {
        "name": lead,
        "url": report["url"],
        "score": report["score"],
        "checks": {c["name"]: c["passed"] for c in report["checks"]},
    }
    for row in [primary, *peers]:
        delta = "Your page" if row is primary else f"{row['delta']:+d} pts"
        out.append(f"""<div class="compare-row"><div><b>{escape(row["name"])}</b><small>{escape(row["url"])}</small></div>
        <div class="track"><div style="width:{row["score"]}%"></div></div><strong>{row["score"]}</strong>
        <span class="delta">{delta}</span></div>""")
    out.append("</div>")
    for item in comp["skipped"]:
        out.append(
            f'<aside class="notice">Skipped {escape(item["url"])} · {item["reason"]}</aside>'
        )
    if peers:
        if comp["gaps"]:
            top = comp["gaps"][0]
            out.append(
                f"<aside><b>{top['check']} · {top['peers']} of {len(peers)} competitors passed</b><br>{escape(top['fix'])}</aside>"
            )
        else:
            out.append(
                "<aside>No competitor passed a check that your page missed.</aside>"
            )
        if comp["strengths"]:
            out.append(
                '<p class="hint">Only your page passed · '
                + ", ".join(comp["strengths"])
                + "</p>"
            )
        if not report["business"]["city"]:
            out.append(
                '<p class="hint">No common city supplied. Each page uses its own location when available.</p>'
            )
        out.append(
            '<details><summary>Compare all 11 checks</summary><div class="matrix"><table><thead><tr><th>Check</th><th>Your page</th>'
        )
        out.extend("<th>" + escape(peer["name"]) + "</th>" for peer in peers)
        out.append("</tr></thead><tbody>")
        for name in primary["checks"]:
            out.append(f"<tr><td>{escape(name)}</td>")
            for site in [primary, *peers]:
                status = (
                    '<span class="pill ok">Pass</span>'
                    if site["checks"][name]
                    else '<span class="pill">Review</span>'
                )
                out.append(f"<td>{status}</td>")
            out.append("</tr>")
        out.append("</tbody></table></div></details>")
    out.append("</section>")
    return "".join(out)


def listing_panel(listing):
    rows = listing["rows"]
    matches = sum(r["status"] == "Match" for r in rows)
    out = ['<section class="bench"><h2>Google listing check</h2>']
    if "warning" in listing:
        out.append('<aside class="notice">' + escape(listing["warning"]) + "</aside>")
    else:
        out.append(
            f'<p class="hint">{listing["source"]} · {matches} of {len(rows)} fields match. Missing data stays unverified. Review differences before making changes.</p>'
        )
        for row in rows:
            tone = "ok" if row["status"] == "Match" else ""
            out.append(f"""<div class="listrow"><b>{row["field"]}</b>
            <div><small>Website</small>{escape(row["site"]) or "—"}</div>
            <div><small>Listing</small>{escape(row["listing"]) or "—"}</div>
            <span class="pill {tone}">{row["status"]}</span></div>""")
        if any(r["status"] == "Review" for r in rows):
            out.append(
                "<aside>Check the official business details and any tracking numbers. Confirm that both sources refer to the same branch.</aside>"
            )
        out.extend(
            "<small>" + escape(credit) + "</small>"
            for credit in listing.get("credits", [])
        )
    out.append("</section>")
    return "".join(out)


def insights(report):
    return (comparison(report) if "comparison" in report else "") + (
        listing_panel(report["listing"]) if "listing" in report else ""
    )
