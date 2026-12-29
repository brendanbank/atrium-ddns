"""What a tenant may point an ``nsupdate`` binding at.

The adapter half is the control: it runs before every connection, so it
covers rows that were saved before the API refused anything. The API half
is in ``test_router_tenant.py``.
"""
from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from atrium_ddns.nameserver_policy import (
    NameserverRefused,
    checked_nameserver,
    normalise_networks,
)
from atrium_ddns.providers import STATUS_DNSERR, ProviderAccount, get_provider
from atrium_ddns.providers import nsupdate as nsupdate_mod
from atrium_ddns.worker_jobs import DdnsConfig

INTERNAL = (
    "127.0.0.1",
    "0.0.0.0",
    "10.0.0.5",
    "172.17.0.1",
    "192.168.1.1",
    "100.64.0.1",
    "169.254.169.254",
    "224.0.0.251",
    "255.255.255.255",
    "::",
    "::1",
    "fd00::1",
    "fe80::1",
    "fec0::1",
    "ff02::1",
    # IPv4 inside IPv6, in the spellings a gateway or the kernel unwraps.
    "::ffff:127.0.0.1",
    "::127.0.0.1",
    "64:ff9b::7f00:1",
    "2002:7f00:1::",
)
NOT_ADDRESSES = (
    "https://internal.invalid:8443/dns-query",
    "ns1.example.com",
    "127.1",
    "8.8.8.8:53",
    "",
)


@pytest.mark.parametrize("value", INTERNAL + NOT_ADDRESSES)
def test_refused_by_default(value: str) -> None:
    with pytest.raises(NameserverRefused):
        checked_nameserver(value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("9.9.9.9", "9.9.9.9"),
        (" 9.9.9.9 ", "9.9.9.9"),
        ("2620:FE::FE", "2620:fe::fe"),
        ("::ffff:9.9.9.9", "9.9.9.9"),
    ],
)
def test_public_addresses_pass_and_come_back_canonical(
    value: str, expected: str
) -> None:
    assert checked_nameserver(value) == expected


def test_an_allowed_network_opens_itself_and_nothing_else() -> None:
    allowed = ("10.20.0.53/32", "fd00:20::/64")
    assert checked_nameserver("10.20.0.53", allowed) == "10.20.0.53"
    assert checked_nameserver("::ffff:10.20.0.53", allowed) == "10.20.0.53"
    assert checked_nameserver("fd00:20::53", allowed) == "fd00:20::53"
    for value in ("10.20.0.54", "fd00:21::53", "127.0.0.1"):
        with pytest.raises(NameserverRefused):
            checked_nameserver(value, allowed)


def test_networks_are_canonical_and_host_bits_are_refused() -> None:
    assert normalise_networks([" 10.0.0.5 ", "10.0.0.5/32", "", "10.0.0.0/8"]) == [
        "10.0.0.5/32",
        "10.0.0.0/8",
    ]
    assert DdnsConfig().nsupdate_allowed_networks == []
    for bad in ("10.0.0.5/8", "ns1.example.com"):
        with pytest.raises(ValidationError):
            DdnsConfig(nsupdate_allowed_networks=[bad])


@pytest.mark.parametrize("operation", ["create", "delete"])
@pytest.mark.parametrize("where", ["config", "credentials"])
@pytest.mark.parametrize("address", ["127.0.0.1", "https://internal.invalid/x"])
def test_the_adapter_answers_dnserr_and_contacts_nothing(
    monkeypatch: pytest.MonkeyPatch, operation: str, where: str, address: str
) -> None:
    """A stored row the API never saw. No query, no update, no exception."""
    contacted: list[Any] = []

    def _contact(*args: Any, **kwargs: Any) -> Any:
        contacted.append(args)
        raise AssertionError("the adapter went to the network")

    monkeypatch.setattr(nsupdate_mod.dns.query, "tcp", _contact)
    monkeypatch.setattr(
        nsupdate_mod.NsUpdateProvider, "check_hostnameon_server", _contact
    )
    settings = {"nsupdate_key": "k", "nsupdate_algo": "hmac-sha256."}
    parts: dict[str, dict[str, str]] = {
        "config": dict(settings),
        "credentials": {"nsupdate_secret": "c2VjcmV0"},
    }
    parts[where]["nsupdate_nameserver"] = address
    provider = get_provider(
        ProviderAccount(service="nsupdate", domains=("example.com",), **parts)
    )
    assert provider is not None and provider.has_credentials()
    zones = {"example.com": ["a.example.com", "b.example.com"]}
    result = (
        provider.createrecords("203.0.113.10", zones)
        if operation == "create"
        else provider.deleterecords(zones)
    )
    assert result == {"a.example.com": STATUS_DNSERR, "b.example.com": STATUS_DNSERR}
    assert contacted == []
