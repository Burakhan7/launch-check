"""Kapsam kilidi (docs/PHASE3-ASAMA0.md §3.3).

Bir tarama, sahipliği doğrulanmış origin'lerin kümesini taşır. Aktif istek ancak hedefin şeması,
host'u ve portu bu kümedeki bir origin ile **birebir** aynıysa gider:

- Sonek benzerliği kapsam değildir: `evil-siten.com` ≠ `siten.com`, `siten.com.evil.io` ≠
  `siten.com`.
- Alt alan adı otomatik kapsamda değildir. Tek istisna (karar 2026-12-03): A+B kurulumunda
  oturumun gerçekten gittiği, doğrulanmış alan adının https/443 alt alan adları (ör. ayrı API
  sunucusu `api.siten.com`) onay anında kapsama yazılır; DNS sahibi alt alan adlarının da
  sahibidir ve DNS her tarama başında yeniden doğrulanır.
- Şema ve port da eşleşmeli: `https://siten.com` doğrulandıysa `http://siten.com` dışarıda.

Kontrol, isteği gönderecek olan nesnenin (httpx.URL) kendi ayrıştırdığı host/port üzerinden yapılır
(`ActiveClient`); böylece "kontrol edilen adres ≠ gönderilen adres" ayrıştırıcı farkı oluşmaz.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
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


# Yol öneki girdilerinde reddedilen biçimler: dizin geçişi ve kodlanmış ayraç/nokta
_UNSAFE_PATH = ("/../", "/./", "%2e", "%2f", "%5c", "\\")


def safe_path(path: str) -> bool:
    lowered = path.lower()
    return not (lowered.endswith("/..") or any(token in lowered + "/" for token in _UNSAFE_PATH))


class Scope:
    """Kapsam = tam origin'ler + (ortak host'lar için) origin + yol öneki çiftleri.

    Yol öneki girdileri Firebase gibi ortak host'larda (`firestore.googleapis.com`) yalnızca bir
    projeyi kapsar: `/v1/projects/<id>/`. Önek her zaman "/" ile biter; böylece `/projects/abc/`
    öneki `/projects/abc-kurban/`'ı kapsamaz. Dizin geçişi (`..`) ve kodlanmış ayraçlar reddedilir.
    """

    def __init__(
        self,
        origins: Iterable[str | Origin],
        paths: Iterable[tuple[str, str]] = (),
    ) -> None:
        parsed: set[Origin] = set()
        for item in origins:
            origin = item if isinstance(item, Origin) else parse_origin(item)
            if origin is None:
                raise ValueError("kapsamda geçersiz origin")
            parsed.add(origin)
        prefixed: set[tuple[Origin, str]] = set()
        for raw_origin, prefix in paths:
            origin = parse_origin(raw_origin)
            if origin is None or not prefix.startswith("/") or not safe_path(prefix):
                raise ValueError("kapsamda geçersiz yol öneki")
            prefixed.add((origin, prefix if prefix.endswith("/") else prefix + "/"))
        if not parsed:
            raise ValueError("kapsam boş olamaz")
        self._origins = frozenset(parsed)
        self._paths = frozenset(prefixed)

    @classmethod
    def from_json(cls, data: dict[str, object] | None) -> "Scope":
        origins = (data or {}).get("origins")
        if not isinstance(origins, list) or not all(isinstance(o, str) for o in origins):
            raise ValueError("kapsam kaydı bozuk")
        paths = (data or {}).get("paths") or []
        if not isinstance(paths, list) or not all(
            isinstance(p, list | tuple) and len(p) == 2 for p in paths
        ):
            raise ValueError("kapsam kaydı bozuk")
        return cls(origins, [(str(a), str(b)) for a, b in paths])

    def to_json(self) -> dict[str, list[Any]]:
        data: dict[str, list[Any]] = {"origins": sorted(str(o) for o in self._origins)}
        if self._paths:
            data["paths"] = sorted([str(o), prefix] for o, prefix in self._paths)
        return data

    @property
    def origins(self) -> frozenset[Origin]:
        return self._origins

    @property
    def paths(self) -> frozenset[tuple[Origin, str]]:
        return self._paths

    def contains(self, origin: Origin | None) -> bool:
        return origin is not None and origin in self._origins

    def _path_allowed(self, origin: Origin | None, path: str) -> bool:
        if origin is None or not safe_path(path):
            return False
        target = path if path.endswith("/") else path + "/"
        return any(o == origin and target.startswith(prefix) for o, prefix in self._paths)

    def is_in_scope(self, url: str) -> bool:
        origin = parse_origin(url)
        if self.contains(origin):
            return True
        try:
            path = urlsplit(url.strip()).path or "/"
        except ValueError:
            return False
        return self._path_allowed(origin, path)

    def allows_host_port(self, host: str, port: int) -> bool:
        """Egress proxy katmanı için: CONNECT'te şema ve yol yoktur, host + port karşılaştırılır.
        Yol öneki girdilerinin host'u da geçer; yol kontrolü istemci katmanındadır."""
        canonical = canonical_host(host)
        hosts = list(self._origins) + [o for o, _ in self._paths]
        return any(o.host == canonical and o.port == port for o in hosts)

    def require(self, scheme: str, host: str, port: int | None, path: str = "/") -> None:
        origin = make_origin(scheme, host, port)
        if not self.contains(origin) and not self._path_allowed(origin, path):
            raise OutOfScopeError(host)
