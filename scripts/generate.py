#!/usr/bin/env python3
"""Generate MSA545 interactive per-item SVG dashboard slices and sync README.md.

Zero third-party dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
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
        repo_data: dict[str, Any] = fetch_json(
            f"https://api.github.com/repos/{full_name}", headers=headers
        )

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
                raise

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


def svg_doc(width: int, height: int, aria_label: str, body: list[str]) -> str:
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{esc(aria_label)}">',
        "  <style>",
        f"    .sans {{ font-family: {FONT_SANS}; }}",
        f"    .mono {{ font-family: {FONT_MONO}; }}",
        "  </style>",
        *body,
        "</svg>",
    ]
    return "\n".join(lines) + "\n"


def render_top_bar(repos: list[dict[str, Any]], hf_data: dict[str, Any]) -> str:
    width, height, pad_x = 880, 46, 18
    total_dl: int = hf_data["total_downloads"]
    summary = f"{len(repos)} active · {total_dl:,} HF dl"
    dot_x = width - pad_x - len(summary) * 11.5 * 0.555 - 10
    body = [
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>',
        f'  <text x="{pad_x}" y="28" class="mono" font-size="13.5" font-weight="700" fill="{C_FG}">{GITHUB_USER}</text>',
        f'  <line x1="84" y1="15" x2="84" y2="31" stroke="{C_BORDER}" stroke-width="1"/>',
        f'  <text x="98" y="28" class="mono" font-size="12" fill="{C_MUTED}">Windows · CUDA · Rust · C++ · TypeScript</text>',
        f'  <circle cx="{dot_x:.1f}" cy="24" r="3.2" fill="{C_BONE}"/>',
        f'  <text x="{width - pad_x}" y="28" text-anchor="end" class="mono" font-size="11.5" fill="{C_BONE}">{esc(summary)}</text>',
    ]
    return svg_doc(width, height, f"MSA545 stack and stats: {summary}", body)


def render_repos_header() -> str:
    width, height = 412, 24
    body = [
        f'  <text x="2" y="16" class="mono" font-size="11.5" font-weight="700" letter-spacing="0.4" fill="{C_FG}">SOFTWARE RELEASES</text>',
        f'  <text x="{width - 2}" y="16" text-anchor="end" class="mono" font-size="10.5" fill="{C_SUBTLE}">TAG / UPDATED</text>',
    ]
    return svg_doc(width, height, "Software releases", body)


def render_hf_header(total_dl: int) -> str:
    width, height = 412, 24
    dl_badge = f"{total_dl:,} DL"
    dl_w = max(64, int(est_mono_width(dl_badge, 11) + 18))
    dl_x = width - dl_w - 1
    body = [
        f'  <text x="2" y="16" class="mono" font-size="11.5" font-weight="700" letter-spacing="0.4" fill="{C_FG}">GGUF WEIGHTS (HF)</text>',
        f'  <rect x="{dl_x}" y="1" width="{dl_w}" height="22" rx="5" fill="{C_BONE_PILL_BG}" stroke="{C_BONE}" stroke-width="1"/>',
        f'  <text x="{dl_x + dl_w / 2:.1f}" y="15.5" text-anchor="middle" class="mono" font-size="11" font-weight="700" fill="{C_BONE}">{esc(dl_badge)}</text>',
    ]
    return svg_doc(width, height, f"Hugging Face GGUF weights ({dl_badge})", body)


def render_repo_card(repo: dict[str, Any], idx: int) -> str:
    width, height = 412, 60
    dot_color = DOT_SHADES[min(idx, len(DOT_SHADES) - 1)]
    badge_txt = repo["badge"]
    badge_w = max(36, int(est_mono_width(badge_txt, 10.5) + 16))
    badge_x = width - 14 - badge_w
    if repo["badge_emphasis"]:
        b_fill, b_stroke, b_text = C_BONE_PILL_BG, C_BONE, C_BONE
    else:
        b_fill, b_stroke, b_text = C_INNER_BG, C_BORDER, C_MUTED

    meta_parts = [p for p in (repo["lang"], repo["pushed"]) if p]
    meta_str = " · ".join(meta_parts)
    desc_max = 42 if len(meta_str) <= 14 else 38
    desc_txt = truncate(repo["desc"], desc_max)

    body = [
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>',
        f'  <circle cx="16" cy="21" r="3.5" fill="{dot_color}"/>',
        f'  <text x="28" y="25" class="sans" font-size="13.5" font-weight="600" fill="{C_FG}">{esc(truncate(repo["label"], 30))}</text>',
        f'  <rect x="{badge_x}" y="11" width="{badge_w}" height="20" rx="4" fill="{b_fill}" stroke="{b_stroke}" stroke-width="1"/>',
        f'  <text x="{badge_x + badge_w / 2:.1f}" y="24.5" text-anchor="middle" class="mono" font-size="10.5" fill="{b_text}">{esc(badge_txt)}</text>',
        f'  <text x="28" y="46" class="sans" font-size="11.5" fill="{C_MUTED}">{esc(desc_txt)}</text>',
    ]
    if meta_str:
        body.append(
            f'  <text x="{width - 14}" y="46" text-anchor="end" class="mono" font-size="10.5" fill="{C_SUBTLE}">{esc(meta_str)}</text>'
        )
    return svg_doc(width, height, f'{repo["label"]} ({badge_txt})', body)


def render_hf_card(model: dict[str, Any], idx: int, total_dl: int) -> str:
    width, height = 412, 84
    pad_x = 14
    bar_w = width - pad_x * 2
    dl = int(model["downloads"])
    likes = int(model["likes"])
    bar_color = BAR_SHADES[min(idx, len(BAR_SHADES) - 1)]
    meta_str = f"{dl:,} dl · ♥ {likes}"

    body = [
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>',
        f'  <text x="{pad_x}" y="24" class="sans" font-size="13.5" font-weight="600" fill="{C_FG}">{esc(truncate(model["short"], 34))}</text>',
        f'  <text x="{width - pad_x}" y="24" text-anchor="end" class="mono" font-size="10.5" fill="{C_MUTED}">{esc(meta_str)}</text>',
        f'  <rect x="{pad_x}" y="36" width="{bar_w}" height="6" rx="3" fill="{C_TRACK}"/>',
    ]
    if total_dl > 0 and dl > 0:
        fill_w = max(10, int(round(bar_w * (dl / total_dl))))
        body.append(
            f'  <rect x="{pad_x}" y="36" width="{fill_w}" height="6" rx="3" fill="{bar_color}"/>'
        )

    tx = pad_x
    for tag in model.get("tags") or []:
        tw = max(34, int(est_mono_width(tag, 10) + 14))
        if tx + tw > width - pad_x:
            break
        body.append(
            f'  <rect x="{tx}" y="52" width="{tw}" height="18" rx="4" fill="{C_INNER_BG}" stroke="{C_BORDER}" stroke-width="1"/>'
        )
        body.append(
            f'  <text x="{tx + tw / 2:.1f}" y="64.5" text-anchor="middle" class="mono" font-size="10" fill="{C_MUTED}">{esc(tag)}</text>'
        )
        tx += tw + 6

    return svg_doc(width, height, f'{model["short"]} ({meta_str})', body)


def render_hf_empty() -> str:
    width, height = 412, 60
    body = [
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>',
        f'  <text x="14" y="34" class="mono" font-size="11.5" fill="{C_MUTED}">No public models found on huggingface.co/{HF_USER}</text>',
    ]
    return svg_doc(width, height, "No public Hugging Face models", body)


def render_hf_more(overflow_count: int) -> str:
    width, height = 412, 28
    text = f"+ {overflow_count} more on huggingface.co/{HF_USER} →"
    body = [
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6" '
        f'fill="{C_CARD_BG}" stroke="{C_BORDER}" stroke-width="1"/>',
        f'  <text x="14" y="18" class="mono" font-size="10.5" fill="{C_BONE}">{esc(text)}</text>',
    ]
    return svg_doc(width, height, text, body)


def render_hf_footer() -> str:
    width, height = 412, 26
    body = [
        f'  <line x1="0" y1="2" x2="{width}" y2="2" stroke="{C_DIVIDER}" stroke-width="1"/>',
        f'  <text x="2" y="20" class="mono" font-size="10.5" fill="{C_SUBTLE}">TARGET RUNTIME:</text>',
        f'  <text x="108" y="20" class="mono" font-size="11" fill="{C_FG}">llama.cpp · CUDA · Windows x64</text>',
    ]
    return svg_doc(width, height, "Target runtime: llama.cpp, CUDA, Windows x64", body)


def build_svg_files(
    repos: list[dict[str, Any]],
    hf_data: dict[str, Any],
) -> dict[str, str]:
    total_dl = int(hf_data["total_downloads"])
    files: dict[str, str] = {
        "top-bar.svg": render_top_bar(repos, hf_data),
        "hdr-repos.svg": render_repos_header(),
        "hdr-hf.svg": render_hf_header(total_dl),
        "hf-footer.svg": render_hf_footer(),
    }
    for i, repo in enumerate(repos):
        files[f"repo-{i}.svg"] = render_repo_card(repo, i)

    top_models: list[dict[str, Any]] = hf_data["top_models"]
    if top_models:
        for i, model in enumerate(top_models):
            files[f"hf-{i}.svg"] = render_hf_card(model, i, total_dl)
    else:
        files["hf-empty.svg"] = render_hf_empty()

    overflow = max(0, int(hf_data["total_models"]) - len(top_models))
    if overflow > 0:
        files["hf-more.svg"] = render_hf_more(overflow)
    return files


def compute_cache_version(svg_files: dict[str, str]) -> str:
    h = hashlib.sha256()
    for name in sorted(svg_files):
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        h.update(svg_files[name].encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:8]


def build_readme_dashboard(
    repos: list[dict[str, Any]],
    hf_data: dict[str, Any],
    cache_v: str,
) -> str:
    total_dl = int(hf_data["total_downloads"])
    top_models: list[dict[str, Any]] = hf_data["top_models"]
    overflow = max(0, int(hf_data["total_models"]) - len(top_models))

    repo_rows = "<br>\n".join(
        f'        <a href="{esc(r["url"])}"><img src="assets/repo-{i}.svg?v={cache_v}" alt="{esc(r["label"])}" width="412"></a>'
        for i, r in enumerate(repos)
    )

    hf_row_items: list[str] = []
    if top_models:
        for i, m in enumerate(top_models):
            hf_row_items.append(
                f'        <a href="{esc(m["url"])}"><img src="assets/hf-{i}.svg?v={cache_v}" alt="{esc(m["short"])}" width="412"></a>'
            )
    else:
        hf_row_items.append(
            f'        <a href="https://huggingface.co/{HF_USER}"><img src="assets/hf-empty.svg?v={cache_v}" alt="Hugging Face models" width="412"></a>'
        )
    if overflow > 0:
        hf_row_items.append(
            f'        <a href="https://huggingface.co/{HF_USER}"><img src="assets/hf-more.svg?v={cache_v}" alt="+ {overflow} more on Hugging Face" width="412"></a>'
        )
    hf_row_items.append(
        f'        <img src="assets/hf-footer.svg?v={cache_v}" alt="Target runtime: llama.cpp · CUDA · Windows x64" width="412">'
    )
    hf_rows = "<br>\n".join(hf_row_items)

    return (
        "<!-- AUTO-DASHBOARD:START -->\n"
        '<p align="center">\n'
        f'  <img src="assets/top-bar.svg?v={cache_v}" alt="MSA545 — {len(repos)} active · {total_dl:,} HF dl" width="100%">\n'
        "</p>\n\n"
        "<table>\n"
        "  <thead>\n"
        "    <tr>\n"
        f'      <th align="left" width="50%"><a href="https://github.com/{GITHUB_USER}?tab=repositories"><img src="assets/hdr-repos.svg?v={cache_v}" alt="SOFTWARE RELEASES" width="412"></a></th>\n'
        f'      <th align="left" width="50%"><a href="https://huggingface.co/{HF_USER}"><img src="assets/hdr-hf.svg?v={cache_v}" alt="GGUF WEIGHTS (HF) — {total_dl:,} DL" width="412"></a></th>\n'
        "    </tr>\n"
        "  </thead>\n"
        "  <tbody>\n"
        "    <tr>\n"
        '      <td valign="top" width="50%">\n'
        f"{repo_rows}\n"
        "      </td>\n"
        '      <td valign="top" width="50%">\n'
        f"{hf_rows}\n"
        "      </td>\n"
        "    </tr>\n"
        "  </tbody>\n"
        "</table>\n"
        "<!-- AUTO-DASHBOARD:END -->"
    )


def sync_readme(block: str) -> None:
    if not README_PATH.exists():
        return
    content = README_PATH.read_text(encoding="utf-8")
    updated = re.sub(
        r"<!-- AUTO-DASHBOARD:START -->.*?<!-- AUTO-DASHBOARD:END -->",
        block,
        content,
        flags=re.DOTALL,
    )
    if updated != content:
        README_PATH.write_text(updated, encoding="utf-8")


def write_svg_files(svg_files: dict[str, str]) -> None:
    for old in ASSETS_DIR.glob("*.svg"):
        if old.name not in svg_files:
            old.unlink()
    for name, content in svg_files.items():
        target = ASSETS_DIR / name
        if not target.exists() or target.read_text(encoding="utf-8") != content:
            target.write_text(content, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync MSA545 GitHub profile assets.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate SVGs and README even if upstream data has not changed.",
    )
    args = parser.parse_args()

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    gh_token = get_github_token()

    repos = fetch_repos(gh_token)
    hf_data = fetch_hf_models()

    payload = {"repos": repos, "hf": hf_data}
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2)

    svg_files = build_svg_files(repos, hf_data)
    cache_v = compute_cache_version(svg_files)
    dashboard_block = build_readme_dashboard(repos, hf_data, cache_v)

    prev_serialized = STATE_PATH.read_text(encoding="utf-8") if STATE_PATH.exists() else None
    all_present = all((ASSETS_DIR / name).exists() for name in svg_files)
    readme_in_sync = README_PATH.exists() and dashboard_block in README_PATH.read_text(encoding="utf-8")

    if not args.force and prev_serialized == serialized and all_present and readme_in_sync:
        print("No data changes detected; skipping regeneration.")
        return 0

    write_svg_files(svg_files)
    STATE_PATH.write_text(serialized, encoding="utf-8")
    sync_readme(dashboard_block)

    print(
        f"Generated {len(svg_files)} SVG slices (v={cache_v}): "
        f"{len(repos)} repos, {len(hf_data['top_models'])}/{hf_data['total_models']} HF models "
        f"({hf_data['total_downloads']:,} dl)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
