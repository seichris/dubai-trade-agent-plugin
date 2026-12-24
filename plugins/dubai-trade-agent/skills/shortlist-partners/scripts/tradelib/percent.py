"""When a percentage may be calculated: the document has to say what it is a percentage of."""

from __future__ import annotations

import re

from .money import narrow
from .words import ALL_BASE, CIF_BASE, CONDITIONAL, DUTY_BASE, FIXED_BASE, FREIGHT_BASE, GOODS_BASE

BASES = {"freight": (FREIGHT_BASE, "the freight charge"), "fixed": (FIXED_BASE, "the fixed fee"), "goods_value": (GOODS_BASE, "the declared value"),
         "duty": (DUTY_BASE, "the duty"), "all_charges": (ALL_BASE, "all charges")}


def named_bases(text, label=""):
    """The bases a wording names. The fee's own label does not count: 'Duty 5% of declared value'."""
    text = narrow(text)
    found = {name for name, (pattern, _) in BASES.items() if pattern.search(text)}
    if "duty" in found and DUTY_BASE.search(narrow(label)) and len(DUTY_BASE.findall(text)) < 2:
        found.discard("duty")
    if "all_charges" in found and "freight" in found:
        found.discard("freight")  # "total freight" is one base, not two.
    return found


_ONLY_FREIGHT = re.compile(r"(?i)\btotal (?:freight|shipping)\b|总运费")


def freight_total_only(text):
    """True for "total freight" and nothing wider. Whether that contains a fixed fee is then not stated."""
    text = narrow(text)
    return bool(_ONLY_FREIGHT.search(text)) and not ALL_BASE.search(_ONLY_FREIGHT.sub(" ", text)) and not FIXED_BASE.search(text)


def basis_problem(text, basis, label=""):
    """Why this wording does not prove the basis, or None when it does."""
    named = named_bases(text, label)
    if not basis:
        return "The document does not say what the percentage applies to."
    if CIF_BASE.search(narrow(text)):
        return "The percentage applies to the CIF value, which also contains freight and insurance. Ask for the exact base."
    missing = [BASES[b][1] for b in basis if b not in named]
    if missing:
        return "The wording does not say that the percentage applies to %s." % " and ".join(missing)
    extra = [BASES[b][1] for b in sorted(named - set(basis))]
    if extra:
        return "The wording also mentions %s, so the base is not clear." % " and ".join(extra)
    return None


def is_conditional(text):
    return bool(CONDITIONAL.search(narrow(text)))
