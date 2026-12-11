"""Per-reading-card guard verification before an edition emits its tracks.

A card carries its own integer ``guard`` (the largest corrected absolute
residual the card can guarantee).  A dual-track edition fixes one integer
correction over its proven band.  Before both tracks are emitted the card's
current comparisons may narrow that band (they only ever constrain the same
run and the same published clock pair); the fixed correction must still keep
the worst-case residual inside the card guard over the narrowed band.

Card witnesses are per-card revision state: they never mutate the sealed
run evidence and never transfer to the next card.
"""

from lagfolio.bounds.direct import radius
from lagfolio.editions.policy import usage_for_edition
from lagfolio.rules import Reject


def oriented_pair_witnesses(run, card):
    """Normalize card comparisons on the published pair to primary -> peer."""
    primary, peer = run["primary"], run["peer"]
    oriented = []
    out_of_pair = []
    for witness in card.get("witnesses", []):
        endpoints = {witness["from"], witness["to"]}
        if endpoints != {primary, peer}:
            out_of_pair.append(witness["id"])
            continue
        lo, hi = witness["band"]
        if witness["from"] == primary and witness["to"] == peer:
            oriented_band = [lo, hi]
        else:
            oriented_band = [-hi, -lo]
        oriented.append(
            {
                "id": witness["id"],
                "from": witness["from"],
                "to": witness["to"],
                "band": [lo, hi],
                "oriented_band": oriented_band,
            }
        )
    return oriented, out_of_pair


def evaluate_card(run, edition, card):
    """Return the check evidence, or raise Reject when the card cannot serve.

    The returned mapping is embedded in the immutable slice receipt so the
    guard decision is auditable after the fact.
    """
    usage = usage_for_edition(run, edition)
    if edition.get("mode") != "pair" or edition.get("band") is None:
        # Primary-only editions make no peer calibration promise; they still
        # must match the run (checked by the caller) and the real frame.
        return {
            "check": "single-track",
            "accepted": True,
            "reader": card["reader"],
            "card_revision": card["revision"],
            "card_stamp": card["stamp"],
            "card_guard": card["guard"],
            "witness_ids": [w["id"] for w in card.get("witnesses", [])],
            "usage": usage,
        }

    base_band = list(edition["band"])
    correction = edition["correction"]
    guard = card["guard"]
    witnesses, out_of_pair = oriented_pair_witnesses(run, card)

    lo, hi = base_band
    effective = [lo, hi]
    for witness in witnesses:
        wlo, whi = witness["oriented_band"]
        effective[0] = max(effective[0], wlo)
        effective[1] = min(effective[1], whi)

    if effective[0] > effective[1]:
        detail = {
            "check": "pair-guard",
            "accepted": False,
            "edition": edition["edition"],
            "edition_band": base_band,
            "correction": correction,
            "card_guard": guard,
            "card_revision": card["revision"],
            "witnesses": witnesses,
            "effective_band": effective,
            "conflict": True,
        }
        raise Reject(
            "card-evidence-conflict",
            "The current card's comparison contradicts the edition's proven "
            f"clock difference {base_band} for {edition['edition']}",
            409,
            detail=detail,
        )

    worst = radius(effective, correction)
    result = {
        "check": "pair-guard",
        "accepted": worst <= guard,
        "edition": edition["edition"],
        "edition_band": base_band,
        "correction": correction,
        "card_guard": guard,
        "required_guard": worst,
        "card_revision": card["revision"],
        "card_stamp": card["stamp"],
        "witnesses": witnesses,
        "witness_ids": [w["id"] for w in witnesses],
        "out_of_pair_witnesses": out_of_pair,
        "effective_band": effective,
        "worst_residual": worst,
        "usage": usage,
    }
    if worst > guard:
        raise Reject(
            "reader-guard",
            f"Card {card['reader']} revision {card['revision']} guard {guard} "
            f"cannot support correction {correction} over effective difference "
            f"[{effective[0]}, {effective[1]}]: worst corrected residual {worst}",
            409,
            detail=result,
        )
    return result
