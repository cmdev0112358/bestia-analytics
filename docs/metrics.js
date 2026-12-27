// Decode single-class sufficient statistics from dashboard.data.unpack.
// No sampling, policy comparisons for selection, or cross-study pooling.
import {classify, options, partitionKey} from "./model.js";

function estimate(count, total, squares = total, scale = 1) {
  const mean = count ? total / count / scale : null;
  const variance = count > 1 ? Math.max(0, squares - total * total / count) /
    (count * (count - 1)) : null;
  return [mean, variance === null ? null : Math.sqrt(variance) / scale];
}

function wilson(rate, count) {
  const z = 1.959963984540054;
  const denominator = 1 + z * z / count;
  const center = (rate + z * z / (2 * count)) / denominator;
  const half = z * Math.sqrt(rate * (1 - rate) / count + z * z / (4 * count * count)) / denominator;
  return [Math.max(0, center - half), Math.min(1, center + half)];
}

function action(events, n) {
  const {t0, t1, t2, t3, changed, no_declarer, lone_declarer_withdraws} = events;
  const won = t1 + t2 + t3;
  const active = t0 + won;
  const tricks = t1 + 2 * t2 + 3 * t3;
  const squares = t1 + 4 * t2 + 9 * t3;
  const result = {
    events, active, active_effective: active, nonparticipating: n - active,
    canceled: no_declarer + lone_declarer_withdraws, changed_rate: changed / n,
    active_success: active ? won / active : null,
  };
  function add(key, ...args) {
    [result[key], result[key + "_se"]] = estimate(...args);
  }
  add("q", n, active);
  add("success", n, won);
  for (const [prefix, count] of [["", n], ["active_", active]]) {
    add(prefix + "risk", count, t0);
    add(prefix + "tricks", count, tricks, squares);
    add(prefix + "ev", count, tricks - 3 * t0, squares + 9 * t0, 3);
  }
  for (let i = 0; i <= 3; i++) add("p" + i, active, events["t" + i]);
  for (const key of ["risk", "success"]) {
    [result[key + "_low"], result[key + "_high"]] = wilson(result[key], n);
  }
  return result;
}

function contrast({keep, H3}, pairs, n, joint) {
  const reduction = 100 * (keep.risk - H3.risk);
  const half = 100 * Math.sqrt(2 * Math.log(40) / n);
  const [difference, se] = pairs["keep|H3"];
  const result = {
    h3_minus_keep_ev: -difference, paired_se: se, risk_reduction_pp: reduction,
    risk_lower_pp: Math.max(-100, reduction - half),
    risk_upper_pp: Math.min(100, reduction + half),
    effective: n, keep_active: keep.active, h3_active: H3.active,
  };
  if (joint) {
    // Paired loss difference on all matched draws. Sparse counters omit zeros.
    const a = joint.risk_10 ?? 0, b = joint.risk_01 ?? 0;
    const mean = (a - b) / n;
    result.paired_risk_se_pp = n > 1
      ? 100 * Math.sqrt(Math.max(0, a + b - n * mean ** 2) / (n * (n - 1))) : null;
    // Keep the reviewed conservative bounds even with no discordant losses.
    for (const key of ["risk_00", "risk_01", "risk_10", "risk_11",
      "capacity_0", "capacity_1", "capacity_2", "different"]) result[key] = joint[key] ?? 0;
  }
  return result;
}

function unpack(row, index) {
  const source = row.metrics_source;
  const second = source === "refinement_02";
  const draws = second ? row.draws : source === "refinement_01" ? 10000 :
    source === "final_campaign_02" ? 2500 : null;
  if (!draws || (second && (!row.joint || row.mode !== "B"))) throw new Error("Invalid source");
  const sample = source === "final_campaign_02" ? row.original_sample : row.fresh_sample;
  if (sample === null && row.validation_n === 0) return null;
  const [n, counts, moments] = sample;
  if (!n || n !== row.validation_n) throw new Error("Invalid sample");
  const names = index.actions[row.mode];
  const actions = {}, pairs = {}, equal_pairs = [];
  let pair = 0;
  names.forEach((left, i) => {
    const events = Object.fromEntries(index.events.map((key, j) => [key, counts[i][j]]));
    actions[left] = action(events, n);
    for (const right of names.slice(i + 1)) {
      const key = left + "|" + right;
      const [total, squares] = moments[pair++];
      pairs[key] = estimate(n, total, squares, 3);
      if (!squares) equal_pairs.push(key);
    }
  });
  return {
    n, effective: n, draws, population: row.population, source, frequency: n / draws,
    actions, pairs, equal_pairs, exchange: row.mode === "B" ? contrast(actions, pairs, n, row.joint) : null,
  };
}

export function lookup(index, partition, context, cards, aggregate = false) {
  const key = partitionKey(context);
  const hand = cards.slice(0, 3), indicator = cards[3];
  const label = classify(hand, indicator);
  const prior = aggregate ? "all" : String(context.prior);
  const values = partition.records[label + ":" + prior];
  if (key !== partition.key || !values) {
    throw new Error("Missing decision");
  }
  const row = {...context, hand: label, prior};
  index.columns.forEach((field, i) => { row[field] = values[i]; });
  const extra = row.metrics_source === "refinement_02" ? index.exchange_columns : [];
  if (values.length !== index.columns.length + extra.length) throw new Error("Invalid decision");
  extra.forEach((field, i) => { row[field] = values[index.columns.length + i]; });
  row.metrics = unpack(row, index);
  delete row.original_sample;
  delete row.fresh_sample;
  delete row.joint;
  delete row.draws;
  row.sparse = row.validation_n < 100;
  row.metrics_fallback = row.fresh_validation_n === 0 && row.metrics !== null;
  row.exchange_plan = row.mode === "B" && row.metrics ? row.declare_plan : null;
  row.h3_discards = aggregate ? null : options(hand, indicator, context);
  return row;
}
