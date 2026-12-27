from fractions import Fraction

import pytest

from bestia.cards import Card, Rank, Suit
from bestia.rounds import CardPlay, Declaration, DeclarationView, PlayView
from bestia.rules import MODE_A
from bestia.strategies import baseline_card_play, baseline_declaration

INDICATOR = Card(Suit.DENARI, Rank.DUE)


@pytest.mark.parametrize(
    "card,expected",
    [
        (Card(Suit.DENARI, Rank.QUATTRO), Declaration.PLAY),
        (Card(Suit.SPADE, Rank.ASSO), Declaration.PLAY),
        (Card(Suit.SPADE, Rank.TRE), Declaration.PASS),
    ],
)
def test_baseline_declaration(card, expected):
    view = DeclarationView(1, 0, 5, (card,), INDICATOR, Fraction(3, 10), MODE_A, ())
    assert baseline_declaration(view) is expected


def _view(cards, current=()):
    return PlayView(
        1,
        0,
        5,
        cards,
        INDICATOR,
        Fraction(3, 10),
        MODE_A,
        (),
        (1, 2),
        (),
        current,
        cards,
    )


def test_lead_prefers_trump_and_breaks_ties_deterministically():
    trump = Card(Suit.DENARI, Rank.QUATTRO)
    ace = Card(Suit.COPPE, Rank.ASSO)
    other_ace = Card(Suit.SPADE, Rank.ASSO)
    assert baseline_card_play(_view((ace, trump))) == trump
    assert baseline_card_play(_view((ace, other_ace))) == other_ace
    assert baseline_card_play(_view((other_ace, ace))) == other_ace


def test_prefers_weakest_winning_legal_card():
    low = Card(Suit.SPADE, Rank.DUE)
    middle = Card(Suit.SPADE, Rank.RE)
    high = Card(Suit.SPADE, Rank.ASSO)
    current = (CardPlay(2, Card(Suit.SPADE, Rank.FANTE)),)
    assert baseline_card_play(_view((low, middle, high), current)) == middle


def test_uses_weakest_legal_card_when_unable_to_win():
    low = Card(Suit.SPADE, Rank.DUE)
    high = Card(Suit.SPADE, Rank.RE)
    current = (CardPlay(2, Card(Suit.DENARI, Rank.ASSO)),)
    assert baseline_card_play(_view((high, low), current)) == low
