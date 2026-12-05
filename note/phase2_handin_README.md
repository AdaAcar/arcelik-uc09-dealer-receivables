# Use case 09 · Dealer credit & receivables early warning · Phase 2

Course assignment, individual work. All data is invented; not affiliated with or endorsed by Arçelik A.Ş.

## What the brief asked for

| Asked for | File |
|---|---|
| Updated dashboard | `Dealer_Receivables_Watch.html`: opens in any browser and works offline. The Model and Segments pages are new; the risk score and segments also appear on Overview, Flags, Dealers and Dealer detail. Online copy: https://adaacar.github.io/arcelik-uc09-dealer-receivables/ |
| One-page model note | `Model_Note_UC09.pdf` |
| Code | `train_models.py` (both models, evaluation, dashboard data) and `generate_data.py` (the dataset), in this folder |
| Updated dataset | `data/`: `dealer_month.csv` now carries the risk score, model flag and outcome; `model_features.csv` and `dealer_segments.csv` are new; `README.md` is the data dictionary and lists the relationships built into the data |

## Extras, beyond the brief

- An action model (which collection action works for which dealer, learned from a randomised pilot in `data/pilot/`): section 9b of `train_models.py`, the Actions page, and `extras/Action_Note_UC09.pdf`.
- `robustness.py`: reruns everything on 20 other random draws of the data (results in `data/robustness.json`).
- `validate_referrals.py`: checks the action model's method on a published randomised trial (results in `data/external_check.json`; the trial data is free from doi:10.7910/DVN/PBQE5A but not redistributed here).
- `extras/Note_UC09_Dealer_Receivables.pdf`: the phase 1 note, for reference.

## To rerun

Python 3 with the packages in `requirements.txt`. From this folder:

```
python generate_data.py            # data/*.csv (fixed seed, so identical)
python generate_data.py --pilot    # data/pilot/ for the action model
python train_models.py             # models, evaluation and model.js
```

`model_report.txt` is the printed output of the run behind these files.
