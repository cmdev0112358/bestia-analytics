# Bestia Analytics

Bestia Analytics is an educational and statistical study of the Italian card game Bestia. **Consigliere v1.2** is an Italian-language adviser for three-card play. All estimates ship with the application. Opening a hand requires no simulation, account or backend.

## Use the adviser

Open the hosted site or serve the project locally. From the repository root, with Python 3.11 or newer, run

```powershell
python -m http.server 8000 --bind 127.0.0.1 --protocol HTTP/1.1 --directory docs
```

Open [the local site](http://127.0.0.1:8000/) in a modern browser. Use HTTP or HTTPS so the browser can load modules and compressed data.

1. Choose the mode, table size (5 to 10), opponent profile and your position in declaration order. Position 1 follows the dealer.
2. Enter the number of earlier declarations, your three cards and the visible trump indicator.
3. Read the proposed action, expected return as a share of the pot and zero-trick risk. Expand the details for sample sizes, evidence grades and alternative plans. The adviser flags weak evidence and missing histories.

**Mode A** keeps the original hand on entry and draws three cards on a redeal. **Mode B** allows a declarer to exchange up to two cards. A redeal draws four and discards one. Exchanges precede redeals. Capacity is finite and discards stay out of play.

### Offline use

On HTTPS or a loopback address, open the information panel, choose **Scarica dati mancanti** and wait for **Tutti i tavoli disponibili offline**. Reopen the same address in the same browser. Interrupted downloads can resume. Browser storage may be evicted. Reconnect and verify the download after an update. The panel also offers light, dark and automatic themes.

## How to interpret the estimates

Monte Carlo trials sample compatible deals for each of 105 initial hand classes. A class records the trump count, highest trump rank and separate counts of non-trump Asso and Tre. The classes partition 365,560 possible hand and indicator combinations. The adviser uses the actual cards to identify H3 discards. Its estimates average over similar hands.

The four opponent profiles are standard, selective and two mixtures of seat styles. Their probabilities are modeling assumptions. H3 exchanges the weakest eligible non-trumps below Fante. H4 leads the strongest legal card and follows with the weakest winning card if possible, otherwise the weakest legal card.

Plans share sampled deals for paired comparisons. Training selects a plan before independent validation. Return equals tricks won divided by three, less one pot for an active player taking no tricks. Nonparticipation and canceled rounds contribute zero. A positive estimate cannot guarantee a gain. The model covers one round and excludes bankroll dynamics, negotiation and future pot recovery.

| Experiment | Scheduled draws | Policy outcomes | Accepted replacements |
| --- | ---: | ---: | ---: |
| Original campaign 02 | 51,975,000 | 467,775,000 | Baseline |
| Targeted refinement 01 | 5,500,000 | 49,500,000 | 197 |
| Exchange refinement 02 | 18,540,000 | 92,700,000 | 109 |
| **Total** | **76,015,000** | **609,975,000** | **306** |

The 360 partitions contain 205,800 decision keys. Release checks matched every key to the reviewed records. Of 2,438 exchange cases examined, 2,072 had supported entry and plan choices after review and 366 remained unresolved. Paired outcomes and overlapping history groups do not count as independent evidence.

## Repository

| Path | Contents |
| --- | --- |
| `docs/` | Complete static site, [Piacentine cards](ATTRIBUTION.md), SVG suit icons and compressed data |
| `src/bestia/` | Rules, policies, sampling, estimates and study engine |
| `run_campaign.py`, `audit/` | Original campaign and statistical verification |
| `refinement/`, `exchange02/` | Frozen selections, workers and comparison procedures |
| `dashboard/`, `web_app.py` | SQLite preparation, consolidation and static export |
| `science/`, `scripts/`, `tests/` | Methods, fingerprints, verification and regression tests |

## Development and reproduction

Use a fresh virtual environment from the repository root. The research code uses the Python standard library. The development extra installs pytest and Ruff.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

For exact replay, first check the [reference environment and workflow](science/REPRODUCTION.md). The workflow runs the original campaign, audits it, applies both refinements and generates a new site in `results/site/` with `python -m web_app`. It keeps the published `docs/` intact. The browser data alone cannot reconstruct the excluded raw observations.

For GitHub Pages, serve `docs/` from the chosen branch. Keep `.nojekyll`, `docs/assets/cards/` and every file in `docs/data/`. Relative URLs support the project path `/bestia-analytics/`.

The service worker caches all 40 faces during installation. The separate offline download covers the statistical partitions. The current web release pins the packager, worker and unchanged scientific reference in `web_release.json`. Run `python -I -S -B scripts/verify_release.py` to check the published assets and campaign plan without sampling.
