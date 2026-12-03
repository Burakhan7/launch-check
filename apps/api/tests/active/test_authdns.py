"""Sahiplik TXT'si yetkili sunuculara sorulur; sistem çözücüsünün negatif önbelleği kilitlemez."""

import dns.flags
import dns.message
import dns.rcode
import dns.rrset
import pytest

from launchcheck.active.ownership import authdns
from launchcheck.active.ownership.authdns import AuthoritativeDns
from launchcheck.deep.external.dns import DnsError

NAME = "_launchcheck.siten.com"


class FakeSystem:
    """Önbellekli çözücü: TXT için hep 'yok' der (negatif önbellek), NS/A gerçek gibi."""

    def __init__(self, ns: dict[str, list[str]] | None = None) -> None:
        self.ns = ns if ns is not None else {"siten.com": ["ns1.cf.com", "ns2.cf.com"]}
        self.a = {
            "ns1.cf.com": ["173.245.58.1"],
            "ns2.cf.com": ["172.64.33.2"],
            "ns-lan": ["10.0.0.5"],
        }
        self.txt_calls = 0

    async def query(self, name: str, rdtype: str) -> list[str] | None:
        if rdtype == "TXT":
            self.txt_calls += 1
            return None
        if rdtype == "NS":
            return self.ns.get(name, [])
        if rdtype == "A":
            return self.a.get(name, [])
        return []


def _response(
    query: dns.message.Message, txt: list[str] | None, aa: bool = True
) -> dns.message.Message:
    resp = dns.message.make_response(query)
    if aa:
        resp.flags |= dns.flags.AA
    if txt is None:
        resp.set_rcode(dns.rcode.NXDOMAIN)
    elif txt:
        resp.answer.append(
            dns.rrset.from_text(NAME + ".", 300, "IN", "TXT", *[f'"{v}"' for v in txt])
        )
    return resp


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> dict:
    state: dict = {"ips": [], "answer": {}}

    async def udp(query, ip, timeout):  # noqa: ASYNC109 (dnspython imzası)
        state["ips"].append(ip)
        assert not query.flags & dns.flags.RD
        result = state["answer"].get(ip, ["launchcheck-verify=abc"])
        if isinstance(result, Exception):
            raise result
        if result == "not_aa":
            return _response(query, [], aa=False)
        return _response(query, result)

    monkeypatch.setattr(authdns.dns.asyncquery, "udp", udp)
    return state


async def test_finds_txt_even_when_system_resolver_says_none(asked: dict) -> None:
    system = FakeSystem()
    client = AuthoritativeDns(system, 1.0)
    assert await client.query(NAME, "TXT") == ["launchcheck-verify=abc"]
    assert system.txt_calls == 0
    assert asked["ips"][0] in {"173.245.58.1", "172.64.33.2"}


async def test_nxdomain_from_authoritative_is_none(asked: dict) -> None:
    asked["answer"] = {"173.245.58.1": None, "172.64.33.2": None}
    assert await AuthoritativeDns(FakeSystem(), 1.0).query(NAME, "TXT") is None


async def test_first_server_timeout_tries_next(asked: dict) -> None:
    import dns.exception

    system = FakeSystem({"siten.com": ["ns1.cf.com"]})
    system.a["ns1.cf.com"] = ["173.245.58.1", "173.245.58.9"]
    asked["answer"] = {"173.245.58.1": dns.exception.Timeout()}
    asked["answer"]["173.245.58.9"] = ["launchcheck-verify=x"]
    assert await AuthoritativeDns(system, 1.0).query(NAME, "TXT") == ["launchcheck-verify=x"]
    assert asked["ips"] == ["173.245.58.1", "173.245.58.9"]


async def test_non_authoritative_answer_is_not_trusted(asked: dict) -> None:
    asked["answer"] = {"173.245.58.1": "not_aa", "172.64.33.2": "not_aa"}
    system = FakeSystem()
    assert await AuthoritativeDns(system, 1.0).query(NAME, "TXT") is None  # sistem çözücüsüne düştü
    assert system.txt_calls == 1


async def test_private_ns_ips_never_queried(asked: dict) -> None:
    system = FakeSystem({"siten.com": ["ns-lan"]})
    assert await AuthoritativeDns(system, 1.0).query(NAME, "TXT") is None
    assert asked["ips"] == []
    assert system.txt_calls == 1


async def test_ns_walks_up_to_parent_zone(asked: dict) -> None:
    system = FakeSystem({"siten.co.uk": ["ns1.cf.com"]})
    client = AuthoritativeDns(system, 1.0)
    assert await client.query("_launchcheck.siten.co.uk", "TXT") == ["launchcheck-verify=abc"]


async def test_ns_lookup_error_falls_back_to_system(asked: dict) -> None:
    class Broken(FakeSystem):
        async def query(self, name: str, rdtype: str) -> list[str] | None:
            if rdtype == "NS":
                raise DnsError("Timeout")
            return await super().query(name, rdtype)

    system = Broken()
    assert await AuthoritativeDns(system, 1.0).query(NAME, "TXT") is None
    assert asked["ips"] == []


async def test_other_types_use_system_resolver(asked: dict) -> None:
    assert await AuthoritativeDns(FakeSystem(), 1.0).query("ns1.cf.com", "A") == ["173.245.58.1"]
    assert asked["ips"] == []
