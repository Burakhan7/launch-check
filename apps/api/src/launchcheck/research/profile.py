"""Araştırma profili: başkasının sitesine bakarken çalışan güvenli check kümesi (docs/RESEARCH.md).

Kural: sadece normal bir ziyaretçinin göreceği şeylere bakılır (AGENTS §1 ilke 4: rakip ve üçüncü
taraf sitelerde güvenlik check'i çalışmaz). Bu yüzden:
- Güvenlik kategorisindeki check'ler (açık dosya, sızan anahtar, alt alan adı...) çalışmaz.
- Gizli yol yoklaması yapılmaz: sadece herkese açık bilinen yollar istenir.
- Faz 1 check'leri çalışır. İstenirse (`--deep`) Faz 2'nin tarayıcı modülleri de çalışır:
  sadece render ve huni yürüyüşü; yönetim rotası yoklaması, kaynak haritası ve rota manifestosu
  çekme kapalıdır (`research.deep`).
"""

from launchcheck.checks.base import Category, Check, TargetType
from launchcheck.checks.registry import Registry
from launchcheck.collectors.web_collector import WebContext

RESEARCH_PHASE = 1
DEEP_PHASE = 2
EXCLUDED_CATEGORIES = frozenset({Category.SECURITY})
# Kategori yanlış girilse bile güvenlik ailesi çalışmasın; indirme check'i dosya çeker.
EXCLUDED_PREFIXES = (
    "web.files.",
    "web.secrets.",
    "web.security.",
    "web.downloads.",
)
# Her ziyaretçinin ve arama motorunun istediği yollar. Gerisi istenmez.
PUBLIC_PROBE_PATHS = frozenset({"/robots.txt", "/sitemap.xml", "/favicon.ico"})


def is_research_safe(check: Check, max_phase: int = RESEARCH_PHASE) -> bool:
    if check.target != TargetType.WEB or check.phase > max_phase:
        return False
    if check.category in EXCLUDED_CATEGORIES:
        return False
    return not check.id.startswith(EXCLUDED_PREFIXES)


def research_checks(registry: Registry) -> list[Check]:
    return [c for c in registry.for_target(TargetType.WEB, RESEARCH_PHASE) if is_research_safe(c)]


def guard_context(ctx: WebContext) -> WebContext:
    """Bağlamı araştırma moduna alır: listede olmayan yol yoklanmaz."""
    ctx.allowed_probe_paths = PUBLIC_PROBE_PATHS
    return ctx
