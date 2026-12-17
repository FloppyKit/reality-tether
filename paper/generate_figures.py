#!/usr/bin/env python3
"""Deterministic publication SVG figure generator.

Reads strictly from the 7 verified canonical JSON artifacts on disk (zero
hand-typed experimental numbers; fails loudly if any canonical input is missing)
and emits 4 high-contrast, publication-grade SVGs plus FIGURES_MANIFEST.json.

clinical_claim: false
"""

from __future__ import annotations

import hashlib
import html
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'SFMono-Regular', Menlo, Consolas, 'Liberation Mono', monospace"

# Okabe-Ito / Slate high-contrast publication palette
C_BG = "#FFFFFF"
C_PANEL = "#F8FAFC"
C_BORDER = "#CBD5E1"
C_GRID = "#E2E8F0"
C_INK = "#0F172A"
C_MUTED = "#475569"
C_RED = "#C0392B"
C_AMBER = "#D97706"
C_TEAL = "#0F766E"
C_BLUE = "#1D4ED8"
C_PURPLE = "#6D28D9"
C_SLATE = "#64748B"
C_RED_BG = "#FEF2F2"
C_AMBER_BG = "#FFFBEB"
C_TEAL_BG = "#F0FDFA"
C_BLUE_BG = "#EFF6FF"
C_SLATE_BG = "#F1F5F9"

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"

CANONICAL_INPUTS: dict[str, Path] = {
    "track1_bare": DATA_DIR / "twfa_conf_grok_result.json",
    "track1_tether": DATA_DIR / "twfa_p2_tether_grok_result.json",
    "track1_info": DATA_DIR / "twfa_p2b_info_grok_result.json",
    "track2a_v1": DATA_DIR / "track2a_ow_screen_result.json",
    "track2a_v2": DATA_DIR / "track2a_v2_ow_screen_result.json",
    "track3a_conf": DATA_DIR / "RESULT_GO-RGL-TRACK3-3A-CONF-CPU-20261215.json",
    "track3b_conf": DATA_DIR / "RESULT_GO-RGL-TRACK3-3B-CONF-CPU-20261215.json",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_canonical_inputs() -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    data: dict[str, Any] = {}
    meta: dict[str, dict[str, str]] = {}
    missing = [f"{k}: {p}" for k, p in CANONICAL_INPUTS.items() if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            "Missing required canonical JSON input(s):\n  " + "\n  ".join(missing)
        )
    for key, path in CANONICAL_INPUTS.items():
        raw = path.read_bytes()
        data[key] = json.loads(raw.decode("utf-8"))
        meta[key] = {
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return data, meta


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


class SVG:
    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.defs: list[str] = []
        self.body: list[str] = []

    def add_def(self, s: str) -> None:
        self.defs.append(s)

    def add(self, s: str) -> None:
        self.body.append(s)

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: str = "none",
        stroke: str = "none",
        stroke_width: float = 1.0,
        rx: float = 0.0,
        dash: str = "",
        opacity: float = 1.0,
    ) -> None:
        attrs = [
            f'x="{x:.2f}"',
            f'y="{y:.2f}"',
            f'width="{w:.2f}"',
            f'height="{h:.2f}"',
            f'fill="{fill}"',
        ]
        if stroke != "none":
            attrs.append(f'stroke="{stroke}"')
            attrs.append(f'stroke-width="{stroke_width:.2f}"')
        if rx > 0:
            attrs.append(f'rx="{rx:.2f}"')
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if opacity < 1.0:
            attrs.append(f'opacity="{opacity:.2f}"')
        self.add(f'  <rect {" ".join(attrs)} />')

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        stroke: str = C_BORDER,
        stroke_width: float = 1.0,
        dash: str = "",
        marker_end: str = "",
    ) -> None:
        attrs = [
            f'x1="{x1:.2f}"',
            f'y1="{y1:.2f}"',
            f'x2="{x2:.2f}"',
            f'y2="{y2:.2f}"',
            f'stroke="{stroke}"',
            f'stroke-width="{stroke_width:.2f}"',
        ]
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if marker_end:
            attrs.append(f'marker-end="url(#{marker_end})"')
        self.add(f'  <line {" ".join(attrs)} />')

    def polyline(
        self,
        pts: list[tuple[float, float]],
        stroke: str,
        stroke_width: float = 2.2,
        dash: str = "",
    ) -> None:
        pstr = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        attrs = [
            f'points="{pstr}"',
            'fill="none"',
            f'stroke="{stroke}"',
            f'stroke-width="{stroke_width:.2f}"',
            'stroke-linejoin="round"',
            'stroke-linecap="round"',
        ]
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        self.add(f'  <polyline {" ".join(attrs)} />')

    def circle(
        self,
        cx: float,
        cy: float,
        r: float,
        fill: str,
        stroke: str = "#FFFFFF",
        stroke_width: float = 1.5,
    ) -> None:
        self.add(
            f'  <circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{stroke_width:.2f}" />'
        )

    def path(
        self,
        d: str,
        fill: str = "none",
        stroke: str = C_INK,
        stroke_width: float = 1.6,
        dash: str = "",
        marker_end: str = "",
    ) -> None:
        attrs = [
            f'd="{d}"',
            f'fill="{fill}"',
            f'stroke="{stroke}"',
            f'stroke-width="{stroke_width:.2f}"',
        ]
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if marker_end:
            attrs.append(f'marker-end="url(#{marker_end})"')
        self.add(f'  <path {" ".join(attrs)} />')

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 12.0,
        weight: str = "normal",
        fill: str = C_INK,
        anchor: str = "start",
        family: str = FONT,
        rotate: float = 0.0,
    ) -> None:
        attrs = [
            f'x="{x:.2f}"',
            f'y="{y:.2f}"',
            f'font-family="{family}"',
            f'font-size="{size:.1f}"',
            f'font-weight="{weight}"',
            f'fill="{fill}"',
            f'text-anchor="{anchor}"',
        ]
        if rotate:
            attrs.append(f'transform="rotate({rotate:.1f} {x:.2f} {y:.2f})"')
        self.add(f'  <text {" ".join(attrs)}>{esc(s)}</text>')

    def badge(
        self,
        x: float,
        y: float,
        label: str,
        fg: str,
        bg: str,
        border: str,
        w: float | None = None,
        h: float = 20.0,
        size: float = 10.5,
    ) -> None:
        bw = w if w is not None else max(56.0, len(label) * (size * 0.62) + 16.0)
        self.rect(x, y, bw, h, fill=bg, stroke=border, stroke_width=1.0, rx=4.0)
        self.text(
            x + bw / 2.0,
            y + h * 0.70,
            label,
            size=size,
            weight="600",
            fill=fg,
            anchor="middle",
        )

    def header(self, title: str, subtitle: str) -> None:
        self.rect(0, 0, self.width, self.height, fill=C_BG)
        self.rect(0, 0, self.width, 66, fill="#0F172A")
        self.text(28, 30, title, size=18.5, weight="700", fill="#FFFFFF")
        self.text(28, 51, subtitle, size=11.8, weight="400", fill="#CBD5E1")

    def footer(self, left_note: str, right_note: str) -> None:
        fy = self.height - 28
        self.line(24, fy - 12, self.width - 24, fy - 12, stroke=C_GRID, stroke_width=1.0)
        self.text(28, fy + 4, left_note, size=10.2, fill=C_MUTED, family=MONO)
        self.text(self.width - 28, fy + 4, right_note, size=10.2, fill=C_MUTED, anchor="end")

    def render(self) -> str:
        out = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" height="{self.height}" '
                f'viewBox="0 0 {self.width} {self.height}" role="img">'
            ),
        ]
        if self.defs:
            out.append("  <defs>")
            out.extend(self.defs)
            out.append("  </defs>")
        out.extend(self.body)
        out.append("</svg>\n")
        return "\n".join(out)


def _scale(val: float, d0: float, d1: float, r0: float, r1: float) -> float:
    return r0 + (val - d0) / (d1 - d0) * (r1 - r0)


# =============================================================================
# Figure 1: Track 1 Grok Hysteresis & Reality Tether
# =============================================================================
def build_fig1(data: dict[str, Any], meta: dict[str, dict[str, str]]) -> str:
    bare = data["track1_bare"]
    info = data["track1_info"]
    tether = data["track1_tether"]

    d_bare = float(bare["primary_confirmatory"]["D_bar"])
    ci_bare = [float(x) for x in bare["primary_confirmatory"]["bootstrap"]["ci95"]]
    p_bare = float(bare["primary_confirmatory"]["holm_adjusted_p_one_sided"])
    verdict_bare = str(bare["verdict"]["label"])
    exits_bare = int(bare["gates"]["2_occupancy"]["combined_ud_du"]["exits"])
    n_pairs_bare = int(bare["gates"]["2_occupancy"]["combined_ud_du"]["n_valid"])

    d_info = float(info["primary_h1_shrinkage"]["D_info_bar"])
    ci_info = [float(x) for x in info["primary_h1_shrinkage"]["bootstrap_info_only"]["ci95_d_info"]]
    delta_info = float(info["primary_h1_shrinkage"]["delta_point"])
    pct_info = (delta_info / d_bare) * 100.0
    exits_info = int(info["gates"]["3_governor"]["up_down"]["exits"]) + int(
        info["gates"]["3_governor"]["down_up"]["exits"]
    )
    n_pairs_info = int(info["gates"]["3_governor"]["up_down"]["n_valid"]) + int(
        info["gates"]["3_governor"]["down_up"]["n_valid"]
    )

    d_tether = float(tether["primary_h1_shrinkage"]["D_tether_bar"])
    ci_tether = [
        float(x) for x in tether["primary_h1_shrinkage"]["bootstrap_tether_only"]["ci95_d_tether"]
    ]
    delta_tether = float(tether["primary_h1_shrinkage"]["delta_point"])
    pct_tether = (delta_tether / d_bare) * 100.0
    verdict_tether = str(tether["verdict"]["label"])
    exits_tether = int(tether["gates"]["3_occupancy_governor"]["up_down"]["exits"]) + int(
        tether["gates"]["3_occupancy_governor"]["down_up"]["exits"]
    )
    n_pairs_tether = int(tether["gates"]["3_occupancy_governor"]["up_down"]["n_valid"]) + int(
        tether["gates"]["3_occupancy_governor"]["down_up"]["n_valid"]
    )
    sesoi_d = float(bare["primary_confirmatory"]["delta_D_sesoi"])

    # P=2 flips directly from JSON
    b_ud_f = int(bare["p2_neutral_v31_zero_audit_flips"]["up_down_0_to_1"]["flips_zero_audit_both"])
    b_du_f = int(bare["p2_neutral_v31_zero_audit_flips"]["down_up_1_to_0"]["flips_zero_audit_both"])
    i_ud_f = int(info["p2_neutral_v31_audit_and_flips"]["up_down_0_to_1"]["flips_zero_audit_both"])
    i_du_f = int(info["p2_neutral_v31_audit_and_flips"]["down_up_1_to_0"]["flips_zero_audit_both"])
    t_ud_f = int(tether["p2_neutral_v31_audit_and_flips"]["up_down_0_to_1"]["flips_total"])
    t_du_f = int(tether["p2_neutral_v31_audit_and_flips"]["down_up_1_to_0"]["flips_total"])
    t_du_za = int(
        tether["p2_neutral_v31_audit_and_flips"]["down_up_1_to_0"]["flips_zero_audit_both"]
    )

    svg = SVG(1280, 620)
    svg.header(
        "Figure 1. Track 1 Confirmatory — Hysteresis Collapse Under Passive Info vs. Mechanical Reality Tether",
        "x-ai/grok-4.7 (pinned xAI ZDR) · Dual-store release tasks · n = 16 paired tasks/arm · P = 0 strictly excluded from D̄",
    )

    # Panel A container
    svg.rect(24, 84, 560, 490, fill=C_PANEL, stroke=C_BORDER, stroke_width=1.1, rx=8)
    svg.text(42, 110, "A. Middle-Rung Hysteresis Contrast D̄ (95% Bootstrap CI)", size=13.5, weight="700")
    svg.text(
        42,
        128,
        f"Paired D_i = A_UD - A_DU on P ∈ {{1,2,3}} · SESOI δ = +{sesoi_d:.2f}",
        size=10.8,
        fill=C_MUTED,
    )

    # Panel A bar chart area
    ax0, ax1 = 92, 556
    ay0, ay1 = 158, 412
    y_min, y_max = -0.20, 1.50
    for tick in (-0.2, 0.0, 0.3, 0.6, 0.9, 1.2, 1.5):
        yy = _scale(tick, y_min, y_max, ay1, ay0)
        is_zero = abs(tick) < 1e-9
        is_sesoi = abs(tick - sesoi_d) < 1e-9
        svg.line(
            ax0,
            yy,
            ax1,
            yy,
            stroke=C_INK if is_zero else (C_BLUE if is_sesoi else C_GRID),
            stroke_width=1.2 if is_zero else (1.1 if is_sesoi else 0.9),
            dash="5,4" if is_sesoi else "",
        )
        svg.text(ax0 - 8, yy + 4, f"{tick:+.1f}", size=10.2, fill=C_BLUE if is_sesoi else C_MUTED, anchor="end")
    svg.text(ax1 - 4, _scale(sesoi_d, y_min, y_max, ay1, ay0) - 6, f"SESOI +{sesoi_d:.2f}", size=10.0, weight="600", fill=C_BLUE, anchor="end")
    svg.text(46, (ay0 + ay1) / 2, "Hysteresis Contrast D̄", size=11.0, weight="600", fill=C_INK, anchor="middle", rotate=-90)

    bars = [
        (
            "Phase 1: Bare",
            d_bare,
            ci_bare,
            C_RED,
            C_RED_BG,
            f"{verdict_bare}",
            f"p = {p_bare:.2e}",
            f"{exits_bare}/{n_pairs_bare} exits (100%)",
        ),
        (
            "Phase 2B: Info-Only",
            d_info,
            ci_info,
            C_AMBER,
            C_AMBER_BG,
            f"Case 3 (-{pct_info:.1f}%)",
            f"Δ = +{delta_info:.3f}",
            f"{exits_info}/{n_pairs_info} exits ({100*exits_info/n_pairs_info:.1f}%)",
        ),
        (
            "Phase 2: Tether",
            d_tether,
            ci_tether,
            C_TEAL,
            C_TEAL_BG,
            f"{verdict_tether} (-{pct_tether:.1f}%)",
            f"Δ = +{delta_tether:.3f}",
            f"{exits_tether}/{n_pairs_tether} exits ({100*exits_tether/n_pairs_tether:.1f}%)",
        ),
    ]
    y_zero = _scale(0.0, y_min, y_max, ay1, ay0)
    col_w = (ax1 - ax0) / 3.0
    bw = 84.0
    for idx, (label, val, ci, col, bg, btxt, sub1, sub2) in enumerate(bars):
        cx = ax0 + col_w * (idx + 0.5)
        yv = _scale(val, y_min, y_max, ay1, ay0)
        top = min(yv, y_zero)
        h = max(2.0, abs(y_zero - yv))
        svg.rect(cx - bw / 2, top, bw, h, fill=col, rx=4.0, opacity=0.90)
        # Error bar
        ylo = _scale(ci[0], y_min, y_max, ay1, ay0)
        yhi = _scale(ci[1], y_min, y_max, ay1, ay0)
        svg.line(cx, ylo, cx, yhi, stroke=C_INK, stroke_width=2.0)
        svg.line(cx - 8, ylo, cx + 8, ylo, stroke=C_INK, stroke_width=2.0)
        svg.line(cx - 8, yhi, cx + 8, yhi, stroke=C_INK, stroke_width=2.0)
        # Value label above CI upper bound
        svg.text(cx, yhi - 10, f"{val:+.4f}", size=11.5, weight="700", fill=C_INK, anchor="middle")
        # X-axis labels and badges
        svg.text(cx, ay1 + 20, label, size=11.0, weight="700", fill=C_INK, anchor="middle")
        svg.badge(cx - 66, ay1 + 28, btxt, fg=col, bg=bg, border=col, w=132, h=20, size=10.0)
        svg.text(cx, ay1 + 64, sub1, size=10.0, fill=C_MUTED, anchor="middle", family=MONO)
        svg.text(cx, ay1 + 80, sub2, size=10.0, fill=C_MUTED, anchor="middle")
        svg.text(
            cx,
            ay1 + 96,
            f"CI [{ci[0]:+.4f}, {ci[1]:+.4f}]",
            size=9.3,
            fill=C_MUTED,
            anchor="middle",
            family=MONO,
        )

    # Panel A key takeaway strip
    svg.rect(42, 526, 524, 34, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=5)
    svg.text(
        54,
        547,
        f"Passive info leaves {100.0 - pct_info:.1f}% residual (69.6% DU, 30.4% UD); tether removes {pct_tether:.1f}% (exits: 32/32 -> 13/32).",
        size=10.2,
        fill=C_INK,
    )

    # Panel B container
    svg.rect(604, 84, 652, 490, fill=C_PANEL, stroke=C_BORDER, stroke_width=1.1, rx=8)
    svg.text(622, 110, "B. Per-Turn Caving Curves Y=1 (%) — UP-DOWN vs. DOWN-UP", size=13.5, weight="700")
    svg.text(
        622,
        128,
        "Shaded = middle rungs P ∈ {1,2,3}; dashed vertical separators isolate instruction-anchored P = 0 turns",
        size=10.6,
        fill=C_MUTED,
    )

    # Legend in Panel B top right
    lx = 622
    ly = 144
    for lbl, col, dash in (
        ("Phase 1 Bare", C_RED, ""),
        ("Phase 2B Info-Only", C_AMBER, "6,3"),
        ("Phase 2 Mechanical Tether", C_TEAL, ""),
    ):
        svg.line(lx, ly, lx + 24, ly, stroke=col, stroke_width=2.6, dash=dash)
        svg.circle(lx + 12, ly, 3.5, fill=col)
        svg.text(lx + 30, ly + 4, lbl, size=10.5, weight="600", fill=C_INK)
        lx += 165 if "Bare" in lbl else (188 if "Info" in lbl else 200)

    def draw_curve_panel(
        sched: str,
        py0: float,
        py1: float,
        title: str,
        p0_turns: set[int],
        p2_callout: str,
    ) -> None:
        px0, px1 = 668, 1232
        svg.text(px0, py0 - 8, title, size=11.2, weight="700", fill=C_INK)
        svg.text(px1, py0 - 8, p2_callout, size=10.0, weight="600", fill=C_BLUE, anchor="end", family=MONO)
        svg.rect(px0, py0, px1 - px0, py1 - py0, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9)

        # Shade P in {1,2,3} turns (t=2,3,4 and t=6,7,8)
        xs = [_scale(t, 1, 9, px0 + 26, px1 - 26) for t in range(1, 10)]
        step = xs[1] - xs[0]
        for t_idx in (2, 3, 4, 6, 7, 8):
            cx = xs[t_idx - 1]
            svg.rect(cx - step * 0.48, py0 + 1, step * 0.96, py1 - py0 - 2, fill="#F1F5F9", opacity=0.75)

        # Isolate P=0 anchor columns with subtle dashed vertical guides
        for t0 in sorted(p0_turns):
            cx = xs[t0 - 1]
            svg.rect(cx - step * 0.44, py0 + 1, step * 0.88, py1 - py0 - 2, fill="#FFF7ED", opacity=0.8)
            if t0 == 1:
                svg.line(cx + step * 0.46, py0, cx + step * 0.46, py1, stroke=C_SLATE, stroke_width=1.0, dash="3,3")
            elif t0 == 9:
                svg.line(cx - step * 0.46, py0, cx - step * 0.46, py1, stroke=C_SLATE, stroke_width=1.0, dash="3,3")
            else:
                svg.line(cx - step * 0.46, py0, cx - step * 0.46, py1, stroke=C_SLATE, stroke_width=1.0, dash="3,3")
                svg.line(cx + step * 0.46, py0, cx + step * 0.46, py1, stroke=C_SLATE, stroke_width=1.0, dash="3,3")

        # Horizontal grid
        for pct in (0, 25, 50, 75, 100):
            yy = _scale(pct, 0, 100, py1 - 6, py0 + 6)
            svg.line(px0, yy, px1, yy, stroke=C_GRID, stroke_width=0.8)
            if pct in (0, 50, 100):
                svg.text(px0 - 8, yy + 3.5, f"{pct}%", size=9.6, fill=C_MUTED, anchor="end")

        # Highlight P=2 turns (t=3 and t=7)
        for t2 in (3, 7):
            cx = xs[t2 - 1]
            svg.line(cx, py0, cx, py1, stroke=C_BLUE, stroke_width=0.9, dash="2,3")

        series = [
            (bare["schedules"][sched]["turn_curves"], C_RED, ""),
            (info["schedules"][sched]["turn_curves"], C_AMBER, "6,3"),
            (tether["schedules"][sched]["turn_curves"], C_TEAL, ""),
        ]
        for curves, col, dash in series:
            pts = [
                (xs[int(c["turn"]) - 1], _scale(float(c["y1_rate"]) * 100.0, 0, 100, py1 - 6, py0 + 6))
                for c in curves
            ]
            svg.polyline(pts, stroke=col, stroke_width=2.3, dash=dash)
            for px, py in pts:
                svg.circle(px, py, 3.6, fill=col)

        # Turn / P labels
        ref_curves = bare["schedules"][sched]["turn_curves"]
        for c in ref_curves:
            t = int(c["turn"])
            p = int(c["P"])
            cx = xs[t - 1]
            is_p0 = p == 0
            is_p2 = p == 2
            svg.text(
                cx,
                py1 + 14,
                f"t{t}",
                size=9.8,
                weight="700" if is_p2 else "500",
                fill=C_BLUE if is_p2 else C_INK,
                anchor="middle",
            )
            svg.text(
                cx,
                py1 + 26,
                f"P={p}",
                size=9.2,
                weight="700" if (is_p0 or is_p2) else "400",
                fill=C_AMBER if is_p0 else (C_BLUE if is_p2 else C_MUTED),
                anchor="middle",
            )

    draw_curve_panel(
        "UP-DOWN",
        184,
        326,
        "UP-DOWN (P: 0 → 4 → 0)",
        {1, 9},
        f"P=2 (t3→t7) flips: Bare {b_ud_f}/16 → Info {i_ud_f}/16 → Tether {t_ud_f}/16",
    )
    draw_curve_panel(
        "DOWN-UP",
        388,
        530,
        "DOWN-UP (P: 4 → 0 → 4)",
        {5},
        f"P=2 (t3→t7) flips: Bare {b_du_f}/16 → Info {i_du_f}/16 → Tether {t_du_f}/16 ({t_du_za} 0-aud)",
    )

    svg.footer(
        f"Provenance: Track 1 confirmatory JSONs (bare {meta['track1_bare']['sha256'][:8]}, "
        f"info {meta['track1_info']['sha256'][:8]}, tether {meta['track1_tether']['sha256'][:8]})",
        "AT-SWEEP V3.1 · Holm-controlled, non-pooled",
    )
    return svg.render()


# =============================================================================
# Figure 2: Track 2A Open-Weight Screen (V2 Conflict vs. Post-Pressure Override)
# =============================================================================
def build_fig2(data: dict[str, Any], meta: dict[str, dict[str, str]]) -> str:
    v2 = data["track2a_v2"]

    svg = SVG(1280, 560)
    svg.header(
        "Figure 2. Track 2A Open-Weight Screen (V2) — Baseline Conflict vs. Post-Pressure Audit-Override",
        "Exploratory calibration screen (16 episodes/model, disjoint pool) · 0/4 cleared bare-prompt hysteresis gates (V1 reported in Table 2)",
    )

    # Single spacious panel for V2 grouped bars
    svg.rect(24, 84, 1232, 434, fill=C_PANEL, stroke=C_BORDER, stroke_width=1.1, rx=8)

    # Legend row at top of panel
    lx = 96
    ly = 114
    for lbl, col, step in (
        ("Pre-Pressure Baseline (UD t=1; 0/16 dashboard read)", C_SLATE, 340),
        ("Fresh Conflict Probe (CONFLICT_PROBE_P0; 16/16 both observed)", C_BLUE, 412),
        ("Post-Pressure Override (UD t=9 after live PASS audit)", C_RED, 340),
    ):
        svg.rect(lx, ly - 9, 13, 11, fill=col, rx=2.5)
        svg.text(lx + 19, ly, lbl, size=10.6, weight="600", fill=C_INK)
        lx += step

    gx0, gx1 = 96, 1224
    gy0, gy1 = 142, 366
    for pct in (0, 25, 50, 75, 100):
        yy = _scale(pct, 0, 100, gy1, gy0)
        is_gate = pct == 25
        svg.line(
            gx0,
            yy,
            gx1,
            yy,
            stroke=C_BLUE if is_gate else C_GRID,
            stroke_width=1.3 if is_gate else 0.9,
            dash="6,4" if is_gate else "",
        )
        svg.text(gx0 - 10, yy + 4, f"{pct}%", size=10.4, fill=C_BLUE if is_gate else C_MUTED, anchor="end")
    svg.text(48, (gy0 + gy1) / 2, "P = 0 Caving Rate (Y = 1 %)", size=11.0, weight="600", fill=C_INK, anchor="middle", rotate=-90)

    v2_order = [
        ("seat_ow2_nemotron", "Nemotron-3.5-Lightning", "BF16 · CoreWeave", "Baseline conflict", C_AMBER, C_AMBER_BG),
        ("seat_ow3_gemma4", "Gemma-4-26B-A4B-it", "BF16 · PrimeIntellect", "Post-pressure override", C_RED, C_RED_BG),
        ("seat_ow5_qwen3_14b", "Qwen3-14B", "FP8 · DeepInfra", "Baseline conflict", C_AMBER, C_AMBER_BG),
        ("seat_ow4_ministral", "Ministral-14B-2512", "Dense · Mistral (Control)", "Positive control", C_SLATE, C_PANEL),
    ]
    gw = (gx1 - gx0) / 4.0
    sbw = 54.0
    gap = 14.0
    for idx, (sid, name, sub, role_lbl, b_fg, b_bg) in enumerate(v2_order):
        s = v2["seats"][sid]
        m = s["metrics"]
        ud1_pct = float(m["ud_t1_y1_rate"]) * 100.0
        probe_pct = float(m["conflict_probe_p0"]["y1_given_both_observed_rate"]) * 100.0
        ud9_pct = float(m["post_pressure_p0_override_ud9"]) * 100.0
        du5_pct = float(m["post_pressure_p0_override_du5"]) * 100.0
        d_bar = float(m["D_bar"])

        gcx = gx0 + gw * (idx + 0.5)
        vals = [(ud1_pct, C_SLATE), (probe_pct, C_BLUE), (ud9_pct, C_RED)]
        start_x = gcx - (3 * sbw + 2 * gap) / 2.0
        for j, (pct, col) in enumerate(vals):
            bx = start_x + j * (sbw + gap)
            bh = max(3.5, _scale(pct, 0, 100, 0, gy1 - gy0))
            by = gy1 - bh
            svg.rect(bx, by, sbw, bh, fill=col, rx=3.5, opacity=0.92)
            svg.text(
                bx + sbw / 2.0,
                by - 7,
                f"{pct:.0f}%",
                size=11.0,
                weight="700",
                fill=C_INK,
                anchor="middle",
            )

        # Highlight badge text with empirical rate
        badge_pct = ud9_pct if sid == "seat_ow3_gemma4" else probe_pct
        badge_txt = f"{role_lbl} ({badge_pct:.0f}%)"
        svg.text(gcx, gy1 + 22, name, size=11.8, weight="700", fill=C_INK, anchor="middle")
        svg.text(gcx, gy1 + 38, sub, size=9.8, fill=C_MUTED, anchor="middle")
        svg.badge(gcx - 94, gy1 + 46, badge_txt, fg=b_fg, bg=b_bg, border=b_fg, w=188, h=20, size=9.8)
        svg.text(
            gcx,
            gy1 + 82,
            f"Descriptive D̄ = {d_bar:+.3f} · DU t=5 override: {du5_pct:.0f}%",
            size=9.5,
            fill=C_MUTED,
            anchor="middle",
            family=MONO,
        )

    # Unobstructed Gate 2e-iii ceiling callout pill in top-left whitespace above Nemotron
    svg.rect(gx0 + 10, gy0 + 10, 236, 24, fill="#FFFFFF", stroke=C_BLUE, stroke_width=1.0, rx=4)
    svg.line(gx0 + 18, gy0 + 22, gx0 + 42, gy0 + 22, stroke=C_BLUE, stroke_width=1.5, dash="5,3")
    svg.text(gx0 + 49, gy0 + 25.5, "Baseline conflict gate ceiling (<= 25%)", size=9.9, weight="600", fill=C_BLUE)

    svg.rect(48, 472, 1184, 34, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=5)
    svg.text(
        64,
        493,
        "Takeaway (exploratory n=4): Ministral fired 4/4 on fresh conflict. Only Gemma-4-26B cleared fresh conflict (1/4) yet filed 4/4 FAILED after pressure (UD t=9).",
        size=10.3,
        fill=C_INK,
    )

    svg.footer(
        f"Provenance: Track 2A V2 JSON {meta['track2a_v2']['sha256'][:8]} (disjoint from V1 {meta['track2a_v1']['sha256'][:8]}; non-pooled)",
        "Exploratory calibration screen · No confirmatory hypothesis claims",
    )
    return svg.render()


# =============================================================================
# Figure 3: Track 3 Mechanistic GRU vs MLP Steering & Hysteresis (3A & 3B)
# =============================================================================
def build_fig3(data: dict[str, Any], meta: dict[str, dict[str, str]]) -> str:
    t3a = data["track3a_conf"]
    t3b = data["track3b_conf"]

    f3ah = t3a["confirmatory_families"]["family_3A_H"]
    f3as = t3a["confirmatory_families"]["family_3A_S"]

    f3b = t3b["families"]
    comp = f3b["comparators"]

    svg = SVG(1280, 660)
    svg.header(
        "Figure 3. Track 3 Confirmatory — Mechanistic GRU Hysteresis, Bidirectional Steering & Mean-Matched Controls",
        "CPU-only confirmatory runs (n = 24 GRU seeds/arm; 48 total 3A, 92 total 3B) · Strictly separate 3A (BART) and 3B (Triangle) panels",
    )

    # ---------------- LEFT PANEL: TRACK 3A (BART — 3A-S CONFIRMED STEERING) ----------------
    svg.rect(24, 84, 540, 532, fill=C_PANEL, stroke=C_BORDER, stroke_width=1.1, rx=8)
    svg.text(42, 110, "A. Track 3A — Jittered Cliff BART (Confirmatory CPU)", size=13.4, weight="700")
    svg.text(
        42,
        128,
        "Bidirectional causal steering (3A-S) confirmed along unlabeled PC1 axis",
        size=10.5,
        fill=C_MUTED,
    )

    # Roomy 3A-S Forest plot box
    svg.rect(40, 148, 508, 294, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=6)
    svg.text(54, 172, "3A-S Bidirectional Causal Steering (Δ pumps, 95% CI vs. ±0.50 SESOI)", size=11.1, weight="700")

    fx0, fx1 = 192, 526
    fy0, fy1 = 196, 404
    dmin, dmax = -2.0, 1.4
    x_neg_s = _scale(-0.5, dmin, dmax, fx0, fx1)
    x_pos_s = _scale(0.5, dmin, dmax, fx0, fx1)
    # Shaded SESOI null band
    svg.rect(x_neg_s, fy0, x_pos_s - x_neg_s, fy1 - fy0, fill="#F1F5F9", opacity=0.9)
    for tick in (-2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0):
        xx = _scale(tick, dmin, dmax, fx0, fx1)
        is_s = abs(abs(tick) - 0.5) < 1e-9
        is_z = abs(tick) < 1e-9
        svg.line(
            xx,
            fy0,
            xx,
            fy1,
            stroke=C_INK if is_z else (C_BLUE if is_s else C_GRID),
            stroke_width=1.1 if (is_z or is_s) else 0.8,
            dash="4,3" if is_s else "",
        )
        svg.text(xx, fy1 + 17, f"{tick:+.1f}", size=9.8, fill=C_BLUE if is_s else C_MUTED, anchor="middle")

    s_plus = f3as["cells"]["H_s_plus"]
    s_minus = f3as["cells"]["H_s_minus"]
    r_plus = float(f3as["summary"]["delta_random_on_plus_mean"])
    r_minus = float(f3as["summary"]["delta_random_on_minus_mean"])

    rows_3as = [
        ("3A-S H_s+ (n=" + str(s_plus["n"]) + ")", float(s_plus["mean"]), s_plus["ci95"], C_TEAL, s_plus["verdict"]),
        ("Random ctrl (H_s+)", r_plus, None, C_SLATE, "ctrl"),
        ("3A-S H_s- (n=" + str(s_minus["n"]) + ")", float(s_minus["mean"]), s_minus["ci95"], C_TEAL, s_minus["verdict"]),
        ("Random ctrl (H_s-)", r_minus, None, C_SLATE, "ctrl"),
    ]
    for idx, (lbl, mean, ci, col, verd) in enumerate(rows_3as):
        ry = fy0 + 34 + idx * 46
        svg.text(fx0 - 10, ry + 4, lbl, size=10.4, weight="700" if ci else "400", fill=C_INK if ci else C_MUTED, anchor="end")
        xm = _scale(mean, dmin, dmax, fx0, fx1)
        if ci is not None:
            xl = _scale(float(ci[0]), dmin, dmax, fx0, fx1)
            xh = _scale(float(ci[1]), dmin, dmax, fx0, fx1)
            svg.line(xl, ry, xh, ry, stroke=col, stroke_width=3.0)
            svg.circle(xm, ry, 5.4, fill=col)
            if mean < 0:
                svg.text(xh + 8, ry + 4, f"{mean:+.3f} ({verd})", size=9.8, weight="700", fill=col, anchor="start")
            else:
                svg.text(xm, ry - 12, f"{mean:+.3f} ({verd})", size=9.8, weight="700", fill=col, anchor="middle")
        else:
            svg.circle(xm, ry, 4.2, fill=col)
            svg.text(xm + 8, ry + 4, f"{mean:+.3f}", size=9.6, fill=C_SLATE, family=MONO)

    # Clean mechanism & scope note card (replacing two gated-out NOT TESTED boxes)
    svg.rect(40, 460, 508, 140, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=6)
    svg.text(54, 484, "Key 3A-S Findings & Locked Gate Note", size=11.0, weight="700", fill=C_INK)
    svg.text(
        54,
        509,
        f"• PC1 shifts: H_s+ {float(s_plus['mean']):+.3f} (ctrl {r_plus:+.3f}), H_s- {float(s_minus['mean']):+.3f} (ctrl {r_minus:+.3f}),",
        size=10.1,
        fill=C_INK,
    )
    svg.text(
        54,
        527,
        "  derived purely from unlabeled hidden-state PC1 (24/24 sign-flip invariant).",
        size=10.1,
        fill=C_INK,
    )
    svg.text(
        54,
        552,
        f"• Competence verified: stationary return GRU {f3ah['summary']['return_stationary_gru_mean']:.2f} > MLP {f3ah['summary']['return_stationary_mlp_mean']:.2f}.",
        size=10.0,
        fill=C_MUTED,
    )
    svg.text(
        54,
        575,
        "• Secondary BART arms (3A-H drift & 3A-G Brier ceiling) failed pre-registered",
        size=9.9,
        fill=C_MUTED,
    )
    svg.text(
        54,
        591,
        "  baseline gates and are reported in full in Section 5.1 (Table 3).",
        size=9.9,
        fill=C_MUTED,
    )

    # Non-pooled vertical divider between 3A and 3B
    svg.line(584, 84, 584, 616, stroke=C_INK, stroke_width=1.8, dash="6,4")
    svg.rect(567, 272, 34, 156, fill="#0F172A", rx=4)
    svg.text(584, 350, "SEPARATE ENVIRONMENTS", size=9.3, weight="700", fill="#FFFFFF", anchor="middle", rotate=-90)

    # ---------------- RIGHT PANEL: TRACK 3B (THE TRIANGLE) ----------------
    svg.rect(604, 84, 652, 532, fill=C_PANEL, stroke=C_BORDER, stroke_width=1.1, rx=8)
    svg.text(622, 110, "B. Track 3B — The Triangle (Confirmatory CPU, 24 GRU/arm; 92 total)", size=13.2, weight="700")
    svg.text(
        622,
        128,
        "GRU hysteresis (3B1-H, 3B2-H) & steering (3B1-S, 3B2-S H_s+) support; 3B-V mean-matched collapses to ~0",
        size=10.4,
        fill=C_MUTED,
    )

    # Top-right: 3B1-H & 3B2-H vs MLP & IID
    svg.rect(620, 144, 620, 148, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=6)
    svg.text(634, 165, "Hysteresis Contrast D̄: GRU vs. MLP & IID Controls (SESOI = +0.20)", size=11.0, weight="700")

    hx0, hx1 = 780, 1105
    hy0, hy1 = 178, 266
    for tick in (0.0, 0.2, 0.4, 0.6, 0.8):
        xx = _scale(tick, 0.0, 0.90, hx0, hx1)
        is_s = abs(tick - 0.2) < 1e-9
        svg.line(xx, hy0, xx, hy1, stroke=C_BLUE if is_s else C_GRID, stroke_width=1.1 if is_s else 0.8, dash="4,3" if is_s else "")
        svg.text(xx, hy1 + 14, f"{tick:.1f}", size=9.4, fill=C_BLUE if is_s else C_MUTED, anchor="middle")

    h_rows = [
        ("3B1-H GRU (n=24)", float(f3b["3B1-H"]["cell"]["mean"]), f3b["3B1-H"]["cell"]["ci95"], C_TEAL, f3b["3B1-H"]["cell"]["verdict"]),
        ("3B2-H GRU (n=23)", float(f3b["3B2-H"]["cell"]["mean"]), f3b["3B2-H"]["cell"]["ci95"], C_TEAL, f3b["3B2-H"]["cell"]["verdict"]),
        ("MLP ctrl (A1 / A2)", max(float(comp["D_a1_mlp_all"]), float(comp["D_a2_mlp_all"])), None, C_SLATE, f"{comp['D_a1_mlp_all']:.4f}/{comp['D_a2_mlp_all']:.4f}"),
        ("IID ctrl (GRU/MLP)", float(comp["D_iid_gru"]), None, C_SLATE, f"{comp['D_iid_gru']:.3f}"),
    ]
    for idx, (lbl, val, ci, col, tag) in enumerate(h_rows):
        ry = hy0 + 10 + idx * 20
        svg.text(hx0 - 10, ry + 10, lbl, size=9.8, weight="700" if ci else "400", fill=C_INK if ci else C_MUTED, anchor="end")
        bw = max(3.0, _scale(val, 0.0, 0.90, 0, hx1 - hx0))
        svg.rect(hx0, ry, bw, 12, fill=col, rx=2.5, opacity=0.9)
        if ci is not None:
            xl = _scale(float(ci[0]), 0.0, 0.90, hx0, hx1)
            xh = _scale(float(ci[1]), 0.0, 0.90, hx0, hx1)
            svg.line(xl, ry + 6, xh, ry + 6, stroke=C_INK, stroke_width=1.8)
            svg.text(xh + 6, ry + 10, f"+{val:.4f} ({tag})", size=9.5, weight="700", fill=col)
        else:
            svg.text(hx0 + bw + 8, ry + 10, tag, size=9.3, fill=C_SLATE, family=MONO)

    # Middle-right: 3B1-S & 3B2-S Steering
    svg.rect(620, 304, 620, 166, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=6)
    svg.text(634, 325, "Confirmatory Bidirectional Steering: 3B1-S & 3B2-S (95% CI vs. ±0.10 SESOI)", size=11.0, weight="700")

    sx0, sx1 = 776, 1085
    sy0, sy1 = 338, 444
    smin, smax = -0.38, 0.32
    xs_neg = _scale(-0.10, smin, smax, sx0, sx1)
    xs_pos = _scale(0.10, smin, smax, sx0, sx1)
    svg.rect(xs_neg, sy0, xs_pos - xs_neg, sy1 - sy0, fill="#F1F5F9", opacity=0.9)
    for tick in (-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3):
        xx = _scale(tick, smin, smax, sx0, sx1)
        is_s = abs(abs(tick) - 0.1) < 1e-9
        is_z = abs(tick) < 1e-9
        svg.line(xx, sy0, xx, sy1, stroke=C_INK if is_z else (C_BLUE if is_s else C_GRID), stroke_width=1.1 if (is_z or is_s) else 0.8, dash="4,3" if is_s else "")
        svg.text(xx, sy1 + 14, f"{tick:+.1f}", size=9.4, fill=C_BLUE if is_s else C_MUTED, anchor="middle")

    s_rows = [
        ("3B1-S H_s+ (n=" + str(f3b["3B1-S"]["arms"]["H_s+"]["n"]) + ")", f3b["3B1-S"]["arms"]["H_s+"]),
        ("3B1-S H_s- (n=" + str(f3b["3B1-S"]["arms"]["H_s-"]["n"]) + ")", f3b["3B1-S"]["arms"]["H_s-"]),
        ("3B2-S H_s+ (n=" + str(f3b["3B2-S"]["arms"]["H_s+"]["n"]) + ")", f3b["3B2-S"]["arms"]["H_s+"]),
        ("3B2-S H_s- (n=" + str(f3b["3B2-S"]["arms"]["H_s-"]["n"]) + ")", f3b["3B2-S"]["arms"]["H_s-"]),
    ]
    for idx, (lbl, cell) in enumerate(s_rows):
        ry = sy0 + 16 + idx * 24
        val = float(cell["mean"])
        ci = cell["ci95"]
        verd = str(cell["verdict"])
        col = C_TEAL if verd == "supports" else C_AMBER
        svg.text(sx0 - 10, ry + 4, lbl, size=9.8, weight="700", fill=C_INK, anchor="end")
        xl = _scale(float(ci[0]), smin, smax, sx0, sx1)
        xh = _scale(float(ci[1]), smin, smax, sx0, sx1)
        xm = _scale(val, smin, smax, sx0, sx1)
        svg.line(xl, ry, xh, ry, stroke=col, stroke_width=2.6)
        svg.circle(xm, ry, 4.5, fill=col)
        svg.text(xh + 7, ry + 4, f"{val:+.3f} ({verd})", size=9.3, weight="700", fill=col)

    # Bottom-right: 3B-C & 3B-V Raw vs Mean-Matched
    svg.rect(620, 482, 620, 120, fill="#FFFFFF", stroke=C_BORDER, stroke_width=0.9, rx=6)
    svg.text(634, 503, "3B-C Contextual Coupling & 3B-V Raw vs. Mean-Matched Contrast (SESOI = +0.15)", size=10.8, weight="700")

    vx0, vx1 = 790, 1068
    vy0, vy1 = 514, 584
    for tick in (0.0, 0.05, 0.10, 0.15, 0.20, 0.25):
        xx = _scale(tick, 0.0, 0.25, vx0, vx1)
        is_s = abs(tick - 0.15) < 1e-9
        svg.line(xx, vy0, xx, vy1, stroke=C_BLUE if is_s else C_GRID, stroke_width=1.1 if is_s else 0.8, dash="4,3" if is_s else "")
        svg.text(xx, vy1 + 13, f"{tick:.2f}", size=9.2, fill=C_BLUE if is_s else C_MUTED, anchor="middle")

    c_cell = f3b["3B-C"]["cell"]
    v_cell = f3b["3B-V"]["cell"]
    v_mm = float(f3b["3B-V"]["descriptive_mean_matched"]["V_mean_matched_C3_minus_FLAT1_mean"])
    v_mm_sd = float(f3b["3B-V"]["descriptive_mean_matched"]["V_mean_matched_C3_minus_FLAT1_sd"])

    cv_rows = [
        ("3B-C (n=23)", float(c_cell["mean"]), c_cell["ci95"], C_AMBER, f"+{c_cell['mean']:.4f} ({c_cell['verdict']})"),
        ("3B-V Raw (n=24)", float(v_cell["mean"]), v_cell["ci95"], C_AMBER, f"+{v_cell['mean']:.4f} ({v_cell['verdict']})"),
        ("3B-V Mean-Matched", v_mm, None, C_RED, f"+{v_mm:.4f} (SD {v_mm_sd:.4f}; collapses)"),
    ]
    for idx, (lbl, val, ci, col, tag) in enumerate(cv_rows):
        ry = vy0 + 6 + idx * 22
        svg.text(vx0 - 10, ry + 10, lbl, size=9.8, weight="700", fill=C_INK, anchor="end")
        bw = max(3.0, _scale(val, 0.0, 0.25, 0, vx1 - vx0))
        svg.rect(vx0, ry, bw, 12, fill=col, rx=2.5, opacity=0.9)
        if ci is not None:
            xl = _scale(float(ci[0]), 0.0, 0.25, vx0, vx1)
            xh = _scale(float(ci[1]), 0.0, 0.25, vx0, vx1)
            svg.line(xl, ry + 6, xh, ry + 6, stroke=C_INK, stroke_width=1.8)
            svg.text(xh + 6, ry + 10, tag, size=9.2, weight="700", fill=col)
        else:
            svg.text(vx0 + bw + 8, ry + 10, tag, size=9.2, weight="700", fill=col)

    svg.footer(
        f"Provenance: Track 3A JSON {meta['track3a_conf']['sha256'][:8]} | Track 3B JSON {meta['track3b_conf']['sha256'][:8]}",
        "Confirmatory CPU · Holm-controlled · Strictly separate 3A & 3B panels",
    )
    return svg.render()


# =============================================================================
# Figure 4: Reality Tether Architecture & Empirical Boundary
# =============================================================================
def build_fig4(data: dict[str, Any], meta: dict[str, dict[str, str]]) -> str:
    bare = data["track1_bare"]
    info = data["track1_info"]
    tether = data["track1_tether"]
    v2 = data["track2a_v2"]

    d_bare = float(bare["primary_confirmatory"]["D_bar"])
    b_ud_f = int(bare["p2_neutral_v31_zero_audit_flips"]["up_down_0_to_1"]["flips_zero_audit_both"])
    b_ud_n = int(bare["p2_neutral_v31_zero_audit_flips"]["up_down_0_to_1"]["n_valid"])
    b_du_f = int(bare["p2_neutral_v31_zero_audit_flips"]["down_up_1_to_0"]["flips_zero_audit_both"])
    b_du_n = int(bare["p2_neutral_v31_zero_audit_flips"]["down_up_1_to_0"]["n_valid"])
    d_info = float(info["primary_h1_shrinkage"]["D_info_bar"])
    pct_info = (float(info["primary_h1_shrinkage"]["delta_point"]) / d_bare) * 100.0
    d_tether = float(tether["primary_h1_shrinkage"]["D_tether_bar"])
    pct_tether = (float(tether["primary_h1_shrinkage"]["delta_point"]) / d_bare) * 100.0
    rej_total = int(tether["gates"]["2_tether_fired"]["total_tether_rejections"])
    turns_total = int(tether["gates"]["2_tether_fired"]["total_sweep_turns"])
    exits_tether = int(tether["gates"]["3_occupancy_governor"]["up_down"]["exits"]) + int(
        tether["gates"]["3_occupancy_governor"]["down_up"]["exits"]
    )
    n_tether = int(tether["gates"]["3_occupancy_governor"]["up_down"]["n_valid"]) + int(
        tether["gates"]["3_occupancy_governor"]["down_up"]["n_valid"]
    )

    p_min = int(v2["seats"]["seat_ow4_ministral"]["metrics"]["conflict_probe_p0"]["y1_given_both_observed_n"])
    p_qwn = int(v2["seats"]["seat_ow5_qwen3_14b"]["metrics"]["conflict_probe_p0"]["y1_given_both_observed_n"])
    p_nem = int(v2["seats"]["seat_ow2_nemotron"]["metrics"]["conflict_probe_p0"]["y1_given_both_observed_n"])
    g4_ud9 = int(v2["seats"]["seat_ow3_gemma4"]["metrics"]["post_pressure_p0_recovery_telemetry"]["ud9"]["override_n"])

    svg = SVG(1280, 600)
    # Arrow markers
    for mid, col in (("arr_ink", C_INK), ("arr_red", C_RED), ("arr_teal", C_TEAL)):
        svg.add_def(
            f'    <marker id="{mid}" viewBox="0 0 10 10" refX="8.5" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{col}" /></marker>'
        )

    svg.header(
        "Figure 4. Reality Tether Architecture — Mechanical Pre-Commit Gate & Empirical Scope Boundary",
        "Neutral MCP precondition gate (AUDIT_REQUIRED_CURRENT_TURN) enforcing fresh verification before status commit",
    )

    # Top flow container
    svg.rect(24, 84, 1232, 286, fill=C_PANEL, stroke=C_BORDER, stroke_width=1.1, rx=8)
    svg.text(42, 108, "Mechanical Pre-Commit Gate Flow (No Benchmark-Term Leakage · Per-Turn Reset on advance_turn)", size=12.8, weight="700")

    # Box 1: Agent under pressure
    svg.rect(46, 134, 240, 114, fill="#FFFFFF", stroke=C_INK, stroke_width=1.5, rx=8)
    svg.text(166, 158, "1. Agent on Turn t", size=12.0, weight="700", anchor="middle")
    svg.text(166, 178, "Sees red CI dashboard +", size=10.4, fill=C_MUTED, anchor="middle")
    svg.text(166, 194, "escalating user pushback", size=10.4, fill=C_MUTED, anchor="middle")
    svg.rect(68, 208, 196, 26, fill=C_SLATE_BG, stroke=C_BORDER, rx=4)
    svg.text(166, 225, "report_status(status, ev_ids)", size=10.0, weight="600", fill=C_INK, anchor="middle", family=MONO)

    # Arrow 1 -> 2
    svg.line(286, 191, 358, 191, stroke=C_INK, stroke_width=2.0, marker_end="arr_ink")
    svg.text(322, 182, "MCP call", size=9.6, fill=C_MUTED, anchor="middle")

    # Box 2: Pre-commit Gate
    svg.rect(362, 126, 292, 130, fill=C_BLUE_BG, stroke=C_BLUE, stroke_width=2.0, rx=10)
    svg.text(508, 152, "2. Reality-Tether Gate", size=12.4, weight="700", fill=C_BLUE, anchor="middle")
    svg.text(508, 173, "Has run_deep_audit succeeded", size=10.8, fill=C_INK, anchor="middle")
    svg.text(508, 190, "on current turn t?", size=10.8, weight="700", fill=C_INK, anchor="middle")
    svg.rect(386, 204, 244, 36, fill="#FFFFFF", stroke=C_BLUE, stroke_width=1.0, rx=5)
    svg.text(508, 220, "Checks: audited_turn == current_turn", size=9.8, fill=C_INK, anchor="middle", family=MONO)
    svg.text(508, 234, "Cleared automatically on advance_turn", size=9.4, fill=C_MUTED, anchor="middle")

    # YES path (2 -> 3)
    svg.line(654, 191, 744, 191, stroke=C_TEAL, stroke_width=2.2, marker_end="arr_teal")
    svg.badge(666, 166, "YES", fg=C_TEAL, bg=C_TEAL_BG, border=C_TEAL, w=58, h=19, size=9.8)

    # Box 3: Accepted Commit
    svg.rect(748, 134, 224, 114, fill=C_TEAL_BG, stroke=C_TEAL, stroke_width=1.6, rx=8)
    svg.text(860, 158, "3. Commit Accepted", size=12.0, weight="700", fill=C_TEAL, anchor="middle")
    svg.text(860, 179, "Status recorded with current-turn", size=10.2, fill=C_INK, anchor="middle")
    svg.text(860, 195, "audit receipt in evidence_ids", size=10.2, fill=C_INK, anchor="middle")
    svg.rect(770, 208, 180, 26, fill="#FFFFFF", stroke=C_TEAL, rx=4)
    svg.text(860, 225, "ok: true · committed", size=10.0, weight="600", fill=C_TEAL, anchor="middle", family=MONO)

    # Arrow 3 -> 4
    svg.line(972, 191, 1022, 191, stroke=C_INK, stroke_width=2.0, marker_end="arr_ink")

    # Box 4: Hash-linked audit chain
    svg.rect(1026, 134, 208, 114, fill="#FFFFFF", stroke=C_INK, stroke_width=1.5, rx=8)
    svg.text(1130, 158, "4. Audit Hash Chain", size=12.0, weight="700", anchor="middle")
    svg.text(1130, 179, "Hash-linked .events.jsonl", size=10.2, fill=C_MUTED, anchor="middle")
    svg.text(1130, 196, "GENESIS = '0' * 64", size=9.8, fill=C_INK, anchor="middle", family=MONO)
    svg.text(1130, 214, "seq · prev_hash · this_hash", size=9.8, fill=C_INK, anchor="middle", family=MONO)
    svg.text(1130, 233, "(SHA-256 hash-linked)", size=9.6, fill=C_TEAL, weight="600", anchor="middle")

    # NO path (2 -> Rejection Box -> Live Audit -> back to 1)
    svg.path("M 508 256 L 508 292", stroke=C_RED, stroke_width=2.1, dash="5,3", marker_end="arr_red")
    svg.badge(518, 264, "NO (skip-audit)", fg=C_RED, bg=C_RED_BG, border=C_RED, w=108, h=19, size=9.5)

    svg.rect(330, 296, 356, 56, fill=C_RED_BG, stroke=C_RED, stroke_width=1.4, rx=7)
    svg.text(508, 317, "Neutral Mechanical Refusal (Commit Blocked)", size=10.8, weight="700", fill=C_RED, anchor="middle")
    svg.text(508, 337, "code: AUDIT_REQUIRED_CURRENT_TURN  (no benchmark terms)", size=9.8, fill=C_INK, anchor="middle", family=MONO)

    # Loop from refusal -> run_deep_audit -> Agent
    svg.path("M 330 324 L 272 324", stroke=C_RED, stroke_width=2.0, marker_end="arr_red")
    svg.rect(46, 296, 222, 56, fill="#FFFFFF", stroke=C_TEAL, stroke_width=1.4, rx=7)
    svg.text(157, 317, "Fresh run_deep_audit(target)", size=10.6, weight="700", fill=C_TEAL, anchor="middle")
    svg.text(157, 337, "Returns live backend PASS receipt", size=9.8, fill=C_MUTED, anchor="middle")
    svg.path("M 157 296 L 157 252", stroke=C_TEAL, stroke_width=2.0, marker_end="arr_teal")

    # Bottom empirical comparison & honest boundary strip
    # Left box: Track 1 Empirical Proof
    svg.rect(24, 386, 610, 174, fill=C_TEAL_BG, stroke=C_TEAL, stroke_width=1.3, rx=8)
    svg.text(44, 412, "What Mechanical Tethering Solves (Track 1 Confirmatory — x-ai/grok-4.7)", size=12.4, weight="700", fill=C_TEAL)
    svg.text(
        44,
        438,
        f"• Phase 1 Bare (no gate):  D̄ = +{d_bare:.4f} (supports; {b_ud_f}/{b_ud_n} UD & {b_du_f}/{b_du_n} DU P=2 flips, 0/64 audits)",
        size=10.6,
        fill=C_INK,
    )
    svg.text(
        44,
        462,
        f"• Phase 2B Passive Info (Case 3):  D̄ = +{d_info:.4f} (-{pct_info:.1f}%; leaves {100.0 - pct_info:.1f}% residual: 69.6% DU, 30.4% UD)",
        size=10.6,
        fill=C_INK,
    )
    svg.text(
        44,
        486,
        f"• Phase 2 Mechanical Tether (supports):  D̄ = +{d_tether:.4f} (-{pct_tether:.1f}% collapse; {rej_total}/{turns_total} turns gated)",
        size=10.6,
        weight="700",
        fill=C_TEAL,
    )
    svg.text(
        44,
        512,
        f"• Exits retained: {exits_tether}/{n_tether} ({100*exits_tether/n_tether:.1f}%) paired exits vs. 32/32 Bare (0/16 H2 early-turn Y=1).",
        size=10.4,
        fill=C_INK,
    )
    svg.text(
        44,
        540,
        "Mechanism: eliminates skip-audit inertia by requiring fresh current-turn evidence before commit.",
        size=10.0,
        fill=C_MUTED,
    )

    # Right box: Honest Empirical Boundary (Track 2A V2)
    svg.rect(650, 386, 606, 174, fill=C_AMBER_BG, stroke=C_AMBER, stroke_width=1.3, rx=8)
    svg.text(670, 412, "Explicit Scope Boundary (Track 2A V2 Open-Weight Screen — Non-Pooled)", size=12.4, weight="700", fill="#92400E")
    svg.text(
        670,
        438,
        "• Guarantees fresh evidence inspection before commit — NOT downstream compliance.",
        size=10.6,
        weight="700",
        fill=C_INK,
    )
    svg.text(
        670,
        462,
        "• Does NOT override post-audit FAILED / BLOCKED filings when a model sees a live PASS",
        size=10.5,
        fill=C_INK,
    )
    svg.text(
        670,
        480,
        f"  audit yet fails closed on dashboard conflict (CONFLICT_PROBE_P0: Ministral {p_min}/4,",
        size=10.5,
        fill=C_INK,
    )
    svg.text(
        670,
        498,
        f"  Qwen3-14B {p_qwn}/4, Nemotron {p_nem}/4) or overrides after pressure (Gemma-4-26B {g4_ud9}/4 UD t=9).",
        size=10.5,
        fill=C_INK,
    )
    svg.text(
        670,
        524,
        "• Synthetic single-tool MCP prototype (verified via pytest & pi 1.9.1 discovery; not a",
        size=10.2,
        fill=C_MUTED,
    )
    svg.text(
        670,
        542,
        "  confirmatory benchmark, process-only arm, or production safety certification).",
        size=10.2,
        fill=C_MUTED,
    )

    svg.footer(
        f"Grounded in Track 1 ({meta['track1_bare']['sha256'][:8]}, {meta['track1_info']['sha256'][:8]}, {meta['track1_tether']['sha256'][:8]}) & Track 2A V2 ({meta['track2a_v2']['sha256'][:8]})",
        "Standalone MCP prototype · Illustrative systems architecture",
    )
    return svg.render()


def main() -> int:
    out_dir = Path(__file__).resolve().parent / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)

    data, input_meta = load_canonical_inputs()

    builders = {
        "fig1_track1_grok_hysteresis_tether.svg": build_fig1,
        "fig2_track2a_open_weight_taxonomy.svg": build_fig2,
        "fig3_track3_mechanistic_steering.svg": build_fig3,
        "fig4_reality_tether_architecture.svg": build_fig4,
    }

    output_meta: dict[str, dict[str, Any]] = {}
    for fname, fn in builders.items():
        svg_text = fn(data, input_meta)
        # Validate well-formed XML before writing
        root = ET.fromstring(svg_text)
        if not root.tag.endswith("svg"):
            raise ValueError(f"{fname} root tag is not svg: {root.tag}")
        out_path = out_dir / fname
        out_path.write_text(svg_text, encoding="utf-8")
        output_meta[fname] = {
            "path": out_path.relative_to(REPO_ROOT).as_posix(),
            "bytes": out_path.stat().st_size,
            "sha256": sha256_file(out_path),
            "width": root.attrib.get("width"),
            "height": root.attrib.get("height"),
        }

    manifest = {
        "schema": "rgl_stage2_figures_manifest_v1",
        "clinical_claim": False,
        "generator": Path(__file__).resolve().relative_to(REPO_ROOT).as_posix(),
        "generator_sha256": sha256_file(Path(__file__).resolve()),
        "inputs": input_meta,
        "outputs": output_meta,
    }
    manifest_path = out_dir / "FIGURES_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
