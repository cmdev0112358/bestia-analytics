import pytest

from bestia.cards import Card, Rank, Suit, create_deck


def test_deck_has_40_cards():
    deck = create_deck()

    assert len(deck) == 40


def test_deck_has_unique_cards():
    deck = create_deck()

    assert len(set(deck)) == 40


@pytest.mark.parametrize("suit", list(Suit))
def test_deck_has_10_cards_per_suit(suit):
    deck = create_deck()

    assert sum(card.suit == suit for card in deck) == 10


def test_deck_contains_every_card():
    expected = {Card(suit=suit, rank=rank) for suit in Suit for rank in Rank}

    assert set(create_deck()) == expected


def test_rank_order():
    assert (
        Rank.ASSO
        > Rank.TRE
        > Rank.RE
        > Rank.CAVALLO
        > Rank.FANTE
        > Rank.SETTE
        > Rank.SEI
        > Rank.CINQUE
        > Rank.QUATTRO
        > Rank.DUE
    )
