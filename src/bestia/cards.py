from dataclasses import dataclass
from enum import Enum, IntEnum


class Suit(Enum):
    """The four suits of the Italian deck."""

    COPPE = "coppe"
    DENARI = "denari"
    SPADE = "spade"
    BASTONI = "bastoni"


class Rank(IntEnum):
    """Card ranks ordered by their strength in Bestia."""

    DUE = 1
    QUATTRO = 2
    CINQUE = 3
    SEI = 4
    SETTE = 5
    FANTE = 6
    CAVALLO = 7
    RE = 8
    TRE = 9
    ASSO = 10


@dataclass(frozen=True, slots=True)
class Card:
    """An immutable Italian playing card."""

    suit: Suit
    rank: Rank


def create_deck() -> list[Card]:
    """Create a complete Italian deck of 40 unique cards."""

    return [Card(suit=suit, rank=rank) for suit in Suit for rank in Rank]
