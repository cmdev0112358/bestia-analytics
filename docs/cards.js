import {name, rank, suit} from "./model.js";

// Shared pen drawings, in a 40 by 48 unit box.
const drawings = {
  Denari: `
    <circle cx="20" cy="24" r="19" fill="#ffcf00"/>
    <circle cx="20" cy="24" r="16.5" fill="#ffeb33" stroke-width=".8"/>
    ${Array.from({length: 8}, (_, i) => `<path transform="rotate(${i * 45} 20 24)"
      d="M20 24Q13 17 20 10Q27 17 20 24Z" fill="#ffc400" stroke-width=".9"/>`).join("")}
    <circle cx="20" cy="24" r="4.3" fill="#ffd000"/>`,
  Coppe: `
    <path d="M17 29H23Q22 39 30 40L32 44H8L10 40Q18 39 17 29Z" fill="#e72712"/>
    <path d="M10 40H30M15 35H25"/>
    <path d="M1 7Q2 26 17 28L15 31H25L23 28Q38 26 39 7Z" fill="#ffd500"/>
    <path d="M3 14Q20 21 37 14M8 16Q10 25 18 27Q12 17 20 17Q28 17 22 27Q30 25 32 16"
      fill="#ffab00" stroke-width="1"/>
    <ellipse cx="20" cy="7" rx="19" ry="5" fill="#ffe200"/>`,
  Spade: `
    <path d="M18 33V5L20 1L22 5V33Z" fill="#00a5df" stroke-width=".8"/>
    <path d="M20 4V34" stroke="#085580" stroke-width=".5"/>
    <path d="M18.5 34Q17.5 39 19 44H21Q22.5 39 21.5 34Z" fill="#dc1d0d" stroke-width=".8"/>
    <path fill="#ffd000" stroke-width=".8" d="M18 33Q20 31 22 33Q26 32 25 35L22 35Q20 37 18 35L15 35Q14 32 18 33Z"/>
    <circle cx="20" cy="45" r="1.7" fill="#ff9810" stroke-width=".8"/>`,
  Bastoni: `
    <path d="M18 45L15 24L13 22L14 19L12 8L15 3L22 2L26 5L25 13L28 16L24 19L22 45Z" fill="#bd571f"/>
    <path d="M16 7L20 37L22 6M16 23L24 20M17 33L23 30" fill="none" stroke="#672712"/>
    <path d="M14 11Q3 10 5 4Q13 3 14 11M24 24Q27 16 34 19Q32 26 24 24" fill="#269049"/>
    <path d="M17 44H23V47H17Z" fill="#ffce0a"/>`,
};
const ink = 'stroke="#17130e" stroke-width="1.35" stroke-linejoin="round" stroke-linecap="round"';

export function symbols() {
  return `<svg width="0" height="0" aria-hidden="true" style="position:absolute"><defs>
    ${Object.entries(drawings).map(([id, drawing]) =>
      `<g ${ink} id="${id}">${drawing}</g>`).join("")}
    </defs></svg>`;
}

export function suitIcon(symbol) {
  const size = symbol === "Spade" ? 51 : 38;
  return `<svg aria-hidden="true" viewBox="0 0 48 52">
    <use href="#${symbol}" transform="translate(24 26) scale(${size / 48}) translate(-20 -24)"/>
  </svg>`;
}

// The scan follows printed values. Model IDs follow Bestia strength.
const columns = {
  Asso: "01", Due: "02", Tre: "03", Quattro: "04", Cinque: "05",
  Sei: "06", Sette: "07", Fante: "08", Cavallo: "09", Re: "10",
};

export function face(id) {
  const file = `${suit(id).toLowerCase()}-${columns[rank(id)]}.png`;
  return `<img src="./assets/cards/${file}" alt="${name(id)}" width="320" height="588" draggable="false">`;
}
