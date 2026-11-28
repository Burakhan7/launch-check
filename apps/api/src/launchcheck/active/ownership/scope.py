"""Kapsam kilidi (docs/PHASE3-ASAMA0.md §3.3).

Bir tarama, sahipliği doğrulanmış origin'lerin kümesini taşır. Aktif istek ancak hedefin şeması,
host'u ve portu bu kümedeki bir origin ile **birebir** aynıysa gider:

- Sonek benzerliği kapsam değildir: `evil-siten.com` ≠ `siten.com`, `siten.com.evil.io` ≠
  `siten.com`.
- Alt alan adı otomatik kapsamda değildir: `api.siten.com` ayrıca doğrulanmadıkça dışarıda.
- Şema ve port da eşleşmeli: `https://siten.com` doğrulandıysa `http://siten.com` dışarıda.

Kontrol, isteği gönderecek olan nesnenin (httpx.URL) kendi ayrıştırdığı host/port üzerinden yapılır
(`ActiveClient`); böylece "kontrol edilen adres ≠ gönderilen adres" ayrıştırıcı farkı oluşmaz.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from launchcheck.active.errors import OutOfScopeError

DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True, order=True)
class Origin:
    scheme: str
    host: str
    port: int

    def __str__(self) -> str:
        netloc = f"[{self.host}]" if ":" in self.host else self.host
        if self.port != DEFAULT_PORTS.get(self.scheme):
            netloc = f"{netloc}:{self.port}"
        return f"{self.scheme}://{netloc}"


def canonical_host(host: str) -> str | None:
    """Küçük harf, sondaki nokta atılır, IDN punycode'a çevrilir. Geçersizse None."""
    host = host.strip().strip("[]").rstrip(".").lower()
    if not host or any(c in host for c in "/\\@ \t\r\n%"):
        return None
    if ":" in host:  # IPv6 literal
        return host
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return None


def make_origin(scheme: str, host: str, port: int | None) -> Origin | None:
    scheme = scheme.lower()
    if scheme not in DEFAULT_PORTS:
        return None
    canonical = canonical_host(host)
    if canonical is None:
        return None
    return Origin(scheme, canonical, port or DEFAULT_PORTS[scheme])


def parse_origin(url: str) -> Origin | None:
    """URL'nin origin'i. Kullanıcı bilgisi (`user@host`) içeren adresler reddedilir."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.username is not None or parts.password is not None or not parts.hostname:
        return None
    return make_origin(parts.scheme, parts.hostname, port)


class Scope:
    def __init__(self, origins: Iterable[str | Origin]) -> None:
        parsed: set[Origin] = set()
        for item in origins:
            origin = item if isinstance(item, Origin) else parse_origin(item)
            if origin is None:
                raise ValueError("kapsamda geçersiz origin")
            parsed.add(origin)
        if not parsed:
            raise ValueError("kapsam boş olamaz")
        self._origins = frozenset(parsed)

    @classmethod
    def from_json(cls, data: dict[str, object] | None) -> "Scope":
        origins = (data or {}).get("origins")
        if not isinstance(origins, list) or not all(isinstance(o, str) for o in origins):
            raise ValueError("kapsam kaydı bozuk")
        return cls(origins)

    def to_json(self) -> dict[str, list[str]]:
        return {"origins": sorted(str(o) for o in self._origins)}

    @property
    def origins(self) -> frozenset[Origin]:
        return self._origins

    def contains(self, origin: Origin | None) -> bool:
        return origin is not None and origin in self._origins

    def is_in_scope(self, url: str) -> bool:
        return self.contains(parse_origin(url))

    def allows_host_port(self, host: str, port: int) -> bool:
        """Egress proxy katmanı için: CONNECT'te şema yoktur, sadece host + port karşılaştırılır."""
        canonical = canonical_host(host)
        return any(o.host == canonical and o.port == port for o in self._origins)

    def require(self, scheme: str, host: str, port: int | None) -> None:
        origin = make_origin(scheme, host, port)
        if not self.contains(origin):
            raise OutOfScopeError(host)
