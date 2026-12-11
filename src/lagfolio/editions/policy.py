"""Program-selected publication strategy when no explicit mode is given.

``pair`` publishes the primary and peer tracks from the overlap watermark and
carries one fixed integer correction that keeps *every* difference in the
proven band inside the run budget.  ``local`` publishes only the primary
track from the window start and makes no peer calibration promise.
"""

from lagfolio.bounds.direct import choose_correction, usable_corrections


def strategy_for_report(report, budget):
    """Return a compliant strategy decision for a sealed bounds report."""
    state = report.get("state")
    band = report.get("band")

    if state == "incompatible":
        return {
            "mode": None,
            "eligible": False,
            "reason": "conflicting-evidence",
            "correction": None,
            "corrections": None,
            "preserves": [],
            "waives": ["No common clock assignment exists; no evidence edition may be signed"],
        }

    if state == "bounded" and band is not None:
        corrections = usable_corrections(band, budget)
        if corrections is not None:
            correction = choose_correction(band, budget)
            return {
                "mode": "pair",
                "eligible": True,
                "reason": "pair-band-fits-budget",
                "band": band,
                "budget": budget,
                "correction": correction,
                "corrections": corrections,
                "preserves": [
                    "A/B dual tracks from the overlap watermark",
                    f"Fixed integer correction {correction} aligns the B scale for every proven difference",
                ],
                "waives": [
                    "Ticks before the overlap watermark carry no B trace and cannot be delivered by this edition",
                ],
            }
        return {
            "mode": "local",
            "eligible": True,
            "reason": "pair-band-exceeds-budget",
            "band": band,
            "budget": budget,
            "correction": None,
            "corrections": None,
            "preserves": [
                "Primary A track from the window start",
                "Every stored primary frame remains deliverable",
            ],
            "waives": [
                "The proven A/B band cannot be covered by one fixed correction inside the budget",
                "No B time-calibration commitment; the edition cannot serve A/B pair comparison",
            ],
        }

    return {
        "mode": "local",
        "eligible": True,
        "reason": "peer-not-linked",
        "band": None,
        "budget": budget,
        "correction": None,
        "corrections": None,
        "preserves": [
            "Primary A track from the window start",
            "Every stored primary frame remains deliverable",
        ],
        "waives": [
            "No two-sided A/B difference is supported by the sealed observations",
            "No B time-calibration commitment; the edition cannot serve A/B pair comparison",
        ],
    }


def usage_for_edition(run, edition):
    """Human-readable preserved/waived uses for a stored immutable edition."""
    mode = edition["mode"]
    floor = edition["floor"]
    start, end = run["window"]
    primary, peer = run["primary"], run["peer"]
    if mode == "pair":
        leading = [tick for tick in range(start, floor) if True]
        return {
            "mode": mode,
            "preserves": [
                f"Emits both published tracks {primary} and {peer} for ticks >= {floor}",
                f"Aligns the {peer} scale with the fixed correction {edition['correction']}",
            ],
            "waives": [
                f"Leading segment ticks {leading} has no {peer} trace in this edition"
                if leading
                else f"No leading segment inside window [{start},{end}]; pair coverage starts at {floor}",
            ],
        }
    return {
        "mode": mode,
        "preserves": [
            f"Emits the primary track {primary} from window start tick {start}",
            "Matches the registered run and the actual stored primary frame",
        ],
        "waives": [
                f"No {peer} correction or dual-track commitment; this edition cannot be used for A/B pair comparison"
        ],
    }
