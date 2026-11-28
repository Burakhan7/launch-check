"""§7 Kanıt: asgari alıntı + maskeli, tekrarlanabilir curl. Tam secret/token/kişisel veri yok."""

import json

from launchcheck.active.engine.client import ActiveResponse
from launchcheck.active.evidence import capture, mask_text, to_curl
from tests.checks.helpers import fake_token

JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJyb2xlIjoic2VydmljZV9yb2xlIiwiaXNzIjoic3VwYWJhc2UifQ."
    "Q2xhdWRlLWZha2Utc2lnbmF0dXJlLWZvci10ZXN0cw"
)
OPENAI = fake_token("sk-proj-", 48)


def response(
    body: bytes, url: str = "https://siten.com/rest/v1/profiles?select=*"
) -> ActiveResponse:
    return ActiveResponse(
        method="GET",
        url=url,
        status=200,
        headers={
            "content-type": "application/json",
            "access-control-allow-origin": "*",
            "set-cookie": "session=abcdef1234567890abcdef",
            "x-internal-trace": "gizli",
        },
        body=body,
        truncated=False,
        elapsed_ms=12,
    )


def test_capture_masks_secrets_and_personal_data() -> None:
    rows = [
        {"id": 1, "email": "ayse.yilmaz@ornek-musteri.com", "phone": "+90 532 123 45 67"},
        {"id": 2, "api_key": OPENAI, "token": JWT},
    ]
    evidence = capture(
        response(json.dumps(rows).encode() * 20),
        request_headers={"apikey": JWT, "Authorization": f"Bearer {JWT}", "Accept": "*/*"},
    )
    dumped = json.dumps(evidence, ensure_ascii=False)
    for secret in (
        JWT,
        OPENAI,
        "ayse.yilmaz@ornek-musteri.com",
        "532 123 45 67",
        "abcdef1234567890",
    ):
        assert secret not in dumped
    assert len(evidence["response"]["excerpt"]) <= 300  # tam gövde yok
    assert evidence["response"]["headers"] == {
        "content-type": "application/json",
        "access-control-allow-origin": "*",
    }
    assert evidence["request"] == {
        "method": "GET",
        "url": "https://siten.com/rest/v1/profiles?select=*",
    }
    assert evidence["curl"].startswith("curl -sS -X GET 'https://siten.com/rest/v1/profiles")
    assert "-H 'Accept: */*'" in evidence["curl"]


def test_proof_replaces_body_excerpt() -> None:
    evidence = capture(response(b'[{"id":1,"secret":"x"}]'), proof="1 satır döndü (id)")
    assert evidence["response"]["excerpt"] == "1 satır döndü (id)"


def test_query_values_and_path_tokens_masked_in_curl() -> None:
    url = f"https://siten.com/api/{OPENAI}/x?apikey={JWT}&limit=1"
    curl = to_curl("GET", url, {"X-LaunchCheck-Scan": "3f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f"})
    assert OPENAI not in curl and JWT not in curl
    assert "limit=1" in curl  # zararsız değer kalır (kanıt tekrar üretilebilsin)
    assert "apikey=eyJhbG…" in curl  # hassas adlı parametre her zaman maskeli
    assert "X-LaunchCheck-Scan: 3f1c2d4e-5a6b-4c7d-8e9f-0a1b2c3d4e5f" in curl  # bizim kimliğimiz


def test_mask_text_keeps_ordinary_words() -> None:
    assert mask_text("Kullanıcı bulunamadı, lütfen tekrar deneyin.") == (
        "Kullanıcı bulunamadı, lütfen tekrar deneyin."
    )
