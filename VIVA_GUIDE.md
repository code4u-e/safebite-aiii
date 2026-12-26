# Viva guide

**Flow:** dataset.py (history known before the month) → train.py (six models, tuned on 2024) → advanced.py (SHAP and planner) → app.py (API) → static/ui.js (screen).

- **Leakage?** Features use only visits before the 1st of the month (`merge_asof`, `allow_exact_matches=False`).
- **Why time split?** Train to 2023, validate 2024, test 2025, as in real use.
- **Average precision?** The area summary of precision against recall. Random ranking scores about the failure share (0.23).
- **Why is it low?** History alone says little about what an inspector will find.
- **Why remove ZIP?** Validation did not get worse without it (outputs/zip_ablation.csv), and it can carry neighbourhood bias. Location is still used for travel. This does not prove the model is fair.
- **SHAP formula?** A group's value is its average added effect over all subsets S of the other groups, weighted |S|!(n-|S|-1)!/n!. Here n = 4.
- **Planner?** `linear_sum_assignment` matches restaurants to slots to maximise (day weight × risk) − (travel weight × km).
- **Why fair travel?** Every strategy's chosen restaurants get the same best matching to slots.
- **Neural network?** One hidden layer of neurons; alpha is the penalty that limits overfitting.
- **3D shield?** Three.js extrudes a 2D shield outline into a bevelled solid, adds lights, and animates it each frame.

**Practise changing:** `GRIDS` in train.py, `penalty` in the planner, a colour in static/fx.css. Predict the effect first, then run it.

- **New features?** Recent failures, failure streak, conditional and complaint shares, smoothed rate (failures+1)/(visits+4), days since last failure. All from earlier visits; kept because validation AP rose.
- **Future mode?** State of each restaurant before the chosen date, scored by a model refit on all data. No outcomes, so no accuracy claim.
- **Reliability warnings?** Only short history has clear evidence behind it.

- **Is it up to date?** Trained 2018–2023, tuned 2024, tested 2025, then checked unchanged on Jan–Nov 2026: ROC AUC 0.636. The planner still beat the original order (195 v 141), but not the simple rule by a meaningful margin (195 v 193).

- **Forecast vs replay?** Replay compares with real results (2025, 2026). Forecast (2027+) only shows what the model expects.
- **Confusion matrix?** Passed or failed against flagged or not at the threshold. Lowering the threshold catches more failures and flags more passing places.
