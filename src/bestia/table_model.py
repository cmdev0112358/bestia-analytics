"""Experimental, public-information opponent behavior for Bestia V5."""

from bestia.cards import Rank
from bestia.rounds import Declaration, DeclarationView, RedealView

# Probabilities are assumptions, not estimates of real players.
# Columns: any Asso, strong, two low trumps, middle, weak, lone Due, void.
SCENARIOS = {
    "usual": {
        "open": [0.98, 0.96, 0.84, 0.65, 0.22, 0.02, 0.03],
        "crowded": [0.93, 0.90, 0.51, 0.24, 0.05, 0.00, 0.01],
        "redeal": [0.75, 0.60, 0.40, 0.23],
    },
    "high": {
        "open": [0.95, 0.93, 0.66, 0.40, 0.09, 0.01, 0.01],
        "crowded": [0.88, 0.85, 0.33, 0.12, 0.02, 0.00, 0.00],
        "redeal": [0.52, 0.38, 0.24, 0.12],
    },
}


def probability(view: DeclarationView, profile: str) -> float:
    trumps = [c.rank for c in view.hand if c.suit == view.trump_indicator.suit]
    ace = any(c.rank == Rank.ASSO for c in view.hand)
    if profile == "baseline":
        return float(bool(trumps) or ace)
    if Rank.ASSO in trumps or len(trumps) == 3:
        return 1.0
    if ace:
        band = 0
    elif not trumps:
        band = 6
    elif Rank.TRE in trumps or (len(trumps) == 2 and max(trumps) >= Rank.FANTE):
        band = 1
    elif len(trumps) == 2:
        band = 2
    elif trumps[0] >= Rank.FANTE:
        band = 3
    elif trumps[0] == Rank.DUE:
        band = 5
    else:
        band = 4
    prior = sum(r.action is Declaration.PLAY for r in view.prior_declarations)
    return SCENARIOS[profile]["crowded" if prior >= 4 else "open"][band]


def request(view: RedealView, profile: str) -> float:
    if profile == "baseline":
        return 0.5
    count = sum(r.action is Declaration.PLAY for r in view.declarations)
    if not count:
        raise ValueError("No redeal phase without a declarer")
    return SCENARIOS[profile]["redeal"][min(count, 4) - 1]
