import {name, suit} from "./model.js";
import {
  fixed, grades, interval, messages as text, number, payoff, percent, plans, signed, source, statuses,
} from "./it.js";

const supported = grade => ["HIGH CONFIDENCE", "MODERATE CONFIDENCE"].includes(grade);
const noChange = row => row.h3_discards && Object.keys(row.h3_discards).length > 0 &&
  Object.values(row.h3_discards).every(cards => !cards.length);

// The audit grades the frozen plan against opposite-side rivals separately.
// Opposed concerns the whole plan. With supported entry it can concern a same-side rival.
export function present(row) {
  const {validation_n: n, entry_level: grade, entry, action, mode} = row;
  const aggregate = row.prior === "all";
  if (n === 0) return {title: aggregate ? text.all : text.missing, note: aggregate ? text.missing : ""};
  if (!row.metrics) throw new Error("Missing validation sample");
  if (row.sparse || n < 100 || grade === "INSUFFICIENT INFORMATION") {
    return {title: aggregate ? text.all : text.insufficient, note: text.count(n), insufficient: true};
  }
  if (aggregate) return {title: text.all, note: text.unfiltered, compare: true};
  if (!supported(grade)) {
    const note = row.opposed ? text.opposed : grade === "LOW CONFIDENCE" ? text.low : text.inconclusive;
    return {title: text.uncertain, note};
  }

  const precise = supported(row.level) && !row.opposed;
  if (entry === "pass") {
    const note = !precise ? text.redeal : {few: text.few, redeal: text.always, fold: ""}[action];
    return {title: text.pass, style: "pass", note, estimate: "keep", hypothetical: true};
  }
  const decision = {title: text.enter, style: "enter"};
  if (mode === "A") return {...decision, estimate: "keep"};
  if (noChange(row)) return {...decision, note: text.keep, estimate: "keep", neutral: !precise};
  if (!precise) return {...decision, note: text.exchange, compare: true};
  if (action === "keep") return {...decision, note: text.keep, estimate: "keep"};
  if (action !== "H3" || !row.h3_discards) return decision;
  const choices = Object.values(row.h3_discards);
  if (!choices.length) return decision;
  const common = choices[0].filter(card => choices.every(cards => cards.includes(card)));
  const conditional = choices.some(cards => cards.length !== common.length);
  return {...decision, estimate: "H3", discards: common, conditional,
    note: conditional ? text.conditional : text.change(common.map(name))};
}

function capacityTable(choices) {
  const rows = Object.entries(choices).map(([limit, cards]) =>
    `<tr><th scope="row">${text.capacity[limit]}</th><td>${cards.map(name).join(" e ") || text.none}</td></tr>`);
  return `<table class="capacity"><thead><tr><th scope="col">${text.available}</th>
    <th scope="col">${text.discards}</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

function actionTable(row, title, fields, keys = row.mode === "A" ? ["keep"] : ["keep", "H3"]) {
  const heads = keys.map(key => {
    const label = key === "H3" && noChange(row) ? text.h3Name : plans[key];
    return `<th scope="col">${label}</th>`;
  }).join("");
  const lines = fields.map(([label, field, format = percent]) => {
    const values = keys.map(key => `<td>${format(row.metrics.actions[key]?.[field])}</td>`);
    return `<tr><th scope="row">${label}</th>${values.join("")}</tr>`;
  });
  return `<table><thead><tr><th scope="col">${title}</th>${heads}</tr></thead><tbody>${lines.join("")}</tbody></table>`;
}

const estimates = [
  [text.expected, "ev", payoff], [text.risk, "risk"],
];

export function summary(row, view) {
  if (view.compare) return actionTable(row, text.similar, estimates);
  if (!view.estimate) return "";
  if (view.neutral) return actionTable(row, text.similar, estimates, ["keep"]);
  const action = row.metrics.actions[view.estimate];
  const table = view.conditional ? capacityTable(row.h3_discards) : "";
  if (!Number.isFinite(action?.ev) || !Number.isFinite(action.risk)) return table;
  const {ev, risk} = action;
  const alternative = view.estimate === "H3" ? "keep" : "H3";
  const other = row.metrics.actions[alternative];
  const comparison = row.mode === "B" && !view.hypothetical && !noChange(row) &&
    Number.isFinite(other?.ev) && Number.isFinite(other.risk)
    ? `<div class="measure alternative"><b>${plans[alternative]}</b>
        <span>${payoff(other.ev)} ${text.pot}</span><span>${text.shortRisk} ${percent(other.risk)}</span></div>` : "";
  const label = view.hypothetical ? text.hypothetical : plans[view.estimate];
  const reference = view.hypothetical && (row.action !== "fold" || !supported(row.level) || row.opposed)
    ? `<p class="reference">${text.baseline}</p>` : "";
  // One pot spans half the track. The marker has width even for a true zero.
  const end = 50 + 50 * ev;
  return table + `<div class="estimate">
    <div class="measure"><strong>${label}</strong><span>${text.similar}</span></div>
    <div class="measure"><span>${text.returns}</span><strong>${payoff(ev)} ${text.pot}</strong></div>
    <div class="scale ${ev < 0 ? "negative" : ""}" role="img" aria-label="${text.scale(label, ev)}"
      style="--end:${end}%;--start:${Math.min(50, end)}%;--length:${Math.abs(50 * ev)}%">
      <div class="track"></div><div class="ticks"><span>−100%</span><span>0</span><span>+100%</span></div>
    </div>
    <div class="measure"><span>${text.risk}</span><strong>${percent(risk)}</strong></div>
    ${comparison}${reference}</div>`;
}

const definitions = items => "<dl>" + items.map(([term, value]) =>
  `<dt>${term}</dt><dd>${value}</dd>`).join("") + "</dl>";
const section = (title, body) => `<details><summary>${title}</summary>${body}</details>`;
const note = message => message ? `<p class="warning">${message}</p>` : "";
const planName = key => key === "H3" ? text.h3Name : key === "keep" ? text.keepName : plans[key];

function evidence(row) {
  const selection = [
    [text.selected, planName(row.action)],
    [text.planSource, source(row.recommendation_source)],
    ...(row.policy_train_n == null ? [[text.training, number(row.train_n)]] : [
      [text.policyTraining, number(row.policy_train_n)],
      [text.newTraining, number(row.train_n)],
    ]),
    [text.entryGrade, grades[row.entry_level]],
    [text.planGrade, grades[row.level]],
  ];
  if (row.entry === "pass" && row.mode === "B" && row.metrics && !row.sparse) {
    selection.push([text.ifEntering, planName(row.declare_plan)]);
  }
  const later = row.metrics && !row.sparse && ["few", "redeal"].includes(row.action);
  if (later) {
    const policy = row.metrics.actions[row.action];
    selection.push([text.passReturn, payoff(policy?.ev)], [text.passRisk, percent(policy?.risk)]);
  }
  const coverage = [
    [text.history, row.prior === "all" ? text.all : text.prior(row.prior)],
    [text.metricSource, row.metrics ? source(row.metrics_source) : text.missing],
    [text.sample, number(row.validation_n)],
  ];
  if (row.metrics) coverage.push([text.draws, number(row.metrics.draws)]);
  const review = [
    [text.review, statuses[row.status]],
    [text.initial, planName(row.original_action)],
    [text.initialEntry, grades[row.original_entry_level]],
    [text.initialGrade, grades[row.original_level]],
    [text.initialTraining, number(row.original_train_n)],
    [text.initialSample, number(row.original_validation_n)],
  ];
  if (row.original_equivalent) review.push([text.equivalent,
    row.original_equivalent.split("|").map(planName).join(", ")]);
  if (row.metrics && row.original_regret_lower != null) review.push(
    [text.regret, payoff(row.original_regret_lower)]);
  if (row.proposal) review.push(
    [text.proposal, planName(row.proposal)],
    [text.freshTraining, number(row.fresh_train_n)],
    [text.freshSample, number(row.fresh_validation_n)],
  );
  if (row.fresh_validation_n && row.paired_gain != null &&
      !(row.metrics_source === "refinement_02" && row.status === "agreement")) review.push(
    [text.gain, payoff(row.paired_gain)],
    [text.gainError, percent(row.paired_gain_se)],
    [text.gainInterval, interval(row.gain_lower, row.gain_upper, payoff)],
  );
  return section(text.model, definitions(selection) +
    (later ? `<p>${text.later}</p>` : "") +
    note(row.training_fallback && text.fallback) + note(row.opposed && text.opposed) +
    note(row.needs_review && text.flag) +
    `<p>${text.confidence}</p>`) +
    section(text.validation, definitions(coverage) +
      note(row.metrics_fallback && text.original)) +
    section(text.refinement, definitions(review));
}

function describeClass(row, cards) {
  const [, count, highest, aces, threes] = row.hand.match(/^t(\d)_high_(\w+)_asso(\d)_tre(\d)$/);
  const top = highest === "none" ? "" : text.highest(highest[0].toUpperCase() + highest.slice(1));
  return section(text.features,
    `<p>${text.hand(suit(cards[3]), count, top, aces, threes)}</p><p>${text.population(number(row.population))}</p>`);
}

function contrast(row, view) {
  const delta = row.metrics.exchange;
  if (!delta || row.mode !== "B") return "";
  const bounds = interval(delta.risk_lower_pp, delta.risk_upper_pp, signed);
  const includesZero = Number.isFinite(delta.risk_lower_pp) && Number.isFinite(delta.risk_upper_pp) &&
    delta.risk_lower_pp <= 0 && delta.risk_upper_pp >= 0;
  const paired = Number.isFinite(delta.paired_risk_se_pp);
  const capacities = paired ? `<h3>${text.capacities}</h3>` +
    definitions(text.capacity.map((label, i) => [label, number(delta["capacity_" + i])])) : "";
  let physical = "";
  if (row.h3_discards && !noChange(row) && !view.conditional) {
    physical = `<h3>${text.changes}</h3>` + capacityTable(row.h3_discards);
  }
  return section(text.comparison, `<p>${text.h3}</p>${physical}
    <h3>${text.difference}</h3>
    ${definitions([
      [text.reduction, signed(delta.risk_reduction_pp) + text.points],
      ...(paired ? [[text.riskError, fixed(delta.paired_risk_se_pp) + text.points]] : []),
      [text.conservative, bounds + text.points],
      [text.differenceEV, payoff(delta.h3_minus_keep_ev)],
      [text.pairedError, percent(delta.paired_se)],
    ])}
    ${note(includesZero && (paired && !delta.risk_10 && !delta.risk_01 ? text.noDiscordance : text.bounds))}
    <p>${text.paired}</p>${capacities}`);
}

export function details(row, cards, view) {
  const context = evidence(row) + describeClass(row, cards);
  if (!row.metrics) return context;
  if (view.insufficient) {
    return section(text.observed, `<p>${text.counts}</p>` +
      actionTable(row, text.sampleName, [[text.played, "active", number], [text.cancellations, "canceled", number]]) +
      definitions([[text.keepLosses, number(row.metrics.actions.keep?.events.t0)],
        ...(row.mode === "B" ? [[text.h3Losses, number(row.metrics.actions.H3?.events.t0)]] : [])])) + context;
  }
  const pass = row.entry === "pass"
    ? `<p>${text.passGrade}</p>` : "";
  const ranges = Object.keys(row.metrics.actions).filter(key => ["H3", "keep"].includes(key)).map(key => {
    const a = row.metrics.actions[key];
    return `<h3>${planName(key)}</h3>${definitions([
      [text.riskInterval, interval(a.risk_low, a.risk_high)],
      [text.successInterval, interval(a.success_low, a.success_high)],
      [text.standardError, percent(a.ev_se)],
    ])}`;
  }).join("");
  const general = section(text.ifPlay, pass + `<p>${text.ev}</p><p>${text.canceled}</p>` +
    (noChange(row) ? `<p>${text.noChange}</p>` : "") +
    actionTable(row, text.allCases, [
      ...estimates, [text.participation, "q"], [text.success, "success"], [text.tricks, "tricks", fixed],
    ]));
  const active = section(text.active, `<p>${text.activeNote}</p>` +
    actionTable(row, text.ifActive, [
      [text.played, "active", number], [text.zero, "p0"], [text.one, "p1"],
      [text.two, "p2"], [text.three, "p3"], [text.tricks, "active_tricks", fixed],
      [text.expected, "active_ev", payoff],
    ]));
  const uncertainty = section(text.precision, ranges + `<p>${text.wilson}</p>`);
  return general + contrast(row, view) + active + uncertainty + context;
}
