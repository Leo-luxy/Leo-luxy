#!/usr/bin/env python3
"""GitHub 主页 Bento 极简风格 SVG 卡片生成器。

仅依赖 Python 3 标准库，支持通过 GitHub GraphQL API、REST API 降级
或本地 JSON 快照渲染亮/暗双模式 `bento-light.svg` 与 `bento-dark.svg`。
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# 常见编程语言兜底配色（当接口未返回颜色时使用）
DEFAULT_LANG_COLORS = {
    "Python": "#3572A5",
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "HTML": "#e34c26",
    "CSS": "#663399",
    "Ruby": "#701516",
    "Shell": "#89e051",
    "Go": "#00ADD8",
    "Rust": "#dea584",
    "TeX": "#3D6117",
}

FONT_STACK = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
)

THEMES: dict[str, dict[str, str]] = {
    "light": {
        "card_bg_start": "#ffffff",
        "card_bg_end": "#f8fafc",
        "card_border": "#e2e8f0",
        "divider": "#e2e8f0",
        "text_primary": "#0f172a",
        "text_secondary": "#475569",
        "text_muted": "#64748b",
        "pill_bg": "#f8fafc",
        "pill_border": "#e2e8f0",
        "pill_text": "#334155",
        "badge_bg": "#eff6ff",
        "badge_border": "#bfdbfe",
        "badge_text": "#2563eb",
        "accent": "#2563eb",
        "accent_soft": "#93c5fd",
        "status_dot": "#10b981",
        "bar_bg": "#e2e8f0",
        "grid_line": "#e2e8f0",
        "area_top_opacity": "0.24",
        "area_bottom_opacity": "0.02",
        "dot_ring": "#ffffff",
    },
    "dark": {
        "card_bg_start": "#161b22",
        "card_bg_end": "#131820",
        "card_border": "#30363d",
        "divider": "#262c36",
        "text_primary": "#f0f6fc",
        "text_secondary": "#c9d1d9",
        "text_muted": "#8b949e",
        "pill_bg": "#21262d",
        "pill_border": "#30363d",
        "pill_text": "#c9d1d9",
        "badge_bg": "#172554",
        "badge_border": "#1e40af",
        "badge_text": "#93c5fd",
        "accent": "#60a5fa",
        "accent_soft": "#3b82f6",
        "status_dot": "#34d399",
        "bar_bg": "#21262d",
        "grid_line": "#262c36",
        "area_top_opacity": "0.32",
        "area_bottom_opacity": "0.02",
        "dot_ring": "#161b22",
    },
}

# GraphQL 查询：刻意不包含 email 字段，避免默认 GITHUB_TOKEN 出现权限不足报错
GRAPHQL_QUERY = """
query ($login: String!) {
  user(login: $login) {
    login
    name
    bio
    location
    websiteUrl
    repositories(
      first: 100
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
      orderBy: {field: UPDATED_AT, direction: DESC}
    ) {
      totalCount
      nodes {
        name
        description
        url
        stargazerCount
        primaryLanguage {
          name
          color
        }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def estimate_text_width(text: str, font_size: float, bold: bool = False) -> float:
    """按字符类型估算渲染宽度，用于精确计算 SVG 标签与胶囊坐标。"""
    weight_factor = 1.04 if bold else 1.0
    total = 0.0
    for ch in text:
        code = ord(ch)
        if code > 0x2E80:
            # 中日韩宽字符
            total += font_size * 1.0
        elif ch in "ijlI.,:;!'|` ":
            total += font_size * 0.31
        elif ch in "mwMW@#%&":
            total += font_size * 0.84
        elif ch.isupper():
            total += font_size * 0.66
        elif ch.isdigit():
            total += font_size * 0.56
        elif ch in "-_/\\()[]{}·":
            total += font_size * 0.42
        else:
            total += font_size * 0.54
    return total * weight_factor


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: int = 20,
) -> Any:
    """发起 HTTP JSON 请求并解析响应。"""
    req_headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Leo-luxy-profile-generator",
    }
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_graphql(username: str, token: str) -> dict[str, Any]:
    """通过 GitHub GraphQL API 获取用户仓库与贡献日历数据。"""
    result = _http_json(
        "https://api.github.com/graphql",
        method="POST",
        headers={"Authorization": f"Bearer {token}"},
        payload={"query": GRAPHQL_QUERY, "variables": {"login": username}},
    )
    if result.get("errors"):
        raise RuntimeError(f"GraphQL errors: {result['errors']}")
    if not result.get("data", {}).get("user"):
        raise RuntimeError(f"User {username!r} not found in GraphQL response")
    return result


def fetch_rest_fallback(username: str, token: str | None) -> dict[str, Any]:
    """当无可用 Token 或 GraphQL 失败时，降级使用 GitHub REST API。"""
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    user_info = _http_json(f"https://api.github.com/users/{username}", headers=headers)
    repos_raw = _http_json(
        f"https://api.github.com/users/{username}/repos?per_page=100&type=owner&sort=updated",
        headers=headers,
    )

    repo_nodes: list[dict[str, Any]] = []
    for repo in repos_raw:
        if repo.get("fork") or repo.get("private"):
            continue
        langs_map = _http_json(repo["languages_url"], headers=headers)
        edges = [
            {
                "size": size,
                "node": {
                    "name": lang_name,
                    "color": DEFAULT_LANG_COLORS.get(lang_name, "#64748b"),
                },
            }
            for lang_name, size in sorted(
                langs_map.items(), key=lambda kv: kv[1], reverse=True
            )
        ]
        primary = repo.get("language")
        repo_nodes.append(
            {
                "name": repo["name"],
                "description": repo.get("description"),
                "url": repo.get("html_url"),
                "stargazerCount": repo.get("stargazers_count", 0),
                "primaryLanguage": (
                    {
                        "name": primary,
                        "color": DEFAULT_LANG_COLORS.get(primary, "#64748b"),
                    }
                    if primary
                    else None
                ),
                "languages": {"edges": edges},
            }
        )

    # REST API 不暴露完整贡献日历，用公开事件构建近期每周活跃度近似曲线
    events = _http_json(
        f"https://api.github.com/users/{username}/events/public?per_page=100",
        headers=headers,
    )
    today = dt.datetime.now(dt.timezone.utc).date()
    day_counts: dict[dt.date, int] = {}
    for ev in events:
        created = ev.get("created_at", "")
        if not created:
            continue
        ev_date = dt.date.fromisoformat(created[:10])
        day_counts[ev_date] = day_counts.get(ev_date, 0) + 1

    start_date = today - dt.timedelta(days=364)
    weeks: list[dict[str, Any]] = []
    cur = start_date
    while cur <= today:
        days_list = []
        for _ in range(7):
            if cur > today:
                break
            days_list.append(
                {
                    "date": cur.isoformat(),
                    "contributionCount": day_counts.get(cur, 0),
                }
            )
            cur += dt.timedelta(days=1)
        weeks.append({"contributionDays": days_list})

    return {
        "data": {
            "user": {
                "login": user_info.get("login", username),
                "name": user_info.get("name") or username,
                "bio": user_info.get("bio") or "",
                "location": user_info.get("location"),
                "websiteUrl": user_info.get("blog"),
                "repositories": {
                    "totalCount": user_info.get("public_repos", len(repo_nodes)),
                    "nodes": repo_nodes,
                },
                "contributionsCollection": {
                    "contributionCalendar": {
                        "totalContributions": sum(day_counts.values()),
                        "weeks": weeks,
                    }
                },
            }
        }
    }


def load_github_data(
    username: str, input_json: Path | None
) -> tuple[dict[str, Any], str]:
    """按优先级加载 GitHub 数据：本地快照 -> GraphQL -> REST API。"""
    if input_json is not None:
        with input_json.open("r", encoding="utf-8") as f:
            return json.load(f), "GitHub API"

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if token:
        try:
            return fetch_graphql(username, token), "GitHub GraphQL API"
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] GraphQL failed ({exc}), falling back to REST API", file=sys.stderr)

    return fetch_rest_fallback(username, token or None), "GitHub REST API"


def compute_metrics(
    raw_data: dict[str, Any], config: dict[str, Any]
) -> dict[str, Any]:
    """汇总语言分布、贡献总数、活跃天数与最近周次曲线。"""
    user = raw_data["data"]["user"]
    repos_info = user["repositories"]
    exclude_set = {name.lower() for name in config.get("exclude_language_repos", [])}

    lang_totals: dict[str, dict[str, Any]] = {}
    counted_repos = 0
    for repo in repos_info.get("nodes", []):
        if repo.get("name", "").lower() in exclude_set:
            continue
        edges = repo.get("languages", {}).get("edges", [])
        if edges:
            counted_repos += 1
        for edge in edges:
            size = int(edge.get("size", 0))
            node = edge.get("node", {})
            lang_name = node.get("name")
            if not lang_name or size <= 0:
                continue
            color = node.get("color") or DEFAULT_LANG_COLORS.get(lang_name, "#64748b")
            if lang_name not in lang_totals:
                lang_totals[lang_name] = {"name": lang_name, "size": 0, "color": color}
            lang_totals[lang_name]["size"] += size

    total_bytes = sum(item["size"] for item in lang_totals.values())
    sorted_langs = sorted(
        lang_totals.values(), key=lambda x: x["size"], reverse=True
    )[:6]
    languages = [
        {
            "name": item["name"],
            "size": item["size"],
            "pct": (item["size"] / total_bytes * 100.0) if total_bytes > 0 else 0.0,
            "color": item["color"],
        }
        for item in sorted_langs
    ]

    calendar = user["contributionsCollection"]["contributionCalendar"]
    weeks = calendar.get("weeks", [])
    total_contributions = int(calendar.get("totalContributions", 0))

    active_days = 0
    latest_date = ""
    weekly_totals: list[int] = []
    for week in weeks:
        days = week.get("contributionDays", [])
        week_sum = 0
        for day in days:
            count = int(day.get("contributionCount", 0))
            week_sum += count
            if count > 0:
                active_days += 1
            date_str = day.get("date", "")
            if date_str > latest_date:
                latest_date = date_str
        weekly_totals.append(week_sum)

    cadence_weeks = max(4, int(config.get("cadence_weeks", 16)))
    weekly_series = weekly_totals[-cadence_weeks:]
    if not weekly_series:
        weekly_series = [0] * cadence_weeks

    synced_date = latest_date or dt.datetime.now(dt.timezone.utc).date().isoformat()

    return {
        "public_repos": int(repos_info.get("totalCount", counted_repos)),
        "counted_repos": counted_repos or int(repos_info.get("totalCount", 0)),
        "languages": languages,
        "total_contributions": total_contributions,
        "active_days": active_days,
        "weekly_series": weekly_series,
        "synced_date": synced_date,
    }


def build_smooth_paths(
    values: list[int],
    x0: float,
    y0: float,
    width: float,
    height: float,
) -> tuple[str, str, float, float]:
    """根据周贡献序列生成平滑三次贝塞尔曲线路径与面积填充路径。"""
    n = len(values)
    max_val = max(values) if values else 1
    if max_val <= 0:
        max_val = 1

    # 顶部预留少量空间，避免波峰贴边
    y_top = y0 + 4.0
    y_bottom = y0 + height - 2.0
    usable_h = y_bottom - y_top

    points: list[tuple[float, float]] = []
    step_x = width / max(1, n - 1)
    for idx, val in enumerate(values):
        px = x0 + idx * step_x
        py = y_bottom - (val / max_val) * usable_h
        points.append((px, py))

    if len(points) == 1:
        px, py = points[0]
        line_d = f"M {px:.2f} {py:.2f} L {x0 + width:.2f} {py:.2f}"
        area_d = (
            f"M {px:.2f} {y_bottom:.2f} L {px:.2f} {py:.2f} "
            f"L {x0 + width:.2f} {py:.2f} L {x0 + width:.2f} {y_bottom:.2f} Z"
        )
        return line_d, area_d, px, py

    # Catmull-Rom 转 Cubic Bezier，并将控制点 y 值钳制在区间内避免单调区域下探过冲
    line_parts = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else points[i + 1]

        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = p1[1] + (p2[1] - p0[1]) / 6.0
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = p2[1] - (p3[1] - p1[1]) / 6.0

        seg_min_y = min(p1[1], p2[1])
        seg_max_y = max(p1[1], p2[1])
        c1y = max(y_top, min(y_bottom, max(seg_min_y - 2.0, min(seg_max_y + 2.0, c1y))))
        c2y = max(y_top, min(y_bottom, max(seg_min_y - 2.0, min(seg_max_y + 2.0, c2y))))

        line_parts.append(
            f"C {c1x:.2f} {c1y:.2f}, {c2x:.2f} {c2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}"
        )

    line_d = " ".join(line_parts)
    area_d = (
        f"{line_d} L {points[-1][0]:.2f} {y_bottom:.2f} "
        f"L {points[0][0]:.2f} {y_bottom:.2f} Z"
    )
    return line_d, area_d, points[-1][0], points[-1][1]


def render_svg(
    theme_name: str,
    config: dict[str, Any],
    metrics: dict[str, Any],
    source_label: str,
) -> str:
    """渲染指定主题（light/dark）的完整 Bento 卡片 SVG 字符串。"""
    t = THEMES[theme_name]
    esc = lambda s: html.escape(str(s), quote=True)

    username = config.get("username", "Leo-luxy")
    display_name = config.get("display_name", username)
    affiliation = config.get("affiliation", "").upper()
    badge_label = config.get("badge_label", f"github.com/{username}")
    headline = config.get("headline", "")
    bio = config.get("bio", "")
    tech_stack = config.get("tech_stack", [])

    # Hero 卡片右上角徽章尺寸估算
    badge_text = f"{badge_label} ↗"
    badge_w = math.ceil(estimate_text_width(badge_text, 11.5, bold=True) + 22)
    badge_x = 836 - 24 - badge_w
    badge_y = 20

    # 姓名与 @username 定位
    name_x = 28
    name_y = 70
    name_w = estimate_text_width(display_name, 27.0, bold=True)
    handle_x = name_x + name_w + 10.0

    # 技术栈胶囊排布
    pills_svg: list[str] = []
    cur_x = 28.0
    pill_y = 132.0
    pill_h = 26.0
    max_x = 812.0
    for item in tech_stack:
        label = item.get("label", "")
        dot_color = item.get("color", t["accent"])
        label_w = estimate_text_width(label, 11.5, bold=False)
        pill_w = math.ceil(12 + 7 + 7 + label_w + 12)
        if cur_x + pill_w > max_x:
            break
        pills_svg.append(
            f'<g transform="translate({cur_x:.1f}, {pill_y:.1f})">'
            f'<rect width="{pill_w}" height="{pill_h}" rx="13" fill="{t["pill_bg"]}" stroke="{t["pill_border"]}" stroke-width="1" />'
            f'<circle cx="14" cy="{pill_h / 2:.1f}" r="3.5" fill="{esc(dot_color)}" />'
            f'<text x="23" y="17" font-family="{FONT_STACK}" font-size="11.5" font-weight="500" fill="{t["pill_text"]}">{esc(label)}</text>'
            f"</g>"
        )
        cur_x += pill_w + 8.0

    # Code Distribution 卡片数据
    langs = metrics["languages"]
    bar_x = 26.0
    bar_y = 254.0
    bar_w = 366.0
    bar_h = 8.0
    bar_segments: list[str] = []
    if langs:
        total_pct = sum(l["pct"] for l in langs) or 100.0
        seg_x = bar_x
        for idx, lang in enumerate(langs):
            if idx == len(langs) - 1:
                seg_w = max(0.0, (bar_x + bar_w) - seg_x)
            else:
                seg_w = max(4.0, (lang["pct"] / total_pct) * bar_w)
            bar_segments.append(
                f'<rect x="{seg_x:.2f}" y="{bar_y:.1f}" width="{seg_w:.2f}" height="{bar_h:.1f}" fill="{esc(lang["color"])}" />'
            )
            seg_x += seg_w
    else:
        bar_segments.append(
            f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{t["bar_bg"]}" />'
        )

    # 语言图例（2 列 × 最多 3 行）
    legend_svg: list[str] = []
    col_x = [26.0, 218.0]
    col_w = 174.0
    row_y0 = 281.0
    row_step = 18.0
    for idx, lang in enumerate(langs[:6]):
        row = idx // 2
        col = idx % 2
        lx = col_x[col]
        ly = row_y0 + row * row_step
        pct_str = f'{lang["pct"]:.1f}%'
        legend_svg.append(
            f'<circle cx="{lx + 4:.1f}" cy="{ly - 3.5:.1f}" r="3.5" fill="{esc(lang["color"])}" />'
            f'<text x="{lx + 13:.1f}" y="{ly:.1f}" font-family="{FONT_STACK}" font-size="11.5" font-weight="600" fill="{t["text_primary"]}">{esc(lang["name"])}</text>'
            f'<text x="{lx + col_w:.1f}" y="{ly:.1f}" text-anchor="end" font-family="{FONT_STACK}" font-size="11.5" font-weight="500" fill="{t["text_muted"]}">{pct_str}</text>'
        )

    # Engineering Activity 卡片数据与曲线
    line_d, area_d, last_x, last_y = build_smooth_paths(
        metrics["weekly_series"], x0=450.0, y0=286.0, width=362.0, height=34.0
    )

    recent_label = "Recent"
    cadence_label = "Cadence"
    cadence_x = 812.0
    recent_x = cadence_x - estimate_text_width(cadence_label, 11.5, bold=True) - 7.0

    # 3 项指标横向排布
    stat_items = [
        (str(metrics["total_contributions"]), "Contributions"),
        (str(metrics["active_days"]), "Active Days"),
        (str(metrics["public_repos"]), "Public Repos"),
    ]
    stats_svg: list[str] = []
    stat_xs = [450.0, 574.0, 698.0]
    for sx, (val_str, lbl_str) in zip(stat_xs, stat_items):
        stats_svg.append(
            f'<text x="{sx:.1f}" y="254" font-family="{FONT_STACK}" font-size="21" font-weight="700" fill="{t["text_primary"]}">{esc(val_str)}</text>'
            f'<text x="{sx:.1f}" y="270" font-family="{FONT_STACK}" font-size="10.5" font-weight="500" fill="{t["text_muted"]}">{esc(lbl_str)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="840" height="364" viewBox="0 0 840 364" role="img" aria-label="{esc(display_name)} GitHub Bento Overview">
  <defs>
    <linearGradient id="card-bg-{theme_name}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{t["card_bg_start"]}" />
      <stop offset="100%" stop-color="{t["card_bg_end"]}" />
    </linearGradient>
    <linearGradient id="area-grad-{theme_name}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{t["accent"]}" stop-opacity="{t["area_top_opacity"]}" />
      <stop offset="100%" stop-color="{t["accent"]}" stop-opacity="{t["area_bottom_opacity"]}" />
    </linearGradient>
    <clipPath id="lang-bar-clip-{theme_name}">
      <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" />
    </clipPath>
  </defs>

  <!-- 卡片 1：顶部个人名片 -->
  <rect x="4" y="4" width="832" height="172" rx="16" fill="url(#card-bg-{theme_name})" stroke="{t["card_border"]}" stroke-width="1" />
  <circle cx="32" cy="31" r="4" fill="{t["status_dot"]}" />
  <text x="43" y="34.5" font-family="{FONT_STACK}" font-size="10.5" font-weight="600" letter-spacing="1.2" fill="{t["text_muted"]}">{esc(affiliation)}</text>

  <g transform="translate({badge_x}, {badge_y})">
    <rect width="{badge_w}" height="24" rx="12" fill="{t["badge_bg"]}" stroke="{t["badge_border"]}" stroke-width="1" />
    <text x="{badge_w / 2:.1f}" y="15.5" text-anchor="middle" font-family="{FONT_STACK}" font-size="11.5" font-weight="600" fill="{t["badge_text"]}">{esc(badge_text)}</text>
  </g>

  <text x="{name_x}" y="{name_y}" font-family="{FONT_STACK}" font-size="27" font-weight="700" fill="{t["text_primary"]}">{esc(display_name)}</text>
  <text x="{handle_x:.1f}" y="{name_y - 1}" font-family="{FONT_STACK}" font-size="14" font-weight="500" fill="{t["text_muted"]}">@{esc(username)}</text>
  <text x="28" y="95" font-family="{FONT_STACK}" font-size="14" font-weight="600" fill="{t["text_primary"]}">{esc(headline)}</text>
  <text x="28" y="116" font-family="{FONT_STACK}" font-size="12.5" font-weight="400" fill="{t["text_muted"]}">{esc(bio)}</text>
  {"".join(pills_svg)}

  <!-- 卡片 2：代码语言分布 -->
  <rect x="4" y="188" width="410" height="172" rx="16" fill="url(#card-bg-{theme_name})" stroke="{t["card_border"]}" stroke-width="1" />
  <text x="26" y="217" font-family="{FONT_STACK}" font-size="15.5" font-weight="700" fill="{t["text_primary"]}">Code Distribution</text>
  <text x="392" y="217" text-anchor="end" font-family="{FONT_STACK}" font-size="11.5" font-weight="500" fill="{t["text_muted"]}">{metrics["counted_repos"]} public repos</text>
  <text x="26" y="236" font-family="{FONT_STACK}" font-size="11.5" font-weight="400" fill="{t["text_muted"]}">Weighted by codebase size across owned repositories</text>

  <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" fill="{t["bar_bg"]}" />
  <g clip-path="url(#lang-bar-clip-{theme_name})">
    {"".join(bar_segments)}
  </g>
  {"".join(legend_svg)}

  <line x1="26" y1="330" x2="392" y2="330" stroke="{t["divider"]}" stroke-width="1" />
  <text x="26" y="347" font-family="{FONT_STACK}" font-size="10.5" font-weight="500" fill="{t["text_muted"]}">Source: {esc(source_label)}</text>
  <text x="392" y="347" text-anchor="end" font-family="{FONT_STACK}" font-size="10.5" font-weight="500" fill="{t["text_muted"]}">Synced {esc(metrics["synced_date"])}</text>

  <!-- 卡片 3：工程活跃度与近期曲线 -->
  <rect x="426" y="188" width="410" height="172" rx="16" fill="url(#card-bg-{theme_name})" stroke="{t["card_border"]}" stroke-width="1" />
  <text x="450" y="217" font-family="{FONT_STACK}" font-size="15.5" font-weight="700" fill="{t["text_primary"]}">Engineering Activity</text>
  <text x="{recent_x:.1f}" y="217" text-anchor="end" font-family="{FONT_STACK}" font-size="11.5" font-weight="600" fill="{t["accent"]}">{recent_label}</text>
  <text x="{cadence_x:.1f}" y="217" text-anchor="end" font-family="{FONT_STACK}" font-size="11.5" font-weight="500" fill="{t["text_muted"]}">{cadence_label}</text>

  {"".join(stats_svg)}

  <line x1="450" y1="294" x2="812" y2="294" stroke="{t["grid_line"]}" stroke-width="1" stroke-dasharray="3 3" />
  <line x1="450" y1="318" x2="812" y2="318" stroke="{t["grid_line"]}" stroke-width="1" />
  <path d="{area_d}" fill="url(#area-grad-{theme_name})" />
  <path d="{line_d}" fill="none" stroke="{t["accent"]}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
  <circle cx="{last_x:.2f}" cy="{last_y:.2f}" r="4.2" fill="{t["accent"]}" stroke="{t["dot_ring"]}" stroke-width="2" />

  <line x1="450" y1="330" x2="812" y2="330" stroke="{t["divider"]}" stroke-width="1" />
  <text x="450" y="347" font-family="{FONT_STACK}" font-size="10.5" font-weight="500" fill="{t["text_muted"]}">Weekly commit &amp; push cadence</text>
  <text x="812" y="347" text-anchor="end" font-family="{FONT_STACK}" font-size="10.5" font-weight="500" fill="{t["text_muted"]}">UTC · Auto-updated</text>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 GitHub 主页 Bento SVG 卡片")
    parser.add_argument("--config", default="profile.json", help="个人配置 JSON 路径")
    parser.add_argument("--output-dir", default="assets", help="SVG 输出目录")
    parser.add_argument("--input-json", default=None, help="可选：本地 GitHub 数据快照路径")
    args = parser.parse_args()

    config_path = Path(args.config)
    with config_path.open("r", encoding="utf-8") as f:
        config = json.load(f)

    username = config["username"]
    input_path = Path(args.input_json) if args.input_json else None
    raw_data, source_label = load_github_data(username, input_path)
    metrics = compute_metrics(raw_data, config)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for theme_name in ("light", "dark"):
        svg_text = render_svg(theme_name, config, metrics, source_label)
        out_file = out_dir / f"bento-{theme_name}.svg"
        out_file.write_text(svg_text, encoding="utf-8")
        print(f"Generated {out_file} ({len(svg_text)} bytes)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
