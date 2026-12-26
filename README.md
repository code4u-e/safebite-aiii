# SafeBite AI

AIC354 · Food safety inspection risk prediction and inspector planning for Chicago

**Start with START_HERE.md** for the click-by-click Windows and PyCharm guide. In PowerShell open this folder, run **.\setup_windows.cmd**, then run **.\.venv\Scripts\python.exe app.py**. Open http://127.0.0.1:8000. The server binds only to this computer. The dashboard uses the included model and data files offline. All calculations are local.

## Features

- Six tuned models and a combined (average) estimate, with a model lab showing metrics, confusion matrix and curves.
- Restaurant search, globe view, what-if scenarios with validation, reliability warnings and printable reports.
- **Research contribution 1:** grouped SHAP explanations.
- **Research contribution 2:** inspector assignment planner for any month or full year, with CSV export.

## Research question

For a restaurant with recorded history that receives a routine inspection in a given month, can pre-month information help prioritize limited inspection slots? A location is identified by license. The historical roster for a month is an assumption for evaluation. This prototype has no live city roster and no city endorsement. It does not determine whether a restaurant is safe today.

## Files and order of work

| File | Purpose |
|---|---|
| data/chicago.csv.gz | Frozen compressed extract of original public records. Pandas reads it directly. |
| dataset.py | Download query, cleaning, time-aware historical features and train, validation and test splits. |
| train.py | Six tuned pipelines, model selection, probability and threshold metrics. |
| advanced.py | Grouped Shapley explanations, assignment solver and historical evaluation. |
| SafeBite.ipynb | Executed notebook linking all steps, plots and interpretations. Run beside the Python modules. |
| app.py and static/ | FastAPI server and local interface. No separate JavaScript toolchain required. |
| outputs/models.joblib | Fitted transformers and models, training reference sample, test cohort and scores. Only use trusted local artifacts. |
| outputs/*.csv and audit.json | Model comparison, monthly assignments summary, explanation evaluation and data counts. |
| test_safebite.py | Twelve checks covering time splits, input validity, explanations, capacity and leakage. |

## Data and modeling

Source and attribution — City of Chicago, Department of Public Health, [Food Inspections](https://data.cityofchicago.org/Health-Human-Services/Food-Inspections/4ijn-s7e5), retrieved December 21, 2026. The project includes a selected-column extract. [Chicago data terms](https://www.chicago.gov/city/en/narr/foia/data_disclaimer.html). To request a separate copy, run the project interpreter with **dataset.py --refresh**. The endpoint, field names, filters and 250,000-row ceiling are in QUERY. This writes data/refresh.csv.gz. The public portal can revise older records. Preserve the original snapshot to reproduce the reported results.

- July 2018 to December 2025 inclusive. 131,469 raw inspections, 75,340 eligible graded restaurant history rows before ambiguous-day removal, 31,472 modeled targets after selecting first routine visits per license-month, requiring prior history and filtering previous coordinates. No synthetic examples or resampling.
- Fail is positive. Pass and Pass w/ Conditions count as non-fail. A conditional pass does not imply the absence of issues. Ungraded visits are excluded.
- At each month's first day the last known risk class, ZIP, previous result, prior graded visit count, prior failure share and days since last completed visit are available. The calendar month is known. No same-month results, notes, current inspection characteristics, name, license or inspection ID enter a predictor. Names and coordinates come from earlier history. ZIP and risk may carry historical biases.
- Prior visits within the test year can inform later months. The models stay fixed. Train through 2023 (19,583), validate in 2024 (5,970) and evaluate in 2025 (5,919). Fit encoding and scaling inside each training pipeline with a fixed seed of 354. The app exposes a decision threshold. It changes flagging, leaving the predicted probability unchanged.

## Results and limitations

CatBoost led 2024 validation average precision (0.3243) with history features and tuning. On 2025: AP 0.325, ROC AUC 0.640, precision 0.292, recall 0.743. The gain over simple failure-rate ranking (AP 0.290) is modest. The 2025 set had been examined before this revision. Feature ablation is in outputs/feature_ablation.csv, ZIP ablation (run on the basic features) in outputs/zip_ablation.csv.

### Extension 1: grouped SHAP

Four feature groups, all 16 subsets. Replacing the top group changed the score by 7.26 points against 2.85 for a random group: sensitivity, not causation.

### Extension 2: inspector planning

In 576 simulated visits: original order 138 failures, failure-rate ranking 187, ML risk ranking 218, joint planner 221. Straight-line travel with the same slot matching: 7,969, 6,810, 6,655 and 5,251 km. Planner travel is 21% below risk-only. Simulations, not road mileage.

### Reliability warnings, future planning, reports

Restaurants with one prior visit are ranked clearly worse (ROC AUC 0.57 against 0.65). Model disagreement shows higher Brier loss but similar AUC, and its group also fails more often, so it is weak evidence. The unusual-history flag did not identify worse predictions and is informational only (outputs/reliability.csv).

Future planning uses a copy of the selected model refit on all records, with features built only from records before the chosen date. It has no outcomes to evaluate. The report page prints or saves as PDF from the browser.

## Research and implementation references

- [City of Chicago inspection forecasting](https://chicago.github.io/food-inspections-evaluation/) inspired the prioritization question. Its critical-violation outcome differs from this project's Fail label.
- [Lundberg and Lee, 2017, A Unified Approach to Interpreting Model Predictions](https://arxiv.org/abs/1705.07874) and [SHAP exact enumeration](https://shap.readthedocs.io/en/latest/example_notebooks/api_examples/explainers/Exact.html). This code computes grouped Shapley values directly.
- [SciPy linear sum assignment](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linear_sum_assignment.html) provides the maximum-weight solver.
- [Scikit-learn average precision](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.average_precision_score.html) explains the selection metric.
- [PyCharm interpreter setup](https://www.jetbrains.com/help/pycharm/configuring-python-interpreter.html) and [Python on Windows](https://docs.python.org/3/using/windows.html).

## AI assistance disclosure

ChatGPT/Codex assisted with design, data retrieval, code, evaluation, tests, interface, notebook and documentation. Claude assisted with review, fair baselines, tuning, the neural network, the ZIP ablation, the 3D interface and documentation. Three.js r160 is bundled (MIT, static/THREE_LICENSE).

## Certainty, fairness and the 2026 holdout

`insights.py` writes 95% ranges and error rates by ZIP area (shown at the Trust page). `holdout_2026.py` scores the frozen models on newer records after `dataset.py --refresh`; the 2026 results are below.

## Interface and combined estimate

`static/ui.html`, `ui.css` and `ui.js` hold the interface; `intro.js` draws the 3D opening. The combined estimate is a soft-voting average of the six models; it is an extra view, not a seventh algorithm. `python verify_source.py` compares the packaged data with the live portal (needs internet).

## 2026 check (supersedes the earlier note that the holdout had not been run)

4,086 routine inspections, January to November 2026, scored by the models as trained on 2018-2023. ROC AUC 0.636 (95% range 0.616-0.656), average precision 0.335 (0.310-0.364), against 0.303 for the simple rule. In 528 simulated visits: original order 141 failures, simple rule 193, ML ranking 204, planner 195. Against the original order the planner found 54 more (30 to 78). Against the simple rule it found 2 more (-10 to 15), so that 2025 advantage did not repeat. Planner travel was 4,771 km against 6,129 for ML ranking. Data: data/refresh.csv.gz, downloaded from data.cityofchicago.org.

## Unified planner (current interface)

The Planner covers any month or a full year. 2025 and 2026 use the models trained on 2018–2023 and compare with recorded outcomes. 2027 and 2028 use the six tuned models refit on all complete months (outputs/forecast.joblib); their failure counts are model estimates with no outcomes, likely optimistic for top-ranked places, and no accuracy is claimed. A full forecast year visits each restaurant at most once. The Models page shows a confusion matrix, ROC and precision-recall curves for any model or the combined average. The separate Future tab described above was merged into the Planner.

Dates are picked from a calendar, from January 2025 to any later year. Months without complete results (December 2026 onwards) are forecasts; recency is capped at 3000 days, so very distant years look alike and are only illustrative. For past months the Planner can compare its visits with the live City of Chicago portal (internet needed). The Data page shows failure shares.
