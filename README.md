# Dealer Receivables Watch · Arçelik use case 09

> **Course assignment.** This is a student project built for a course brief, not an Arçelik product. It is not affiliated with or endorsed by Arçelik A.Ş. **All data is invented** (dummy dataset, fixed random seed); no real dealer, customer or company figures are used.

An early-warning dashboard for dealer credit and receivables: which dealers are drifting toward trouble, why, and how much exposure sits behind them.

**Phase 2** adds two scikit-learn models: a risk score (chance a dealer goes 90+ days overdue within 3 months), shown next to the phase 1 rules, with a threshold set from the cost of a bad debt against lost sales; and four payment-behaviour segments, each with one collection action. On held-out months (Feb–Jul 2026) the model costs ₺31M against ₺63M for the best phase 1 rule. An extension adds an action model (T-learner) trained on a randomised collections pilot in a separate 280-dealer network: it picks the cheapest effective action per dealer and costs 43% less than doing nothing. Phase 1 as handed in is tagged `phase-1`.

**Phase 3** adds a chat with Çelik, Arçelik's robot mascot (`assets/celik.png`, cropped from the company's 2025 relaunch video thumbnail): click the face at the bottom right. Claude picks from five tools (`agent/tools.js`) that read the dashboard's data and run the phase 2 risk model; each answer lists the tool calls and results behind it.

```
npm install
cp .env.example .env     # add an Anthropic API key; .env is never committed
npm run check            # tools against the CSVs and phase 2 scores, no key needed
npm run dev              # http://localhost:3000
npm run questions        # the 10 test questions; fills note/agent_note.html
```

Hosting: Vercel (`npx vercel deploy --prod`), with `ANTHROPIC_API_KEY` set as an environment variable there. The GitHub Pages and offline copies have no server, so Çelik does not answer in them.

- **Website:** https://adaacar.github.io/arcelik-uc09-dealer-receivables/ (GitHub Pages; logo-free public copy)
- **Live copy:** https://claude.ai/artifact/B4PadJtNYHR8RX53cXUydG
- **Offline copy:** open `Dealer_Receivables_Watch.html` in any browser.
- **One-page notes:** `note/Note_UC09_Dealer_Receivables.pdf` (dashboard), `note/Model_Note_UC09.pdf` (phase 2 models), `note/Action_Note_UC09.pdf` (action model extension)

## Warning flags
| Flag | Rule |
|---|---|
| Overdue rising | Overdue up 3 months in a row (≥5% each, ≥₺250k) |
| Limit pressure | Credit limit use above 90% |
| Aged debt | 90+ days overdue above 10% of balance |

A dealer with 2 or more flags is marked **Act**.

## Contents
| Path | What it is |
|---|---|
| `dashboard.html` | Dashboard source (reads `data.js`) |
| `Dealer_Receivables_Watch.html` | Single-file offline build |
| `data/` | 7 source tables, May 2024 – Oct 2026, the model features, segments and answer key, plus a data dictionary |
| `generate_data.py` | Regenerates the dummy dataset, including the relationships the models should find |
| `train_models.py` | Phase 2: builds features, trains and tests the risk model, clusters dealers, writes `model.js` and the new data columns |
| `model_report.txt` | Printed output of the last training run |
| `model.js` | Scores, segments and test results the dashboard reads |
| `validate_referrals.py` | Real-data check of the action model's method on a published randomised trial (Bryan, Karlan & Zinman, *Referrals*). Needs `external/referrals/Referrals_data.dta` from [doi:10.7910/DVN/PBQE5A](https://doi.org/10.7910/DVN/PBQE5A) (free, CC0, Dataverse guestbook); not redistributed here |
| `robustness.py` | Reruns everything on 20 other random draws of the data; writes `data/robustness.json` (~5 min) |
| `site/index.html`, `publish_site.sh` | Public website copy (no company logo, disclaimer footer); `./publish_site.sh` pushes it to the `gh-pages` branch for GitHub Pages |
| `note/*.tmpl.html` | Note templates; `train_models.py` fills in every number |
| `build_standalone.py` | Bundles the offline file |
| `build.sh` | Rebuilds everything: data, models, bundle, checks, screenshots, PDF notes, hand-in zip (macOS, needs Python 3, Node and Chrome; creates `.venv` from `requirements.txt`) |
| `screenshots/` | Every page in light and dark mode |
| `note/` | One-page notes, source and PDF |

## Screenshots
![Overview](screenshots/overview-light.png)
