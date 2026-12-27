import pytest

from bestia.cards import Card, Rank, Suit
from bestia.rules import legal_cards, winning_card

TRUMP = Suit.DENARI
TRUMP_INDICATOR = Card(Suit.DENARI, Rank.QUATTRO)


def test_highest_card_of_lead_suit_wins():
    trick = [
        Card(Suit.SPADE, Rank.RE),
        Card(Suit.SPADE, Rank.TRE),
        Card(Suit.SPADE, Rank.ASSO),
    ]

    assert winning_card(trick, TRUMP) == trick[2]


def test_trump_beats_lead_suit():
    trick = [
        Card(Suit.SPADE, Rank.ASSO),
        Card(Suit.DENARI, Rank.DUE),
    ]

    assert winning_card(trick, TRUMP) == trick[1]


def test_off_suit_card_cannot_win():
    trick = [
        Card(Suit.SPADE, Rank.DUE),
        Card(Suit.COPPE, Rank.ASSO),
    ]

    assert winning_card(trick, TRUMP) == trick[0]


def test_highest_trump_wins():
    trick = [
        Card(Suit.SPADE, Rank.ASSO),
        Card(Suit.DENARI, Rank.RE),
        Card(Suit.DENARI, Rank.TRE),
    ]

    assert winning_card(trick, TRUMP) == trick[2]


def test_empty_trick_has_no_winner():
    with pytest.raises(ValueError):
        winning_card([], TRUMP)


def test_must_lead_trump_ace():
    hand = [
        Card(Suit.DENARI, Rank.ASSO),
        Card(Suit.SPADE, Rank.ASSO),
        Card(Suit.COPPE, Rank.RE),
    ]

    assert legal_cards(hand, [], TRUMP_INDICATOR, force_top_trump=True) == [hand[0]]


def test_free_lead_without_trump_ace():
    hand = [
        Card(Suit.SPADE, Rank.ASSO),
        Card(Suit.DENARI, Rank.RE),
    ]

    assert legal_cards(hand, [], TRUMP_INDICATOR, force_top_trump=True) == hand


def test_free_lead_when_obligation_is_disabled():
    hand = [
        Card(Suit.DENARI, Rank.ASSO),
        Card(Suit.SPADE, Rank.RE),
    ]

    assert legal_cards(hand, [], TRUMP_INDICATOR, force_top_trump=False) == hand


def test_must_follow_lead_suit():
    hand = [
        Card(Suit.SPADE, Rank.CINQUE),
        Card(Suit.DENARI, Rank.ASSO),
        Card(Suit.COPPE, Rank.RE),
    ]

    trick = [Card(Suit.SPADE, Rank.QUATTRO)]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == [hand[0]]


def test_must_overtake_when_possible():
    hand = [
        Card(Suit.SPADE, Rank.DUE),
        Card(Suit.SPADE, Rank.CINQUE),
        Card(Suit.SPADE, Rank.ASSO),
    ]

    trick = [Card(Suit.SPADE, Rank.QUATTRO)]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == [
        hand[1],
        hand[2],
    ]


def test_must_follow_suit_after_trump():
    hand = [
        Card(Suit.SPADE, Rank.ASSO),
        Card(Suit.DENARI, Rank.ASSO),
    ]

    trick = [
        Card(Suit.SPADE, Rank.RE),
        Card(Suit.DENARI, Rank.DUE),
    ]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == [hand[0]]


def test_must_play_trump_when_void():
    hand = [
        Card(Suit.COPPE, Rank.ASSO),
        Card(Suit.DENARI, Rank.DUE),
    ]

    trick = [Card(Suit.SPADE, Rank.ASSO)]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == [hand[1]]


def test_must_play_trump_even_if_unable_to_win():
    hand = [
        Card(Suit.COPPE, Rank.ASSO),
        Card(Suit.DENARI, Rank.DUE),
    ]

    trick = [
        Card(Suit.SPADE, Rank.RE),
        Card(Suit.DENARI, Rank.ASSO),
    ]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == [hand[1]]


def test_must_overtake_with_trump():
    hand = [
        Card(Suit.DENARI, Rank.DUE),
        Card(Suit.DENARI, Rank.ASSO),
    ]

    trick = [
        Card(Suit.SPADE, Rank.RE),
        Card(Suit.DENARI, Rank.CINQUE),
    ]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == [hand[1]]


def test_any_card_when_void_in_lead_suit_and_trump():
    hand = [
        Card(Suit.COPPE, Rank.ASSO),
        Card(Suit.BASTONI, Rank.RE),
    ]

    trick = [Card(Suit.SPADE, Rank.DUE)]

    assert legal_cards(hand, trick, TRUMP_INDICATOR, force_top_trump=True) == hand


def test_empty_hand_is_invalid():
    with pytest.raises(ValueError):
        legal_cards([], [], TRUMP_INDICATOR, force_top_trump=True)


def test_must_lead_trump_three_when_ace_is_indicator():
    indicator = Card(Suit.DENARI, Rank.ASSO)

    hand = [
        Card(Suit.DENARI, Rank.TRE),
        Card(Suit.SPADE, Rank.ASSO),
        Card(Suit.COPPE, Rank.RE),
    ]

    assert legal_cards(hand, [], indicator, force_top_trump=True) == [hand[0]]


def test_free_lead_when_top_trump_is_not_held():
    indicator = Card(Suit.DENARI, Rank.ASSO)

    hand = [
        Card(Suit.DENARI, Rank.RE),
        Card(Suit.SPADE, Rank.ASSO),
    ]

    assert legal_cards(hand, [], indicator, force_top_trump=True) == hand


def test_free_lead_with_trump_three_when_not_forced():
    indicator = Card(Suit.DENARI, Rank.ASSO)

    hand = [
        Card(Suit.DENARI, Rank.TRE),
        Card(Suit.SPADE, Rank.ASSO),
    ]

    assert legal_cards(hand, [], indicator, force_top_trump=False) == hand
