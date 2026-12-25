#!/usr/bin/env python3
"""Generate MSA545 GitHub profile SVG dashboard and sync README direct links.

Zero third-party dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
SVG_PATH = ASSETS_DIR / "profile-dashboard.svg"
STATE_PATH = ASSETS_DIR / "state.json"
README_PATH = ROOT / "README.md"

GITHUB_USER = "MSA545"
HF_USER = "MSA545"
HF_MAX_MODELS = 5

# Curated active repositories shown in the left column.
REPOS: list[dict[str, Any]] = [
    {
        "repo": "MSA545/RUST-serve",
        "label": "RUST-serve",
        "desc": "Auto-swap llama.cpp router & egui telemetry",
        "fallback_tag": "Rust",
        "lang_short": "Rust",
    },
    {
        "repo": "MSA545/omp-temporal-awareness-extension",
        "label": "omp-temporal-awareness",
        "desc": "KV-cache temporal & tool telemetry for OMP",
        "fallback_tag": "ext",
        "lang_short": "TS",
    },
    {
        "repo": "MSA545/kadalplayer-enhanced",
        "label": "kadalplayer-enhanced",
        "desc": "DLSS upscale & frame-gen video player",
        "fallback_tag": "RTX",
        "lang_short": "C++",
    },
    {
        "repo": "ChanCmp/EmbeVasive",
        "label": "ChanCmp/EmbeVasive",
        "desc": "Embedded & IoT tooling utilities",
        "fallback_tag": None,
        "lang_short": "JS",
    },
]

# Palette: GitHub Dark + warm bone-white ("putih tulang") & graphite monochrome.
C_CARD_BG = "#161b22"
C_INNER_BG = "#0d1117"
C_BORDER = "#30363d"
C_DIVIDER = "#21262d"
C_FG = "#e6edf3"
C_MUTED = "#8b949e"
C_SUBTLE = "#6e7681"
C_BONE = "#e8e3d5"
C_BONE_PILL_BG = "#232528"
C_TRACK = "#21262d"

BAR_SHADES = [
    "#e8e3d5",  # #1 warm bone white
    "#cfc9b9",  # #2 soft ivory
    "#b8b2a3",  # #3 warm parchment
    "#a19c8e",  # #4 stone graphite
    "#8b867a",  # #5 muted graphite
]

DOT_SHADES = [
    "#e8e3d5",
    "#c9c3b4",
    "#a8a397",
    "#8b867a",
]

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

HF_SKIP_PREFIXES = (
    "region:",
    "license:",
    "arxiv:",
    "base_model:",
    "dataset:",
    "eval:",
    "doi:",
)
HF_SKIP_EXACT = {
    "endpoints_compatible",
    "autotrain_compatible",
    "text-generation-inference",
    "transformers",
    "safetensors",
    "pytorch",
    "custom_code",
    "conversational",
    "text-generation",
    "preset",
    "en",
    "id",
}
HF_NORMALIZE = {
    "gguf": "GGUF",
    "llama-cpp": "llama.cpp",
    "llama.cpp": "llama.cpp",
    "24gb-vram": "24GB VRAM",
    "uncensored": "uncensored",
}


def get_github_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        out = subprocess.check_output(
            ["gh", "auth", "token"], stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip()
        return out or None
    except Exception:
        return None


def fetch_json(url: str, headers: dict[str, str] | None = None) -> Any:
    req_headers = {"User-Agent": "MSA545-profile-sync/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fmt_short_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        parsed = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return parsed.strftime("%b ") + str(parsed.day)
    except ValueError:
        return ""


def fetch_repos(gh_token: str | None) -> list[dict[str, Any]]:
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    results: list[dict[str, Any]] = []
    for item in REPOS:
        full_name = item["repo"]
        repo_data: dict[str, Any] = {}
        try:
            repo_data = fetch_json(
                f"https://api.github.com/repos/{full_name}", headers=headers
            )
        except urllib.error.URLError as exc:
            print(f"[warn] failed to fetch repo {full_name}: {exc}", file=sys.stderr)

        latest_tag: str | None = None
        try:
            rel = fetch_json(
                f"https://api.github.com/repos/{full_name}/releases/latest",
                headers=headers,
            )
            tag = rel.get("tag_name")
            if isinstance(tag, str) and tag.strip():
                latest_tag = tag.strip()
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                print(
                    f"[warn] failed to fetch release for {full_name}: {exc}",
                    file=sys.stderr,
                )
        except urllib.error.URLError as exc:
            print(
                f"[warn] failed to fetch release for {full_name}: {exc}",
                file=sys.stderr,
            )

        stars = int(repo_data.get("stargazers_count") or 0)
        pushed = fmt_short_date(repo_data.get("pushed_at"))
        lang = item["lang_short"] or (repo_data.get("language") or "")
        url = repo_data.get("html_url") or f"https://github.com/{full_name}"

        if latest_tag:
            badge = latest_tag
            badge_emphasis = True
        elif item["fallback_tag"]:
            badge = str(item["fallback_tag"])
            badge_emphasis = False
        elif stars > 0:
            badge = f"★ {stars}"
            badge_emphasis = False
        else:
            badge = lang or "repo"
            badge_emphasis = False

        results.append(
            {
                "repo": full_name,
                "label": item["label"],
                "desc": item["desc"],
                "badge": badge,
                "badge_emphasis": badge_emphasis,
                "lang": lang,
                "pushed": pushed,
                "stars": stars,
                "url": url,
            }
        )
    return results


def clean_hf_tags(raw_tags: list[str], model_short: str) -> list[str]:
    lower_name = model_short.lower()
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in raw_tags or []:
        t = raw.strip()
        tl = t.lower()
        if not tl or tl in HF_SKIP_EXACT:
            continue
        if any(tl.startswith(p) for p in HF_SKIP_PREFIXES):
            continue
        display = HF_NORMALIZE.get(tl, t)
        key = display.lower()
        if key in seen:
            continue
        # Avoid redundant tag that just repeats a token already prominent unless it's key arch
        if key in ("reinav5", "inkling2_loop") and key in lower_name:
            continue
        seen.add(key)
        cleaned.append(display)

    # Timsort is stable: prioritize key format/runtime/hardware tags first.
    def priority(tag: str) -> int:
        tl = tag.lower()
        if tl == "gguf":
            return 0
        if tl == "llama.cpp":
            return 1
        if "vram" in tl:
            return 2
        if tl == "image-text-to-text":
            return 3
        return 4

    cleaned.sort(key=priority)
    return cleaned[:3]


def fetch_hf_models() -> dict[str, Any]:
    q = urllib.parse.urlencode(
        {"author": HF_USER, "sort": "downloads", "direction": "-1", "limit": 100}
    )
    url = f"https://huggingface.co/api/models?{q}"
    raw = fetch_json(url)
    if not isinstance(raw, list):
        raw = []

    models: list[dict[str, Any]] = []
    for m in raw:
        mid = str(m.get("id") or "").strip()
        if not mid:
            continue
        short = mid.split("/", 1)[-1]
        dl = int(m.get("downloads") or 0)
        likes = int(m.get("likes") or 0)
        tags = clean_hf_tags(m.get("tags") or [], short)
        models.append(
            {
                "id": mid,
                "short": short,
                "downloads": dl,
                "likes": likes,
                "tags": tags,
                "url": f"https://huggingface.co/{mid}",
            }
        )

    # Strictly sort by downloads descending (tie-break likes desc, then id asc).
    models.sort(key=lambda x: (-x["downloads"], -x["likes"], x["id"].lower()))
    total_dl = sum(m["downloads"] for m in models)
    return {
        "total_models": len(models),
        "total_downloads": total_dl,
        "top_models": models[:HF_MAX_MODELS],
    }


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def est_mono_width(text: str, font_size: float) -> float:
    return len(text) * font_size * 0.61


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


def render_svg(
    repos: list[dict[str, Any]],
    hf_data: dict[str, Any],
    synced_label: str,
) -> str:
    width = 880
    pad_x = 18
    gap = 14
    col_w = (width - gap) // 2  # 433 each

    top_h = 46
    panels_y = top_h + 14

    top_models: list[dict[str, Any]] = hf_data["top_models"]
    total_models: int = hf_data["total_models"]
    total_dl: int = hf_data["total_downloads"]
    overflow_count = max(0, total_models - len(top_models))

    # Compute dynamic panel height so both columns always align cleanly.
    header_h = 42
    repo_row_h = 62
    left_needed = header_h + len(repos) * repo_row_h + 14

    model_row_h = 84
    overflow_h = 24 if overflow_count > 0 else 0
    runtime_h = 46
    right_needed = header_h + max(1, len(top_models)) * model_row_h + overflow_h + runtime_h + 6

    panel_h = max(left_needed, right_needed)
    total_h = panels_y + panel_h

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{total_h}" '
        f'viewBox="0 0 {width} {total_h}" role="img" '
        f'aria-label="MSA545 software releases and Hugging Face GGUF weights">',
        "  <style>",
        f"    .sans {{ font-family: {FONT_SANS}; }}",
        f"    .mono {{ font-family: {FONT_MONO}; }}",
        "  </style>",
    ]

    # --- Top compact identity & sync spec bar ---
    lines.append(
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{top_h - 1}" rx="8" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{pad_x}" y="28" class="mono" font-size="13.5" font-weight="700" fill="{C_FG}">{GITHUB_USER}</text>'
    )
    lines.append(
        f'  <line x1="84" y1="15" x2="84" y2="31" stroke="{C_BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="98" y="28" class="mono" font-size="12" fill="{C_MUTED}">Windows · CUDA · Rust · C++ · TypeScript</text>'
    )
    sync_summary = f"{len(repos)} active · {total_dl:,} HF dl · synced {synced_label}"
    dot_x = width - pad_x - len(sync_summary) * 11.5 * 0.555 - 10
    lines.append(
        f'  <circle cx="{dot_x:.1f}" cy="24" r="3.2" fill="{C_BONE}"/>'
    )
    lines.append(
        f'  <text x="{width - pad_x}" y="28" text-anchor="end" class="mono" font-size="11.5" fill="{C_BONE}">{esc(sync_summary)}</text>'
    )

    # --- Left Panel: SOFTWARE RELEASES ---
    lx = 0
    lines.append(
        f'  <rect x="{lx + 0.5}" y="{panels_y + 0.5}" width="{col_w - 1}" height="{panel_h - 1}" rx="8" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{lx + pad_x}" y="{panels_y + 26}" class="mono" font-size="11.5" font-weight="700" '
        f'letter-spacing="0.4" fill="{C_FG}">SOFTWARE RELEASES</text>'
    )
    lines.append(
        f'  <text x="{lx + col_w - pad_x}" y="{panels_y + 26}" text-anchor="end" class="mono" '
        f'font-size="10.5" fill="{C_SUBTLE}">TAG / UPDATED</text>'
    )
    lines.append(
        f'  <line x1="{lx + 1}" y1="{panels_y + header_h}" x2="{lx + col_w - 1}" y2="{panels_y + header_h}" '
        f'stroke="{C_DIVIDER}" stroke-width="1"/>'
    )

    for idx, r in enumerate(repos):
        ry = panels_y + header_h + 10 + idx * repo_row_h
        dot_color = DOT_SHADES[idx % len(DOT_SHADES)]

        lines.append(
            f'  <circle cx="{lx + pad_x + 4}" cy="{ry + 13}" r="3.5" fill="{dot_color}"/>'
        )
        lines.append(
            f'  <text x="{lx + pad_x + 16}" y="{ry + 17}" class="sans" font-size="13.5" font-weight="600" '
            f'fill="{C_FG}">{esc(truncate(r["label"], 28))}</text>'
        )

        # Right-aligned release/status pill
        badge = r["badge"]
        pw = max(36, int(est_mono_width(badge, 10.5)) + 16)
        px = lx + col_w - pad_x - pw
        stroke = C_BONE if r["badge_emphasis"] else C_BORDER
        fill_pill = C_BONE_PILL_BG if r["badge_emphasis"] else C_INNER_BG
        text_color = C_BONE if r["badge_emphasis"] else C_MUTED
        lines.append(
            f'  <rect x="{px}" y="{ry + 3}" width="{pw}" height="20" rx="4" '
            f'fill="{fill_pill}" stroke="{stroke}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{px + pw / 2:.1f}" y="{ry + 16.5}" text-anchor="middle" class="mono" '
            f'font-size="10.5" fill="{text_color}">{esc(badge)}</text>'
        )

        # Second row: description + lang/date
        meta = f'{r["lang"]} · {r["pushed"]}' if r["pushed"] else r["lang"]
        lines.append(
            f'  <text x="{lx + pad_x + 16}" y="{ry + 38}" class="sans" font-size="11.5" '
            f'fill="{C_MUTED}">{esc(truncate(r["desc"], 43))}</text>'
        )
        lines.append(
            f'  <text x="{lx + col_w - pad_x}" y="{ry + 38}" text-anchor="end" class="mono" '
            f'font-size="10.5" fill="{C_SUBTLE}">{esc(meta)}</text>'
        )

        if idx < len(repos) - 1:
            div_y = ry + repo_row_h - 8
            lines.append(
                f'  <line x1="{lx + pad_x}" y1="{div_y}" x2="{lx + col_w - pad_x}" y2="{div_y}" '
                f'stroke="{C_DIVIDER}" stroke-width="1"/>'
            )

    # --- Right Panel: GGUF WEIGHTS (HF) ---
    rx = col_w + gap
    lines.append(
        f'  <rect x="{rx + 0.5}" y="{panels_y + 0.5}" width="{col_w - 1}" height="{panel_h - 1}" rx="8" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{rx + pad_x}" y="{panels_y + 26}" class="mono" font-size="11.5" font-weight="700" '
        f'letter-spacing="0.4" fill="{C_FG}">GGUF WEIGHTS (HF)</text>'
    )

    dl_badge = f"{total_dl:,} DL"
    dl_pw = max(56, int(est_mono_width(dl_badge, 10.5)) + 16)
    dl_px = rx + col_w - pad_x - dl_pw
    lines.append(
        f'  <rect x="{dl_px}" y="{panels_y + 11}" width="{dl_pw}" height="20" rx="4" '
        f'fill="{C_BONE_PILL_BG}" stroke="{C_BONE}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{dl_px + dl_pw / 2:.1f}" y="{panels_y + 24.5}" text-anchor="middle" class="mono" '
        f'font-size="10.5" font-weight="600" fill="{C_BONE}">{esc(dl_badge)}</text>'
    )
    lines.append(
        f'  <line x1="{rx + 1}" y1="{panels_y + header_h}" x2="{rx + col_w - 1}" y2="{panels_y + header_h}" '
        f'stroke="{C_DIVIDER}" stroke-width="1"/>'
    )

    bar_w = col_w - pad_x * 2
    if not top_models:
        lines.append(
            f'  <text x="{rx + pad_x}" y="{panels_y + header_h + 32}" class="sans" font-size="12" '
            f'fill="{C_MUTED}">No public Hugging Face models found.</text>'
        )
    else:
        for idx, m in enumerate(top_models):
            my = panels_y + header_h + 12 + idx * model_row_h
            shade = BAR_SHADES[idx % len(BAR_SHADES)]

            stats_txt = f'{m["downloads"]:,} dl · ♥ {m["likes"]}'
            lines.append(
                f'  <text x="{rx + pad_x}" y="{my + 13}" class="sans" font-size="13" font-weight="600" '
                f'fill="{C_FG}">{esc(truncate(m["short"], 30))}</text>'
            )
            lines.append(
                f'  <text x="{rx + col_w - pad_x}" y="{my + 13}" text-anchor="end" class="mono" '
                f'font-size="11" fill="{C_MUTED}">{esc(stats_txt)}</text>'
            )

            # Bone-white horizontal download-share meter bar
            bar_y = my + 24
            lines.append(
                f'  <rect x="{rx + pad_x}" y="{bar_y}" width="{bar_w}" height="6" rx="3" fill="{C_TRACK}"/>'
            )
            if total_dl > 0 and m["downloads"] > 0:
                ratio = m["downloads"] / total_dl
                fill_w = max(12, min(bar_w, round(bar_w * ratio)))
                lines.append(
                    f'  <rect x="{rx + pad_x}" y="{bar_y}" width="{fill_w}" height="6" rx="3" fill="{shade}"/>'
                )

            # Tag pills
            tx = rx + pad_x
            ty = my + 38
            max_tx = rx + col_w - pad_x
            for tag in m["tags"]:
                tw = int(est_mono_width(tag, 10)) + 14
                if tx + tw > max_tx:
                    break
                lines.append(
                    f'  <rect x="{tx}" y="{ty}" width="{tw}" height="18" rx="4" '
                    f'fill="{C_INNER_BG}" stroke="{C_BORDER}" stroke-width="1"/>'
                )
                lines.append(
                    f'  <text x="{tx + tw / 2:.1f}" y="{ty + 12.5}" text-anchor="middle" class="mono" '
                    f'font-size="10" fill="{C_MUTED}">{esc(tag)}</text>'
                )
                tx += tw + 6

            if idx < len(top_models) - 1:
                div_y = my + model_row_h - 10
                lines.append(
                    f'  <line x1="{rx + pad_x}" y1="{div_y}" x2="{rx + col_w - pad_x}" y2="{div_y}" '
                    f'stroke="{C_DIVIDER}" stroke-width="1"/>'
                )

    if overflow_count > 0:
        ov_y = panels_y + header_h + 12 + len(top_models) * model_row_h + 4
        lines.append(
            f'  <text x="{rx + pad_x}" y="{ov_y}" class="mono" font-size="10.5" fill="{C_SUBTLE}">'
            f'+ {overflow_count} more on huggingface.co/{HF_USER} (top {HF_MAX_MODELS} by downloads)</text>'
        )

    # Bottom pinned runtime footer inside right panel
    rt_top = panels_y + panel_h - runtime_h
    lines.append(
        f'  <line x1="{rx + 1}" y1="{rt_top}" x2="{rx + col_w - 1}" y2="{rt_top}" '
        f'stroke="{C_DIVIDER}" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{rx + pad_x}" y="{rt_top + 27}" class="mono" font-size="10.5" fill="{C_SUBTLE}">TARGET RUNTIME:</text>'
    )
    lines.append(
        f'  <text x="{rx + pad_x + 106}" y="{rt_top + 27}" class="mono" font-size="11" fill="{C_FG}">llama.cpp · CUDA · Windows x64</text>'
    )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def update_readme_links(repos: list[dict[str, Any]], hf_data: dict[str, Any]) -> None:
    if not README_PATH.exists():
        return
    content = README_PATH.read_text(encoding="utf-8")

    repo_links = " · ".join(
        f'<a href="{esc(r["url"])}">{esc(r["label"])}</a>' for r in repos
    )
    model_links_list = [
        f'<a href="{esc(m["url"])}">{esc(m["short"])}</a>' for m in hf_data["top_models"]
    ]
    model_links_list.append(
        f'<a href="https://huggingface.co/{HF_USER}">All on HF ({hf_data["total_models"]})</a>'
    )
    model_links = " · ".join(model_links_list)

    block = (
        "<!-- AUTO-LINKS:START -->\n"
        '<p align="center">\n'
        f"  <sub><b>Repos:</b> {repo_links}</sub><br>\n"
        f"  <sub><b>Weights:</b> {model_links}</sub><br>\n"
        f"  <sub><a href=\"https://github.com/{GITHUB_USER}\">github.com/{GITHUB_USER}</a> · "
        f"<a href=\"https://huggingface.co/{HF_USER}\">huggingface.co/{HF_USER}</a> · "
        f"<a href=\"https://ewing.loc.cc\">ewing.loc.cc</a> · "
        f"<a href=\"https://instagram.com/syart.sixty\">@syart.sixty</a></sub>\n"
        "</p>\n"
        "<!-- AUTO-LINKS:END -->"
    )

    new_content = re.sub(
        r"<!-- AUTO-LINKS:START -->.*?<!-- AUTO-LINKS:END -->",
        block,
        content,
        flags=re.DOTALL,
    )
    if new_content != content:
        README_PATH.write_text(new_content, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync MSA545 GitHub profile assets.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate SVG even if upstream data has not changed.",
    )
    args = parser.parse_args()

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    gh_token = get_github_token()

    repos = fetch_repos(gh_token)
    hf_data = fetch_hf_models()

    payload = {"repos": repos, "hf": hf_data}
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2)

    prev_serialized = STATE_PATH.read_text(encoding="utf-8") if STATE_PATH.exists() else None
    if not args.force and prev_serialized == serialized and SVG_PATH.exists():
        print("No data changes detected; skipping SVG regeneration.")
        return 0

    now_utc = dt.datetime.now(dt.timezone.utc)
    synced_label = now_utc.strftime("%b ") + str(now_utc.day)

    svg = render_svg(repos, hf_data, synced_label)
    SVG_PATH.write_text(svg, encoding="utf-8")
    STATE_PATH.write_text(serialized, encoding="utf-8")
    update_readme_links(repos, hf_data)

    print(
        f"Generated {SVG_PATH.relative_to(ROOT)}: "
        f"{len(repos)} repos, {len(hf_data['top_models'])}/{hf_data['total_models']} HF models "
        f"({hf_data['total_downloads']:,} dl)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
