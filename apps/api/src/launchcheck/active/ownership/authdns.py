"""Sahiplik TXT sorgusu: önbellekli çözücü yerine alan adının kendi (yetkili) DNS sunucularına.

Neden: sistem çözücüsü (sunucu sağlayıcının DNS'i) "kayıt yok" yanıtını SOA'daki negatif TTL kadar
önbellekte tutar (Cloudflare'de 30 dakikaya kadar). Kullanıcı TXT kaydını ekleyip hemen
"Doğrula"ya basarsa, kayıt henüz yayılmamışken alınan "yok" yanıtı önbelleğe girer ve kayıt sonra
yayılsa bile önbellek süresince doğrulama hep başarısız olur (canlı gözlem 2026-12-03).

Akış: alan adının NS kayıtları (sistem çözücüsüyle; değişmez, önbellek sorun değil) → NS
adlarının IP'leri → yalnızca herkese açık IP'lere doğrudan UDP sorgusu (yanıt kesikse TCP). Hiçbir
yetkili sunucu yanıt vermezse sistem çözücüsüne düşülür. Sadece okuma: herkese açık DNS kaydı.
"""

import ipaddress
import random

import dns.asyncquery
import dns.exception
import dns.flags
import dns.message
import dns.rcode
import dns.rdatatype

from launchcheck.deep.external.dns import DnsClient, DnsError, _text

MAX_SERVERS = 4


def _public(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_global
    except ValueError:
        return False


class AuthoritativeDns:
    """`DnsClient`: TXT sorgularını yetkili sunuculara sorar; diğer tipler sistem çözücüsüne."""

    def __init__(self, system: DnsClient, timeout_s: float) -> None:
        self._system = system
        self._timeout_s = timeout_s

    async def query(self, name: str, rdtype: str) -> list[str] | None:
        if rdtype != "TXT":
            return await self._system.query(name, rdtype)
        servers = await self._servers(name)
        for ip in servers:
            try:
                return await self._ask(ip, name, rdtype)
            except (dns.exception.DNSException, OSError, DnsError):
                continue
        return await self._system.query(name, rdtype)

    async def _servers(self, name: str) -> list[str]:
        """`name`'in bağlı olduğu bölgenin yetkili sunucu IP'leri (en yakın NS'i olan üst ad)."""
        labels = name.rstrip(".").split(".")
        for i in range(1, len(labels) - 1):  # _launchcheck.siten.com → siten.com → (com hariç)
            zone = ".".join(labels[i:])
            try:
                hosts = await self._system.query(zone, "NS")
            except DnsError:
                return []
            if hosts:
                return await self._ips(hosts)
        return []

    async def _ips(self, hosts: list[str]) -> list[str]:
        ips: list[str] = []
        for host in random.sample(hosts, len(hosts)):
            try:
                found = await self._system.query(host.rstrip("."), "A") or []
            except DnsError:
                continue
            ips += [ip for ip in found if _public(ip)]
            if len(ips) >= MAX_SERVERS:
                break
        return ips[:MAX_SERVERS]

    async def _ask(self, ip: str, name: str, rdtype: str) -> list[str] | None:
        query = dns.message.make_query(name, rdtype)
        query.flags &= ~dns.flags.RD  # yetkili sunucudan özyineleme istenmez
        response = await dns.asyncquery.udp(query, ip, timeout=self._timeout_s)
        if response.flags & dns.flags.TC:
            response = await dns.asyncquery.tcp(query, ip, timeout=self._timeout_s)
        if not response.flags & dns.flags.AA:
            raise DnsError("not_authoritative")  # yönlendirme ya da yetkisiz yanıt: sonrakine
        rcode = response.rcode()
        if rcode == dns.rcode.NXDOMAIN:
            return None
        if rcode != dns.rcode.NOERROR:
            raise DnsError(dns.rcode.to_text(rcode))
        wanted = dns.rdatatype.from_text(rdtype)
        rrsets = [rrset for rrset in response.answer if rrset.rdtype == wanted]
        return [_text(rd, rdtype) for rrset in rrsets for rd in rrset]
