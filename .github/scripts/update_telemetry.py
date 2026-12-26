#!/usr/bin/env python3
"""
Telemetry & Patronage Dashboard Auto-Updater.
Fetches live Livediff repository metrics directly (no pagination loss or
stale hardcoded fallback) and keeps github-metrics.svg, hero-banner.svg,
and README.md synchronized.
"""

from datetime import datetime, timezone
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

OWNER = "SoCkEt7"
FLAGSHIP_REPO = "Livediff"
METRICS_SVG_PATH = "github-metrics.svg"
HERO_SVG_PATH = "hero-banner.svg"
SPONSORS_SVG_PATH = "github-sponsors-card.svg"
BMC_SVG_PATH = "buymeacoffee-card.svg"
README_PATH = "README.md"
TOKEN = os.environ.get("METRICS_TOKEN") or os.environ.get("GITHUB_TOKEN")


def fetch_graphql(query):
    if not TOKEN:
        return None
    req = urllib.request.Request("https://api.github.com/graphql")
    req.add_header("User-Agent", "Telemetry-Updater/2.0")
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Content-Type", "application/json")
    req.data = json.dumps({"query": query}).encode("utf-8")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            if payload.get("errors"):
                print(f"GraphQL errors: {payload['errors']}")
            return payload.get("data")
    except Exception as exc:
        print(f"GraphQL fetch error: {exc}")
        return None


def fetch_json(url):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Telemetry-Updater/2.0")
    req.add_header("Accept", "application/vnd.github.v3+json")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"REST fetch error for {url}: {exc}")
        return None


def fetch_live_metrics():
    """Return a dict of verified live metrics; missing keys remain None."""
    metrics = {
        "livediff_stars": None,
        "livediff_forks": None,
        "private_repos": None,
        "total_repos": None,
        "goal_target": None,
        "goal_percent": None,
    }

    # Direct GraphQL lookup (avoids pagination truncation across 100+ repos)
    gql_query = f"""
    query {{
      repository(owner: "{OWNER}", name: "{FLAGSHIP_REPO}") {{
        stargazerCount
        forkCount
      }}
      viewer {{
        privateRepos: repositories(first: 1, affiliations: [OWNER], isFork: false, privacy: PRIVATE) {{
          totalCount
        }}
        allRepos: repositories(first: 1, affiliations: [OWNER], isFork: false) {{
          totalCount
        }}
        sponsorsListing {{
          activeGoal {{
            targetValue
            percentComplete
          }}
        }}
      }}
    }}
    """
    gql_data = fetch_graphql(gql_query)
    if gql_data:
        repo = gql_data.get("repository") or {}
        if isinstance(repo.get("stargazerCount"), int):
            metrics["livediff_stars"] = repo["stargazerCount"]
        if isinstance(repo.get("forkCount"), int):
            metrics["livediff_forks"] = repo["forkCount"]
        viewer = gql_data.get("viewer") or {}
        priv_count = (viewer.get("privateRepos") or {}).get("totalCount")
        all_count = (viewer.get("allRepos") or {}).get("totalCount")
        if isinstance(priv_count, int) and priv_count > 0:
            metrics["private_repos"] = priv_count
        if isinstance(all_count, int) and all_count > 0:
            metrics["total_repos"] = all_count
        goal = ((viewer.get("sponsorsListing") or {}).get("activeGoal")) or {}
        if isinstance(goal.get("targetValue"), int) and goal["targetValue"] > 0:
            metrics["goal_target"] = goal["targetValue"]
        if isinstance(goal.get("percentComplete"), int) and goal["percentComplete"] >= 0:
            metrics["goal_percent"] = goal["percentComplete"]

    # Direct public REST fallback for flagship repo stats (works without auth)
    if metrics["livediff_stars"] is None or metrics["livediff_forks"] is None:
        rest_repo = fetch_json(f"https://api.github.com/repos/{OWNER}/{FLAGSHIP_REPO}")
        if isinstance(rest_repo, dict):
            if metrics["livediff_stars"] is None and isinstance(rest_repo.get("stargazers_count"), int):
                metrics["livediff_stars"] = rest_repo["stargazers_count"]
            if metrics["livediff_forks"] is None and isinstance(rest_repo.get("forks_count"), int):
                metrics["livediff_forks"] = rest_repo["forks_count"]

    return metrics


def write_xml_if_changed(path, original, updated):
    if updated == original:
        return False
    try:
        ET.fromstring(updated)
    except Exception as exc:
        print(f"XML validation failed for {path}, keeping existing file intact: {exc}")
        return False
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(updated)
    print(f"Updated {path}.")
    return True


def update_metrics_svg(metrics):
    if not os.path.exists(METRICS_SVG_PATH):
        print(f"Warning: {METRICS_SVG_PATH} not found.")
        return False

    with open(METRICS_SVG_PATH, "r", encoding="utf-8") as fh:
        original = fh.read()
    updated = original

    stars = metrics["livediff_stars"]
    if stars is not None:
        updated = re.sub(r"★\s*\d+\+?\s*\(Livediff\)", f"★ {stars} (Livediff)", updated)
        updated = re.sub(
            r"Rust \(Ratatui, Livediff flagship \d+★\)",
            f"Rust (Ratatui, Livediff flagship {stars}★)",
            updated,
        )

    private_repos = metrics["private_repos"]
    if private_repos is not None:
        updated = re.sub(r"\d+ classified repos", f"{private_repos} classified repos", updated)
        updated = re.sub(
            r"Classified enclaves \(\d+ private repositories\)",
            f"Classified enclaves ({private_repos} private repositories)",
            updated,
        )
        updated = re.sub(r"\d+\+ sanitized", f"{private_repos}+ sanitized", updated)

    total_repos = metrics["total_repos"]
    if total_repos is not None:
        updated = re.sub(
            r"Monthly commit trajectory \(all \d+ repositories\)",
            f"Monthly commit trajectory (all {total_repos} repositories)",
            updated,
        )

    return write_xml_if_changed(METRICS_SVG_PATH, original, updated)


def update_hero_svg(metrics):
    if not os.path.exists(HERO_SVG_PATH):
        print(f"Warning: {HERO_SVG_PATH} not found.")
        return False

    with open(HERO_SVG_PATH, "r", encoding="utf-8") as fh:
        original = fh.read()
    updated = original

    stars = metrics["livediff_stars"]
    if stars is not None:
        updated = re.sub(
            r"(<text[^>]*>)\d+★(</text>\s*<text[^>]*>Livediff \(Rust\)</text>)",
            rf"\g<1>{stars}★\g<2>",
            updated,
        )

    private_repos = metrics["private_repos"]
    if private_repos is not None:
        updated = re.sub(
            r"\d+ private repos sanitized",
            f"{private_repos} private repos sanitized",
            updated,
        )

    return write_xml_if_changed(HERO_SVG_PATH, original, updated)


def update_sponsors_svg(metrics):
    if not os.path.exists(SPONSORS_SVG_PATH):
        print(f"Warning: {SPONSORS_SVG_PATH} not found.")
        return False

    with open(SPONSORS_SVG_PATH, "r", encoding="utf-8") as fh:
        original = fh.read()
    updated = original

    stars = metrics["livediff_stars"]
    if stars is not None:
        updated = re.sub(r"Livediff v3\.5\.0 \(\d+★\)", f"Livediff v3.5.0 ({stars}★)", updated)
        updated = re.sub(r"Livediff \(\d+★\)", f"Livediff ({stars}★)", updated)

    target = metrics["goal_target"]
    pct = metrics["goal_percent"]
    if target is not None and pct is not None:
        clamped_pct = max(0, min(100, pct))
        bar_width = max(8, round(868 * clamped_pct / 100))
        updated = re.sub(
            r"goal \$\d+/mo · \d+% funded",
            f"goal ${target}/mo · {pct}% funded",
            updated,
        )
        updated = re.sub(
            r"ACTIVE GOAL · \$\d+/MO",
            f"ACTIVE GOAL · ${target}/MO",
            updated,
        )
        updated = re.sub(
            r"\d+% of \$\d+/mo",
            f"{pct}% of ${target}/mo",
            updated,
        )
        updated = re.sub(
            r'(<rect id="sponsors-goal-bar"[^>]*width=")\d+(")',
            rf"\g<1>{bar_width}\g<2>",
            updated,
        )

    return write_xml_if_changed(SPONSORS_SVG_PATH, original, updated)


def bump_svg_version(content, svg_name, base_tag, expected_suffix, force_bump):
    """Bump SVG cache-buster without reverting an existing -vN suffix on the same day."""
    escaped_name = re.escape(svg_name)
    match = re.search(rf"{escaped_name}\?v=([^\"']+)", content)
    if not match:
        return content
    current_tag = match.group(1)
    has_expected_stars = bool(re.search(rf"{re.escape(expected_suffix)}(?!\d)", current_tag))
    if not force_bump and has_expected_stars:
        return content

    existing_same_base = re.fullmatch(rf"{re.escape(base_tag)}(?:-v(\d+))?", current_tag)
    if existing_same_base:
        next_rev = int(existing_same_base.group(1) or 1) + 1
        new_tag = f"{base_tag}-v{next_rev}"
    else:
        new_tag = base_tag

    return re.sub(
        rf"{escaped_name}\?v=[^\"']+",
        f"{svg_name}?v={new_tag}",
        content,
    )


def update_readme(metrics, metrics_changed, hero_changed, sponsors_changed):
    if not os.path.exists(README_PATH):
        print(f"Warning: {README_PATH} not found.")
        return False

    with open(README_PATH, "r", encoding="utf-8") as fh:
        original = fh.read()
    updated = original

    stars = metrics["livediff_stars"]
    forks = metrics["livediff_forks"]
    if stars is not None:
        updated = re.sub(
            r"Star-Livediff%20\(\d+%E2%98%85\)",
            f"Star-Livediff%20({stars}%E2%98%85)",
            updated,
        )
        if forks is not None:
            updated = re.sub(
                r"\[Livediff \(\d+★ · \d+ forks\)\]",
                f"[Livediff ({stars}★ · {forks} forks)]",
                updated,
            )
            updated = re.sub(
                r"GitHub-\d+%20stars%20%C2%B7%20\d+%20forks",
                f"GitHub-{stars}%20stars%20%C2%B7%20{forks}%20forks",
                updated,
            )
            updated = re.sub(
                r'alt="Livediff: \d+ stars and \d+ forks"',
                f'alt="Livediff: {stars} stars and {forks} forks"',
                updated,
            )

        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        expected_suffix = f"livediff-{stars}"
        base_tag = f"{today}-{expected_suffix}"

        updated = bump_svg_version(updated, "github-metrics.svg", base_tag, expected_suffix, metrics_changed)
        updated = bump_svg_version(updated, "hero-banner.svg", base_tag, expected_suffix, hero_changed)
        updated = bump_svg_version(updated, "github-sponsors-card.svg", base_tag, expected_suffix, sponsors_changed)

    if updated != original:
        with open(README_PATH, "w", encoding="utf-8") as fh:
            fh.write(updated)
        print(f"Updated {README_PATH}.")
        return True
    return False


def validate_bmc_card():
    if not os.path.exists(BMC_SVG_PATH):
        print(f"Warning: {BMC_SVG_PATH} not found.")
        return
    try:
        ET.parse(BMC_SVG_PATH)
        print(f"{BMC_SVG_PATH} successfully verified.")
    except Exception as exc:
        print(f"{BMC_SVG_PATH} XML validation error: {exc}")


def main():
    metrics = fetch_live_metrics()
    print(f"Live telemetry fetched: {metrics}")
    metrics_changed = update_metrics_svg(metrics)
    hero_changed = update_hero_svg(metrics)
    sponsors_changed = update_sponsors_svg(metrics)
    update_readme(metrics, metrics_changed, hero_changed, sponsors_changed)
    validate_bmc_card()


if __name__ == "__main__":
    main()
