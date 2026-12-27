import {rank, suit} from "./model.js";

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

function pip(symbol, x, y, height, angle = 0) {
  return `<use href="#${symbol}" transform="translate(${x} ${y}) rotate(${angle}) scale(${height / 48}) translate(-20 -24)"/>`;
}

export function suitIcon(symbol) {
  const size = symbol === "Spade" ? 51 : 38;
  return `<svg aria-hidden="true" viewBox="0 0 48 52">${pip(symbol, 24, 26, size)}</svg>`;
}

function court(value, symbol) {
  const king = value === "Re", rider = value === "Cavallo";
  const coat = king ? "#da2318" : "#097ab2";
  const hat = king
    ? '<path fill="#ffd400" d="M33 32L29 14L39 22L45 9L52 22L61 14L57 32Z"/><path d="M33 28H57"/><circle cx="45" cy="24" r="2" fill="#da2318"/>'
    : '<path fill="#e42c12" d="M31 33Q27 22 44 21Q58 21 61 33Z"/><path fill="#13924f" d="M39 22Q27 19 29 10Q40 10 39 22Z"/>';
  const horse = `
    <path fill="#d58a48" d="M20 91L14 119L9 128H18L28 108L35 95L59 96L69 113L64 129H73L80 108L73 88L64 80L40 81Q23 77 20 91Z"/>
    <path fill="#a24d1f" d="M22 85Q5 81 6 115L12 103Q13 115 24 96"/>
    <path fill="#f4d395" d="M53 88Q66 76 63 58L70 48L78 53L85 49L84 61L94 78L88 85L77 76Q79 110 57 100Z"/>
    <path fill="#502811" d="M69 51Q54 51 54 81L64 73Z"/>
    <path fill="none" d="M77 62L86 75L92 72M84 75Q69 87 49 67"/>
    <circle cx="80" cy="64" r="2"/><path d="M85 76L92 72M76 78L68 83" stroke-width="2.5" stroke="#951f12"/>
    <path fill="#dc2815" d="M29 81L33 103L54 102L61 80Z"/>
    <path fill="#183c60" d="M37 78L54 83L46 109H60L57 104L64 81L48 74Z"/>`;
  return `<g ${ink} transform="translate(0 11)">
    <path fill="#194266" d="M33 87L31 119L22 127H41L47 91L52 125H72L63 119L60 87Z" ${rider ? 'display="none"' : ""}/>
    <path fill="${coat}" d="M35 50Q17 51 15 79L24 87L32 65L21 104L68 104L57 67L71 79L75 67L56 51Z"/>
    <path fill="#ffcf06" d="M36 50L46 62L54 49L49 72L59 72L61 77H29L31 72H43Z"/>
    <path fill="#ffe0a6" d="M34 30Q30 49 45 53Q59 50 56 41L60 39L55 29Z"/>
    <path fill="#5b321e" d="M36 29Q26 32 32 49L40 46L40 34H50L55 30Z"/>
    <circle cx="50" cy="37" r="1.1"/>${hat}
    ${king ? '<path fill="#eee2cf" d="M40 41Q50 46 57 43Q57 54 46 57Z"/>' : ""}
    ${rider ? horse : '<path fill="#ffcb05" d="M22 98H66L68 105H20Z"/>'}
    <path fill="#ffd898" d="M66 70Q63 59 73 60L77 68L72 75Z"/>
    ${pip(symbol, 79, rider ? 26 : 39, symbol === "Spade" ? (rider ? 53 : 70) : 39, 10)}
    </g>`;
}

const indices = {Asso: "A", Due: "2", Tre: "3", Quattro: "4", Cinque: "5", Sei: "6",
  Sette: "7", Fante: "F", Cavallo: "C", Re: "R"};

function pips(symbol, count) {
  const long = ["Spade", "Bastoni"].includes(symbol);
  if (count === 1) return pip(symbol, 50, 80, long ? 108 : 87);
  if (count === 2 && symbol === "Bastoni") {
    return pip(symbol, 27, 82, 75) + pip(symbol, 73, 82, 75);
  }
  if (count === 3 && symbol === "Bastoni") {
    return [19, 50, 81].map(x => pip(symbol, x, 82, 50)).join("");
  }
  if (count === 2) return long
    ? pip(symbol, 33, 82, 100) + pip(symbol, 67, 82, 100)
    : pip(symbol, 50, 48, 52) + pip(symbol, 50, 100, 52);
  if (count === 3 && long) return [26, 50, 74].map(x => pip(symbol, x, 83, 83)).join("");
  if (count === 3) return pip(symbol, 50, 55, 38) + pip(symbol, 26, 105, 38) + pip(symbol, 74, 105, 38);
  if (long) {
    const top = Math.ceil(count / 2);
    return Array.from({length: count}, (_, i) => {
      const first = i < top;
      const x = (first ? i + .5 : i - top + .5) * 90 / (first ? top : count - top) + 5;
      const height = symbol === "Bastoni" && count === 7 ? 37 : 48;
      return pip(symbol, x, first ? 51 : 108, height, first ? 180 : 0);
    }).join("");
  }
  const rows = count < 6 ? 2 : 3;
  const pair = Array.from({length: rows}, (_, i) =>
    [22, 78].map(x => pip(symbol, x, 44 + i * 75 / (rows - 1), 35)).join("")).join("");
  return pair + (count % 2 ? pip(symbol, 50, 81, 26) : "");
}

export function face(id) {
  const value = rank(id), symbol = suit(id), index = indices[value];
  const art = ["F", "C", "R"].includes(index) ? court(value, symbol) : pips(symbol, Number(index) || 1);
  return `<svg viewBox="0 0 100 155" aria-hidden="true">
    <text x="8" y="25" fill="#080808" font-family="Arial,sans-serif" font-weight="700" font-size="25">${index}</text>
    ${art}</svg>`;
}
