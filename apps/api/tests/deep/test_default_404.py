"""Barındırma servislerinin varsayılan 404 sayfası tanıma (web.ux.custom_404_missing)."""

import pytest

from launchcheck.deep.browser.render import DEFAULT_404_MARKERS


# ctrlwhy.web.app gece taraması (20 Ara 2026): Firebase Hosting'in varsayılan 404 sayfası
# 80 kelime ve firebase.google.com linki taşıdığı için "boş" sayılmıyordu.
@pytest.mark.parametrize(
    ("text", "name"),
    [
        (
            "Page Not Found This file does not exist and there was no index.html found in the "
            "current directory or 404.html in the root directory. Why am I seeing this? You may "
            "have deployed the wrong directory for your application.",
            "firebase",
        ),
        ("404 There isn't a GitHub Pages site here. Read the full documentation", "github_pages"),
        (
            "404 File not found The site configured at this address does not contain the "
            "requested file. Read the full documentation for more information about using "
            "GitHub Pages.",
            "github_pages",
        ),
        ("404: NOT_FOUND Code: NOT_FOUND ID: fra1::abc", "vercel"),
    ],
)
def test_default_404_markers_match_hosting_pages(text: str, name: str) -> None:
    assert next(n for n, rx in DEFAULT_404_MARKERS.items() if rx.search(text)) == name


@pytest.mark.parametrize(
    "text",
    [
        "Sorry, we couldn't find that page. Go back home or browse our guides.",
        "Our install guide explains which directory holds index.html for your project.",
    ],
)
def test_default_404_markers_ignore_custom_pages(text: str) -> None:
    assert not any(rx.search(text) for rx in DEFAULT_404_MARKERS.values())
