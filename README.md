<p align="center">

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](scripts/requirements.txt)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.x-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white)](scripts/requirements.txt)
[![model](https://img.shields.io/badge/model-BERTimbau%20base-f59e0b?style=for-the-badge)](https://huggingface.co/neuralmind/bert-base-portuguese-cased)
[![heads](https://img.shields.io/badge/heads-empathy%20·%20assertiveness%20·%20tone-1c1917?style=for-the-badge)](#rubric)
[![split](https://img.shields.io/badge/split-80%2F20%20·%20seed%2042-334155?style=for-the-badge)](#training)
[![n](https://img.shields.io/badge/n-315%20·%20test%2063-0f766e?style=for-the-badge)](#result)

</p>

<p align="center">

[![Hugging Face](https://img.shields.io/badge/Hugging%20Face-transformers-ffcc4d?style=flat-square&logo=huggingface&logoColor=black)](scripts/requirements.txt)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-metrics-f89939?style=flat-square&logo=scikitlearn&logoColor=white)](scripts/requirements.txt)
[![loss](https://img.shields.io/badge/loss-sum%20of%203%20cross--entropies-44403c?style=flat-square)](#training)
[![weights](https://img.shields.io/badge/weights-balanced%20·%20mean%201-b45309?style=flat-square)](#training)
[![seed](https://img.shields.io/badge/seed-42-0f172a?style=flat-square)](#training)
[![schema](https://img.shields.io/badge/metrics-v2__extended-57534e?style=flat-square)](#result)

</p>

# Classifying Recife Portuguese under nonviolent communication

Inspired by sentiment analysis—but focused on nuances general-purpose LLMs often miss. I fine-tuned a multi-head BERTimbau classifier on Recife Portuguese (empathy, assertiveness, and tone) following Non Violent Communication pappers to highlight the value of targeted fine-tuning, the real trade-offs of balanced class weights, and why choosing the right evaluation metrics changes the whole story.
 
Most text classifiers look great on accuracy until you check the rare classes. So I wanted to produce a balanced class weights to fix minority-class collapse—and identify where the accuracy pays the price.

So we have short sentences in Recife Portuguese, labeled with nonviolent-communication criteria: empathy, assertiveness, and tone. A shared [BERTimbau](https://huggingface.co/neuralmind/bert-base-portuguese-cased) encoder feeds three linear heads, trained with balanced class weights. On one CSV and one split, the unweighted loss never emits the rare classes; balanced weights fill those columns, and tone accuracy get some important trade-offs due to all of this.

<p align="center">
  <img src="assets/metrics-3d.gif" width="820" alt="Rotating 3D bars of holdout scores. Slate bars are the run without class weights, amber bars the run with balanced weights. Front row is balanced accuracy, then macro-F1, MCC, and Cohen's kappa. Tone's rear bars, MCC and kappa, are taller in slate than in amber.">
</p>

<p align="center">
  <img src="assets/confusion.gif" width="900" alt="Confusion matrices toggling between no class weights and balanced weights. Without weights the Baixo column is entirely zero for empathy and assertiveness, and the Aggressive column is entirely zero for tone. With weights those columns contain predictions. Counts are the 63-row holdout. Tone axis labels are Aggressive, Friendly, and Neutral.">
</p>

The GIF alternates the two recorded matrices. Counts below are the same numbers, from `metrics.json`.

## Result

Both runs use `web/database/output.csv`, SHA-256 `3f35869a…`, 315 complete rows, seed 42, stratified on tone: 252 train / 63 test.

| Head | Weights | Acc. | Bal. acc. | Macro-F1 | MCC | Cohen κ | κ linear | κ quadratic |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Empathy | off | 0.556 | 0.444 | 0.403 | 0.243 | 0.230 | 0.239 | 0.252 |
| Empathy | on | 0.540 | 0.546 | 0.527 | 0.296 | 0.290 | 0.295 | 0.300 |
| Assertiveness | off | 0.619 | 0.454 | 0.418 | 0.316 | 0.291 | 0.305 | 0.323 |
| Assertiveness | on | 0.619 | 0.557 | 0.559 | 0.365 | 0.363 | 0.341 | 0.314 |
| Tone | off | 0.603 | 0.487 | 0.441 | 0.339 | 0.323 | — | — |
| Tone | on | 0.508 | 0.511 | 0.484 | 0.251 | 0.247 | — | — |

Rounded to 3 decimals. Schema `v2_extended`. Micro-F1 equals accuracy on these single-label heads, so it is not a second result.

| Run | `run_id` | Train loss (epochs 1–3) |
| --- | --- | --- |
| No class weights | `20260419T175208111238Z` | 3.191 → 2.947 → 2.720 |
| Balanced weights | `20260419T190958069324Z` | 3.308 → 3.056 → 2.765 |

Loss is the sum of the three cross-entropies. It is still falling at epoch 3.

## Matrices

Rows are the true class, columns the prediction, in `LabelEncoder` order (alphabetical).

**No class weights.** Baixo and Aggressive are never predicted. Accuracy is mostly the majority class.

| Empathy | Alto | Baixo | Médio | Assertiveness | Alto | Baixo | Médio | Tone | Aggressive | Friendly | Neutral |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Alto | 14 | 0 | 9 | Alto | 29 | 0 | 3 | Aggressive | 0 | 7 | 4 |
| Baixo | 3 | 0 | 8 | Baixo | 4 | 0 | 5 | Friendly | 0 | 20 | 7 |
| Médio | 8 | 0 | 21 | Médio | 12 | 0 | 10 | Neutral | 0 | 7 | 18 |

**Balanced weights.** Same rows. Baixo recall is 6/11 (empathy) and 3/9 (assertiveness). Aggressive recall is 6/11. Assertiveness still never predicts Baixo when the truth is Médio (`0` in that cell).

| Empathy | Alto | Baixo | Médio | Assertiveness | Alto | Baixo | Médio | Tone | Aggressive | Friendly | Neutral |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| Alto | 14 | 4 | 5 | Alto | 21 | 4 | 7 | Aggressive | 6 | 2 | 3 |
| Baixo | 3 | 6 | 2 | Baixo | 2 | 3 | 4 | Friendly | 2 | 18 | 7 |
| Médio | 10 | 5 | 14 | Médio | 7 | 0 | 15 | Neutral | 10 | 7 | 8 |

Row-normalized copies (each true class sums to 1) sit next to the counts in each `metrics.json`.

## What the numbers are

| Metric | Use here |
| --- | --- |
| Accuracy | Share of the 63 sentences called right. Inflated when a column of the matrix is empty. |
| Balanced accuracy | Mean of the per-class recalls. 1/3 when a three-class head always emits one label. |
| Macro-F1 | Unweighted mean of per-class F1. The headline once Baixo and Aggressive matter. |
| Weighted F1 / precision / recall | Same scores, pulled toward Alto, Médio, Friendly, and Neutral. |
| Micro-F1 | Equals accuracy for one multiclass head. |
| MCC | Correlation of the gold and predicted labels, in [−1, 1]. Zero on a constant predictor. |
| Cohen κ | Agreement beyond chance. Zero on a constant predictor. |
| κ linear / quadratic | Same κ on the scale Baixo < Médio < Alto. Quadratic penalizes Baixo↔Alto more than an adjacent miss. `null` for tone: Aggressive, Neutral, and Friendly have no such order. |

On assertiveness, quadratic κ does not follow the macro-F1 gain: 0.323 → 0.314. Distant mistakes are still in the matrix.

## Rubric

Labels come from the local reviewer. Definitions are the ones in the UI.

| Head | Levels | Meaning |
| --- | --- | --- |
| Empathy | Baixo · Médio · Alto | No explicit recognition of the other person's state · partial or implicit · explicit recognition and validation |
| Assertiveness | Baixo · Médio · Alto | Vague, evasive, or passive · position stated, but hedged · clear, direct, and respectful |
| Tone | Aggressive · Neutral · Friendly | Hostile or accusatory · informative, no marked courtesy or hostility · cordial, with courtesy or softening |

The CSV keeps the Portuguese tone tokens: Aggressive = `Agressivo`, Neutral = `Neutro`, Friendly = `Amigável`. Matrix column order follows the encoder (`Agressivo`, `Amigável`, `Neutro`), which is Aggressive, Friendly, Neutral.

Full corpus of 315: empathy Médio 141 / Alto 114 / Baixo 60; assertiveness Alto 151 / Médio 111 / Baixo 53; tone Friendly 133 / Neutral 126 / Aggressive 56.

<p align="center">
  <img width="820" alt="Rubric reviewer: one sentence and three radio groups for empathy, assertiveness, and tone." src="https://github.com/user-attachments/assets/45e1dacc-70c9-4dbc-b99f-f33bdeab71a2">
</p>
<p align="center">
  <img width="820" alt="Same reviewer, scrolled, with the tone options visible." src="https://github.com/user-attachments/assets/13fb3e6e-17f9-4235-a50a-dedc86f59b64">
</p>

## Training

```mermaid
flowchart LR
  csv["output.csv"] --> clean["drop incomplete rows"]
  clean --> split["80/20 · stratify tone · seed 42"]
  split --> cls["BERTimbau [CLS] · dropout 0.1"]
  cls --> heads["3 linear heads"]
  heads --> loss["sum of cross-entropies"]
  loss --> run["classification_runs/run_id"]
```

`neuralmind/bert-base-portuguese-cased`. The classification vector is the first token of the last hidden state. AdamW, linear warmup, gradient clip at global norm 1.0. Weights, when on, are sklearn-balanced — `n / (K · n_c)` — then divided by their mean so the loss scale stays near unweighted cross-entropy. They are computed on the training fold only.

| Parameter | Value |
| --- | --- |
| Epochs | 3 |
| Batch size | 8 |
| Max length | 128 |
| Learning rate | 2e-5 |
| Warmup | 10% of steps |
| Optimizer | AdamW, clip 1.0 |
| Dropout | 0.1 |
| Seed | 42 |
| Test size | 0.2 |
| Stratify | tone only |

Weights on the 252 training rows. Columns are the class, not its frequency rank.

| Head | Low `Baixo` | Medium `Médio` | High `Alto` |
| --- | ---: | ---: | ---: |
| Empathy | 1.518 | 0.664 | 0.818 |
| Assertiveness | 1.609 | 0.796 | 0.595 |

| Head | Aggressive | Neutral | Friendly |
| --- | ---: | ---: | ---: |
| Tone | 1.604 | 0.715 | 0.681 |

## Limits

- One holdout of 63 sentences and one seed. A few flipped labels move accuracy in the third decimal. No interval is reported.
- The split is stratified on tone only, so empathy and assertiveness proportions in the test fold are not guaranteed.
- Epochs stop at 3 while train loss is still falling. There is no validation fold and no early stopping. The length is a budget for a small set, not a detected plateau.
- Unweighted training collapses to the frequent labels. Balanced weights recover minority recall and macro-F1, and they lower tone accuracy (0.603 → 0.508), tone MCC, and tone κ. Assertiveness quadratic κ also slips.
- Ordinal κ is not defined for tone. Treating Aggressive–Neutral–Friendly as Baixo–Médio–Alto would invent a scale.
- Earlier exports are a different dataset, not an ablation: `n` went 119 → 188 → 218 → 315, each with its own SHA-256. The 119-row run has κ = 0 on every head.
- ROC-AUC is not in the artifacts. No second rater is recorded, so the ceiling is unknown.

## Run

Label in the reviewer, then train. The classifier reads `web/database/output.csv` unless `BERTIMBAU_DATASET` is set. Each run writes `scripts/classification_runs/<run_id>/` (`manifest.json`, `split.json`, `metrics.json`, `predictions_test.csv`).

```bash
# reviewer — http://localhost:3000
bun install
bun run dev

# train, from scripts/
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python main.py classify

# the collapse condition, same script
BERTIMBAU_NO_CLASS_WEIGHTS=1 python main.py classify
```

The Docker image builds the Next.js reviewer only. It does not train the model. Weights download from Hugging Face on the first training run.
