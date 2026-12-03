"""Faz 3 Seviye B parolalı giriş işi (PHASE3-ASAMA2 §2 seçenek 3).

Başlıksız tarayıcı gerektirdiği için worker-deep'te (deep kuyruğu) koşar. Faz 2 kodu Faz 3'e
bağımlı olmasın diye iş burada durur; `deep_settings.py` yalnızca bu modülü kaydeder (faz ayrımı
testi bu tek istisnayı açıkça bilir).
"""

from typing import Any

from launchcheck.config import get_settings


async def run_phase3_login(ctx: dict[str, Any], setup_id: str, account: str) -> str | None:
    """Faz 3 Seviye B: e-posta + parolayla başlıksız tarayıcıda giriş (PHASE3-ASAMA2 §2 seçenek 3).
    İş argümanlarında parola YOK: giriş bilgisi kasadan okunur ve hemen silinir (login.py)."""
    from launchcheck.active.auth.browser_login import PlaywrightLoginDriver
    from launchcheck.active.auth.login import LoginPolicy, run_password_login
    from launchcheck.active.auth.setup import SetupStore
    from launchcheck.active.auth.vault import make_vault
    from launchcheck.active.backends import guarded_getter
    from launchcheck.deep.browser.launcher import BrowserLimits
    from launchcheck.security.ssrf import UrlGuard

    settings = get_settings()
    vault = make_vault(
        ctx["redis"], settings.phase3_session_vault_key, settings.phase3_session_max_ttl_s
    )
    if not settings.phase3_enabled or vault is None or account not in ("a", "b"):
        return None
    store = SetupStore(ctx["redis"], vault, settings.phase3_session_max_ttl_s)
    guard = UrlGuard(timeout_s=settings.dns_timeout_s)
    driver = PlaywrightLoginDriver(
        guard, settings.bot_user_agent, BrowserLimits.from_settings(settings)
    )
    get = guarded_getter(guard, settings.phase3_request_timeout_s)
    policy = LoginPolicy(
        code_wait_s=settings.phase3_login_code_wait_s,
        identity_words=settings.phase3_login_identity_path_words,
        unsafe_words=settings.phase3_auth_unsafe_path_words,
        max_candidates=settings.phase3_login_check_candidates,
    )
    return await run_password_login(store, driver, get, setup_id, account, policy)  # type: ignore[arg-type]
