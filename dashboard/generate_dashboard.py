"""Generate a self-contained HTML dashboard from the Gold layer.

Reads the curated Gold tables and renders a single static HTML file that
answers the seven business questions (Q1-Q7). No external services, no JS
frameworks, no network calls -- just pandas + the parquet already produced by
`python job.py`. Re-run this any time the pipeline re-runs to refresh the view.

Usage (from the project root):
    python -m dashboard.generate_dashboard
    # or: python dashboard/generate_dashboard.py
    # then open dashboard/dashboard.html in a browser.
"""
from __future__ import annotations

import html
import os
import sys
from datetime import datetime

import pandas as pd

# Allow running as a plain script (python dashboard/generate_dashboard.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _gold_base() -> str:
    """Resolve the Gold layer path the same way the pipeline/notebook do."""
    try:
        from config import CONFIG
        return os.path.join(CONFIG.lake_base, "gold")
    except Exception:
        root = os.getenv("DATA_LAKE_ROOT", "./data-lake")
        return os.path.abspath(os.path.join(root, "gold"))


def _read(base: str, name: str) -> pd.DataFrame:
    path = os.path.join(base, name, "data.parquet")
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Gold table not found: {path}\n"
            "Run the pipeline first:  python job.py --seed"
        )
    return pd.read_parquet(path)


# ---------------------------------------------------------------- rendering ---

def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def kpi_card(value, label, sub) -> str:
    return f"""
    <div class="kpi">
      <div class="kpi-value">{esc(value)}</div>
      <div class="kpi-label">{esc(label)}</div>
      <div class="kpi-sub">{esc(sub)}</div>
    </div>"""


def table(df: pd.DataFrame, columns: list[tuple[str, str]], badge_true: str | None = None) -> str:
    """Render a dataframe as an HTML table.

    columns: list of (df_column, header_label).
    badge_true: if set, cells in that column render bool True as a green pill.
    """
    head = "".join(f"<th>{esc(lbl)}</th>" for _, lbl in columns)
    rows = []
    for _, r in df.iterrows():
        cells = []
        for col, _ in columns:
            val = r[col]
            if badge_true and col == badge_true:
                pill = "yes" if bool(val) else "no"
                cells.append(f'<td><span class="pill pill-{pill}">{pill}</span></td>')
            elif isinstance(val, bool):
                pill = "yes" if val else "no"
                cells.append(f'<td><span class="pill pill-{pill}">{pill}</span></td>')
            else:
                cells.append(f"<td>{esc(val)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def question(qid: str, title: str, desc: str, answer: str, body: str) -> str:
    ans = f'<span class="answer">{esc(answer)}</span>' if answer else ""
    return f"""
    <section class="q">
      <div class="q-head">
        <div><span class="q-id">{esc(qid)}</span><h2>{esc(title)}</h2></div>
        {ans}
      </div>
      <p class="q-desc">{esc(desc)}</p>
      {body}
    </section>"""


def roster_cards(roster: pd.DataFrame) -> str:
    cards = []
    for (tid, tname), grp in roster.groupby(["team_id", "team_name"], sort=True):
        loc = grp["location"].mode().iloc[0] if not grp["location"].mode().empty else ""
        members = []
        for _, m in grp.sort_values(["is_leader", "full_name"], ascending=[False, True]).iterrows():
            leader = '<span class="pill pill-lead">leader</span>' if m["is_leader"] else ""
            nd = '<span class="pill pill-nd">non-direct</span>' if m["employment_type"] == "non-direct" else ""
            members.append(
                f'<li><span class="m-name">{esc(m["full_name"])}</span>'
                f'<span class="m-title">{esc(m["title"])}</span>{leader}{nd}</li>'
            )
        cards.append(f"""
        <div class="team-card">
          <div class="team-card-head">
            <h3>{esc(tname)}</h3>
            <span class="team-meta">{esc(len(grp))} members · {esc(loc)}</span>
          </div>
          <ul class="member-list">{''.join(members)}</ul>
        </div>""")
    return f'<div class="team-grid">{"".join(cards)}</div>'


def build_html(base: str) -> str:
    ba = _read(base, "business_answers").iloc[0]
    roster = _read(base, "team_roster")
    locations = _read(base, "team_locations")
    achievements = _read(base, "team_monthly_achievements")
    metrics = _read(base, "team_metrics")

    # Pretty percentage for ratio.
    m = metrics.copy()
    m["non_direct_pct"] = (m["non_direct_ratio"] * 100).round(0).astype(int).astype(str) + "%"

    def teams_where(col: str) -> str:
        names = metrics.loc[metrics[col] == True, "team_name"].tolist()  # noqa: E712
        return ", ".join(names) if names else "none"

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")

    kpis = "".join([
        kpi_card(ba["total_teams"], "Total teams", "in scope"),
        kpi_card(ba["leader_not_colocated"], "Q4 · Leader not co-located", teams_where("leader_not_colocated")),
        kpi_card(ba["leader_is_non_direct"], "Q5 · Non-direct leader", teams_where("leader_is_non_direct")),
        kpi_card(ba["non_direct_ratio_above_20pct"], "Q6 · Non-direct ratio > 20%", teams_where("non_direct_ratio_above_20pct")),
        kpi_card(ba["reporting_to_org_leader"], "Q7 · Reports to org leader", teams_where("reports_to_org_leader")),
    ])

    q1 = question(
        "Q1", "Who are the members of each team?",
        "One row per (team, member) in team_roster; the team leader is flagged.",
        "", roster_cards(roster))

    q2 = question(
        "Q2", "Where are the teams located?",
        "Team location is the most common member location; leader location shown for comparison.",
        "", table(locations, [
            ("team_name", "Team"), ("team_location", "Team location"),
            ("leader_location", "Leader location"), ("leader_not_colocated", "Leader off-site"),
        ], badge_true="leader_not_colocated"))

    q3 = question(
        "Q3", "Key achievements per team, per month?",
        "Grouped from silver.achievements by (team, month): count, average impact, and the standout item.",
        "", table(achievements.sort_values(["team_name", "month"]), [
            ("team_name", "Team"), ("month", "Month"), ("achievement_count", "# Achievements"),
            ("avg_impact_score", "Avg impact"), ("top_achievement", "Top achievement"),
        ]))

    q4 = question(
        "Q4", "Teams whose leader is not co-located?",
        "Leader's location differs from the team's location.",
        f'{ba["leader_not_colocated"]} teams',
        table(metrics.sort_values("team_id"), [
            ("team_name", "Team"), ("team_location", "Team loc"), ("leader_location", "Leader loc"),
            ("leader_not_colocated", "Not co-located"),
        ], badge_true="leader_not_colocated"))

    q5 = question(
        "Q5", "Teams whose leader is non-direct staff?",
        "Team leader's employment_type is 'non-direct'.",
        f'{ba["leader_is_non_direct"]} teams',
        table(metrics.sort_values("team_id"), [
            ("team_name", "Team"), ("leader_employment_type", "Leader type"),
            ("leader_is_non_direct", "Non-direct leader"),
        ], badge_true="leader_is_non_direct"))

    q6 = question(
        "Q6", "Teams with non-direct ratio above 20%?",
        "Share of non-direct members strictly greater than 20% (exactly 20% is excluded).",
        f'{ba["non_direct_ratio_above_20pct"]} teams',
        table(m.sort_values("team_id"), [
            ("team_name", "Team"), ("member_count", "Members"), ("non_direct_count", "Non-direct"),
            ("non_direct_pct", "Ratio"), ("non_direct_ratio_above_20pct", "> 20%"),
        ], badge_true="non_direct_ratio_above_20pct"))

    q7 = question(
        "Q7", "Teams reporting to an organization leader?",
        "The team's reports_to_employee_id points to an employee flagged is_org_leader.",
        f'{ba["reporting_to_org_leader"]} teams',
        table(metrics.sort_values("team_id"), [
            ("team_name", "Team"), ("reports_to_employee_id", "Reports to (emp id)"),
            ("reports_to_org_leader", "Reports to org leader"),
        ], badge_true="reports_to_org_leader"))

    return _PAGE.format(
        generated=esc(generated), source=esc(base),
        kpis=kpis, q1=q1, q2=q2, q3=q3, q4=q4, q5=q5, q6=q6, q7=q7,
    )


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ACME Team Analytics — Gold Dashboard</title>
<style>
  :root {{
    --bg:#f5f6f8; --panel:#ffffff; --ink:#1a1f2b; --muted:#5b6472; --line:#e6e8ec;
    --accent:#2f6df6; --accent-soft:#e8f0ff; --yes-bg:#e6f6ed; --yes-ink:#1a7f4b;
    --no-bg:#f0f1f3; --no-ink:#8a919e; --lead-bg:#fff3d6; --lead-ink:#9a6b00;
    --nd-bg:#fde8ef; --nd-ink:#b23a6a; --shadow:0 1px 3px rgba(20,24,33,.06),0 6px 20px rgba(20,24,33,.04);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg:#0e1116; --panel:#161b22; --ink:#e8eaed; --muted:#9aa4b2; --line:#262c36;
      --accent:#5b8bff; --accent-soft:#16223c; --yes-bg:#123024; --yes-ink:#4fd18b;
      --no-bg:#1c222b; --no-ink:#7d8896; --lead-bg:#33280a; --lead-ink:#e6b34d;
      --nd-bg:#331523; --nd-ink:#f087af; --shadow:none;
    }}
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
    font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }}
  .wrap {{ max-width:1080px; margin:0 auto; padding:32px 20px 64px; }}
  header.top {{ margin-bottom:24px; }}
  header.top h1 {{ margin:0 0 4px; font-size:26px; letter-spacing:-.02em; }}
  header.top .sub {{ color:var(--muted); font-size:13px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin:22px 0 34px; }}
  .kpi {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 18px; box-shadow:var(--shadow); }}
  .kpi-value {{ font-size:34px; font-weight:700; letter-spacing:-.03em; }}
  .kpi-label {{ font-size:12.5px; font-weight:600; margin-top:2px; }}
  .kpi-sub {{ font-size:11.5px; color:var(--muted); margin-top:4px; }}
  section.q {{ background:var(--panel); border:1px solid var(--line); border-radius:14px;
    padding:20px 22px; margin-bottom:18px; box-shadow:var(--shadow); }}
  .q-head {{ display:flex; align-items:flex-start; justify-content:space-between; gap:16px; }}
  .q-id {{ display:inline-block; font-size:11px; font-weight:700; color:var(--accent);
    background:var(--accent-soft); padding:2px 8px; border-radius:999px; margin-bottom:6px; }}
  .q-head h2 {{ margin:0; font-size:18px; letter-spacing:-.01em; }}
  .q-desc {{ color:var(--muted); font-size:13px; margin:4px 0 14px; }}
  .answer {{ white-space:nowrap; font-size:13px; font-weight:700; color:var(--ink);
    background:var(--accent-soft); border:1px solid var(--line); padding:6px 12px; border-radius:999px; }}
  .table-wrap {{ overflow-x:auto; -webkit-overflow-scrolling:touch; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
  th,td {{ text-align:left; padding:9px 12px; border-bottom:1px solid var(--line); white-space:nowrap; }}
  th {{ font-size:11.5px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); font-weight:600; }}
  tbody tr:last-child td {{ border-bottom:none; }}
  .pill {{ display:inline-block; font-size:11px; font-weight:700; padding:2px 9px; border-radius:999px; }}
  .pill-yes {{ background:var(--yes-bg); color:var(--yes-ink); }}
  .pill-no {{ background:var(--no-bg); color:var(--no-ink); }}
  .pill-lead {{ background:var(--lead-bg); color:var(--lead-ink); margin-left:8px; }}
  .pill-nd {{ background:var(--nd-bg); color:var(--nd-ink); margin-left:6px; }}
  .team-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:14px; }}
  .team-card {{ border:1px solid var(--line); border-radius:12px; padding:14px 16px; background:var(--bg); }}
  .team-card-head {{ display:flex; align-items:baseline; justify-content:space-between; margin-bottom:8px; }}
  .team-card-head h3 {{ margin:0; font-size:15px; }}
  .team-meta {{ font-size:11.5px; color:var(--muted); }}
  .member-list {{ list-style:none; margin:0; padding:0; }}
  .member-list li {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; padding:5px 0; border-top:1px solid var(--line); }}
  .member-list li:first-child {{ border-top:none; }}
  .m-name {{ font-weight:600; font-size:13.5px; }}
  .m-title {{ font-size:12px; color:var(--muted); }}
  footer {{ color:var(--muted); font-size:12px; margin-top:28px; text-align:center; }}
</style>
</head>
<body>
  <div class="wrap">
    <header class="top">
      <h1>ACME Team Analytics — Gold Dashboard</h1>
      <div class="sub">Seven business questions answered from the Gold layer · generated {generated} · source: {source}</div>
    </header>
    <div class="kpis">{kpis}</div>
    {q1}{q2}{q3}{q4}{q5}{q6}{q7}
    <footer>Read-only view generated from <code>data-lake/gold</code>. Re-run <code>python job.py</code> then regenerate to refresh.</footer>
  </div>
</body>
</html>"""


def main() -> int:
    base = _gold_base()
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
    html_str = build_html(base)
    with open(out, "w") as fh:
        fh.write(html_str)
    print(f"Wrote dashboard -> {out}")
    print(f"Source Gold layer: {base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
