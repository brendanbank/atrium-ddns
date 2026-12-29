"""Which zone names a tenant may claim.

Claiming a zone is a claim on every name under it, and names are unique
across the installation, so a zone wider than anything one party controls
lets one tenant occupy (and probe for) everybody else's names. This module
refuses the shapes that are never one party's to claim. Whether the zone
overlaps one that another tenant already holds needs the database and is
``router._reject_overlapping_zone``.

**What this does not do is prove control of the zone.** A tenant can still
claim a registrable domain that is not theirs, first come first served.
Nothing is published by that, because publishing takes a credential the
provider accepts, but the name is taken until an administrator removes it.
"""
from __future__ import annotations

import re
from functools import cache

from publicsuffixlist import PublicSuffixList

#: 253 characters is the longest name DNS can carry.
MAX_ZONE = 253

#: Used with ``fullmatch``, and ASCII by construction. Not the wire's
#: ``_LABEL``: that one accepts a trailing newline and non-ASCII digits,
#: which are preserved quirks of a parser and have no place in a zone name.
_ZONE_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


@cache
def _suffixes() -> PublicSuffixList:
    # ICANN's half of the list only. The other half names domains whose
    # owners give out subdomains (``github.io``), and the owner of such a
    # domain is exactly who should be able to claim it here. A top-level
    # domain the list does not know counts as a suffix, so ``internal`` is
    # refused and ``corp.internal`` is not.
    return PublicSuffixList(only_icann=True)


def check_zone_name(name: str) -> None:
    """Raise ``ValueError`` unless ``name`` is a zone one tenant can hold.

    ``name`` is already normalised: lower case, no trailing dot.
    """
    if len(name) > MAX_ZONE or not all(
        _ZONE_LABEL.fullmatch(label) for label in name.split(".")
    ):
        raise ValueError(
            f"{name!r} is not a valid zone name. Labels are 1–63 characters "
            f"of letters, digits and hyphens, and may not start or end with a "
            f"hyphen. Write an internationalised name in its xn-- form."
        )
    if _suffixes().is_public(name):
        raise ValueError(
            f"{name!r} is a public suffix: names under it belong to many "
            f"different owners. Claim the domain you registered under it."
        )


__all__ = ["MAX_ZONE", "check_zone_name"]
