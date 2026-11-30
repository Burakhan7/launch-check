"""A1.10 canlı turda bulunan hata: NUL içeren yük (`%00`) denetim kaydına gerçek NUL olarak girdi,
Postgres reddetti, tarama fail-closed durdu. Testler SQLite kullandığı (NUL'u kabul eder) için
yakalanmamıştı; burada DB'ye giden her metnin NUL'suz olduğu doğrulanır."""

import json

from launchcheck.active.audit import url_template
from launchcheck.active.pgsafe import NUL_TEXT, pg_json, pg_text


def test_pg_text_replaces_nul_visibly() -> None:
    assert pg_text("a\x00b") == f"a{NUL_TEXT}b"
    assert pg_text("temiz metin") == "temiz metin"


def test_pg_text_replaces_lone_surrogates() -> None:
    cleaned = pg_text("x\udcffy")
    cleaned.encode("utf-8")  # hata vermemeli
    assert cleaned.startswith("x") and cleaned.endswith("y")


def test_pg_json_cleans_nested_values_and_keys() -> None:
    data = {"k\x00": ["v\x00", {"inner": "a\x00"}], "n": 3, "t": ("b\x00",), "none": None}
    cleaned = pg_json(data)
    dumped = json.dumps(cleaned)
    assert "\\u0000" not in dumped
    assert cleaned["n"] == 3 and cleaned["none"] is None


def test_url_template_with_encoded_nul_in_query_key() -> None:
    template = url_template("https://example.com/search?q%00=1&id=5")
    assert "\x00" not in template
    assert template.startswith("https://example.com/search?")


def test_url_template_with_nul_in_path() -> None:
    assert "\x00" not in url_template("https://example.com/a\x00b/c")


def test_url_template_unchanged_for_normal_urls() -> None:
    assert (
        url_template("https://example.com/users/123?x=1") == "https://example.com/users/{id}?x={v}"
    )
