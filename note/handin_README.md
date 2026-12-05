# Use case 09 · Dealer credit & receivables early warning

| File | What it is |
|---|---|
| `Dealer_Receivables_Watch.html` | The dashboard. Opens in any browser, works offline. |
| `Note_UC09_Dealer_Receivables.pdf` | Phase 1 one-page note: what each page answers, data, assumptions, flag thresholds. |
| `Model_Note_UC09.pdf` | Phase 2 one-page model note: what is predicted, features, test result against the rules, segments and actions, limits. |
| `Action_Note_UC09.pdf` | Extension: one-page note on the action model (which collection action works for which dealer, from a randomised pilot). |
| `data/` | The updated dummy dataset: source tables, `dealer_month` with the model score, `model_features`, `dealer_segments`, the answer key, and `README.md` (data dictionary and built-in relationships). |
| `screenshots/` | Every page in light and dark mode. |
| `source/` | `generate_data.py` (dataset), `train_models.py` (models), `model_report.txt` (training output), `requirements.txt`. |

Website: https://adaacar.github.io/arcelik-uc09-dealer-receivables/
