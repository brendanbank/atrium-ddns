"""Which addresses a tenant may point this service at.

An ``nsupdate`` binding names the server that accepts the update, and an
ordinary tenant writes that binding. Without a check, the setting is a way
to make this service open connections inside its own network: loopback, the
Docker network the database is on, a cloud metadata address. dnspython
widens it further by reading any ``https://…`` string as a DNS-over-HTTPS
server, which turns the setting into an HTTP POST to a chosen host, port
and path.

So a nameserver is an IP address, and a public one. A nameserver on a
private network is a legitimate thing to have (a hidden primary usually
is one), but whether this installation should reach it is the operator's
decision and not the tenant's: ``DdnsConfig.nsupdate_allowed_networks``
lists the networks that are allowed on top of public addresses.

Checked twice. ``router.py`` refuses the value when it is saved, which is
where a person can act on it. ``providers/nsupdate.py`` checks again before
it connects, and that check is the control: rows older than this module
never passed the first one, and the setting can be read from the credential
blob as well as from ``config``.
"""
from __future__ import annotations

import ipaddress
from typing import Iterable

MAX_ALLOWED_NETWORKS = 64


class NameserverRefused(ValueError):
    """The address is not one a tenant may use. The text says why."""


def normalise_networks(values: Iterable[str]) -> list[str]:
    """Canonical CIDRs, in the order given, without duplicates.

    A bare address is a network of one. Host bits are refused rather than
    masked off: ``10.0.0.5/8`` is either a typo for ``/32`` or for
    ``10.0.0.0/8``, and those differ by sixteen million addresses.
    """
    out: list[str] = []
    for raw in values:
        text = str(raw).strip()
        if not text:
            continue
        try:
            network = str(ipaddress.ip_network(text))
        except ValueError as exc:
            raise ValueError(
                f"{text!r} is not a network. Give an address or a CIDR, "
                f"without host bits set ({exc})."
            ) from None
        if network not in out:
            out.append(network)
    return out


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # ``is_global`` alone is not enough. It is true for multicast, for the
    # deprecated site-local range, and for the ``::/8`` block that carries
    # IPv4 addresses inside IPv6 ones (``64:ff9b::/96`` through a NAT64
    # gateway reaches the IPv4 address in its last 32 bits).
    # ``is_reserved`` covers that block.
    return (
        address.is_global
        and not address.is_multicast
        and not address.is_reserved
        and not getattr(address, "is_site_local", False)
    )


def checked_nameserver(value: object, allowed_networks: Iterable[str] = ()) -> str:
    """The canonical address to connect to, or :class:`NameserverRefused`.

    Callers connect to the *returned* string, so what was checked and what
    is used cannot be two spellings of different addresses.
    """
    text = str(value).strip()
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        raise NameserverRefused(
            "the nameserver must be an IP address, not a name or a URL"
        ) from None
    if getattr(address, "scope_id", None):
        raise NameserverRefused("the nameserver address may not carry a scope id")
    # ``::ffff:127.0.0.1`` connects to 127.0.0.1. Judge that address.
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped

    if _is_public(address):
        return str(address)
    for network in allowed_networks:
        if address in ipaddress.ip_network(network):
            return str(address)
    raise NameserverRefused(
        f"{address} is not a public address. An administrator can allow a "
        f"private network under DDNS settings, Resolvers "
        f"(nsupdate_allowed_networks)"
    )


__all__ = [
    "MAX_ALLOWED_NETWORKS",
    "NameserverRefused",
    "checked_nameserver",
    "normalise_networks",
]
