# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""Design tokens shared with the website (``DESIGN.md``), and the WCAG contrast check the tests run on them."""

from __future__ import annotations

TOKENS: dict[str, str] = {
    "bg-0": "#0D0C0B",
    "bg-1": "#141311",
    "bg-2": "#1A1917",
    "bg-3": "#22211E",
    "line": "#2C2A26",
    "text-1": "#F3EFE6",
    "text-2": "#B4ADA0",
    "text-3": "#9A9285",
    "accent": "#E25B2A",
    "accent-text": "#EC7C4A",
    "ok": "#6FBF73",
    "warn": "#E0B04B",
    "bad": "#EF6F5E",
    "info": "#8FB3D9",
}

PRINT_TOKENS: dict[str, str] = {
    "bg-0": "#F4F1EA",
    "bg-1": "#FFFFFF",
    "bg-2": "#FAF8F4",
    "bg-3": "#F1EDE5",
    "line": "#D9D3C7",
    "text-1": "#14120F",
    "text-2": "#3D3934",
    "text-3": "#5C564D",
    "accent": "#C4471B",
    "accent-text": "#A63A12",
    "ok": "#256B29",
    "warn": "#8A5A00",
    "bad": "#B3261E",
    "info": "#2F5F8F",
}
"""Light tokens for printing (and saving as PDF), checked to the same contrast rules."""

TEXT_ON: dict[str, tuple[str, ...]] = {
    "text-1": ("bg-0", "bg-1", "bg-2", "bg-3"),
    "text-2": ("bg-0", "bg-1", "bg-2", "bg-3"),
    "text-3": ("bg-0", "bg-1", "bg-2", "bg-3"),
    "accent-text": ("bg-0", "bg-1", "bg-2", "bg-3"),
    "ok": ("bg-1", "bg-2", "bg-3"),
    "warn": ("bg-1", "bg-2", "bg-3"),
    "bad": ("bg-1", "bg-2", "bg-3"),
    "info": ("bg-1", "bg-2", "bg-3"),
}
"""Every text colour the report uses, and the backgrounds it is used on. Each pair must reach 4.5:1."""

FILL_ON: dict[str, tuple[str, ...]] = {"accent": ("bg-2", "bg-3"), "text-3": ("bg-2", "bg-3")}
"""Chart fills next to their track colours. Graphics need 3:1 (WCAG 1.4.11)."""

MIN_TEXT_CONTRAST = 4.5
MIN_GRAPHIC_CONTRAST = 3.0


def _linear(channel: int) -> float:
    c = channel / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    """WCAG 2 relative luminance of ``#RRGGBB``."""
    value = hex_colour.lstrip("#")
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def contrast(foreground: str, background: str) -> float:
    """WCAG 2 contrast ratio, from 1 to 21."""
    a, b = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def failing_pairs(tokens: dict[str, str]) -> list[str]:
    """Token pairs below the contrast rules; empty when the palette passes."""
    failures = []
    for rules, minimum in ((TEXT_ON, MIN_TEXT_CONTRAST), (FILL_ON, MIN_GRAPHIC_CONTRAST)):
        for fg, backgrounds in rules.items():
            for bg in backgrounds:
                ratio = contrast(tokens[fg], tokens[bg])
                if ratio < minimum:
                    failures.append(f"{fg} on {bg}: {ratio:.2f}")
    return failures


def css_variables(tokens: dict[str, str]) -> str:
    return "".join(f"--{name}:{value};" for name, value in tokens.items())
