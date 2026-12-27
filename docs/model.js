import {profiles} from "./it.js";
export {profiles};

// Card IDs follow create_deck() in bestia.cards, in increasing strength.
export const suits = ["Coppe", "Denari", "Spade", "Bastoni"];
export const ranks = ["Due", "Quattro", "Cinque", "Sei", "Sette", "Fante", "Cavallo", "Re", "Tre", "Asso"];
export const suit = id => suits[Math.floor(id / 10)];
export const rank = id => ranks[id % 10];
export const name = id => `${rank(id)} di ${suit(id)}`;

function validate(hand, indicator) {
  const cards = [...hand, indicator];
  if (cards.length !== 4 || new Set(cards).size !== 4 ||
      !cards.every(id => Number.isInteger(id) && id >= 0 && id < 40)) {
    throw new RangeError("Invalid physical cards");
  }
}

export function classify(hand, indicator) {
  validate(hand, indicator);
  const trumps = hand.filter(card => suit(card) === suit(indicator));
  const highest = trumps.length ? rank(Math.max(...trumps)).toLowerCase() : "none";
  const outside = value => hand.filter(card =>
    suit(card) !== suit(indicator) && rank(card) === value).length;
  return `t${trumps.length}_high_${highest}_asso${outside("Asso")}_tre${outside("Tre")}`;
}

export function partitionKey({seats, position, profile, mode, prior}) {
  if (![seats, position, prior].every(Number.isInteger) || seats < 5 || seats > 10 ||
      position < 1 || position > seats || prior < 0 || prior >= position ||
      !["A", "B"].includes(mode) || !Object.hasOwn(profiles, profile)) {
    throw new RangeError("Invalid declaration context");
  }
  return [seats, position, profile, mode].join("-");
}

export function exchange(hand, indicator, capacity) {
  validate(hand, indicator);
  if (!Number.isInteger(capacity) || capacity < 0 || capacity > 2) {
    throw new RangeError("Invalid exchange limit");
  }
  const eligible = hand.filter(card =>
    suit(card) !== suit(indicator) && card % 10 < ranks.indexOf("Fante"));
  // Equal ranks break ties by alphabetical Italian suit name.
  return eligible.sort((a, b) => a % 10 - b % 10 || (suit(a) < suit(b) ? -1 : 1))
    .slice(0, capacity);
}

export function options(hand, indicator, context) {
  partitionKey(context);
  if (context.mode !== "B") return null;
  const least = Math.max(0, 39 - 3 * context.seats - 2 * context.prior);
  const choices = {};
  for (let limit = Math.min(least, 2); limit <= 2; limit++) {
    choices[limit] = exchange(hand, indicator, limit);
  }
  return choices;
}

// The observer stays at the bottom. Increasing positions run counterclockwise.
export function positionAt(offset, {seats, position}) {
  return (position - 1 + offset) % seats + 1;
}
