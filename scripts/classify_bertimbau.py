# -*- encoding: utf-8 -*-
"""
BERTimbau classificador para empatia, assertividade e tom.

Base de treino 80/20, treino em 80% por teste em 20%, 3 épocas por conta do menor dataset.

O CSV de entrada é, por defeito, o export do avaliador web em ``web/database/output.csv``;
se não existir, usa-se ``scripts/baseline_dataset.csv``. Sobrescrever: env ``BERTIMBAU_DATASET``.

Cada execução grava uma pasta versionada em ``classification_runs/<run_id>/``:
  - ``manifest.json`` — seed, split, hash do CSV, hiperparâmetros, loss por época, commit git;
  - ``split.json`` — índices das linhas (pós-limpeza) em treino vs teste;
  - ``metrics.json`` — métricas agregadas (schema ``v2_extended``) + matrizes (contagens e linha normalizada) + relatórios por alvo;
  - ``predictions_test.csv`` — frases do holdout com ouro vs predito (rastreável ao CSV de entrada);
  - ``LATEST_RUN.txt`` (na pasta ``classification_runs``) — aponta a última rodada.

Métricas já presentes neste script (v1):
  - Acurácia; F1 (weighted + macro); classes preditas.
  - Precisão e recall (weighted); Cohen's kappa; relatório de classificação;
    matriz de confusão.
  - Cohen's kappa (Kappa de Cohen): concordância além do acaso; útil para
    classes desbalanceadas ou ordinais (ex.: níveis de empatia).
  - F1 macro: média do F1 por classe; valoriza todas as classes por igual,
    bom quando há desbalanceamento.
  - Matriz de confusão: mostra quais classes o modelo confunde entre si.
  - Relatório de classificação: precisão/recall por classe.

  - F1 micro; precisão/recall macro; acurácia balanceada; MCC (Matthews);
    kappa ordinal linear e quadrático (apenas empatia/assertividade: Baixo→Médio→Alto);
    matriz de confusão normalizada por linha (recall por classe verdadeira).
  Opcionais para o TCC (ainda NÃO presentes neste script):
  - ROC-AUC (one-vs-rest): área sob a curva ROC, uma curva por classe.
    Discriminabilidade por classe; interpretação de probabilidades. Vale a pena
    em dataset maior porque as curvas ROC ficam estáveis e permitem comparar
    melhor o modelo entre classes e entre experimentos.
  - Coeficiente de correlação de Matthews (MCC): métrica única que equilibra
    VP, VN, FP e FN; boa para binário ou visão por alvo. Vale a pena em dataset
    maior porque é menos sensível a desbalanceamento e dá um número único
    fácil de reportar e comparar entre rodadas.

Pesos por classe (recall em minorias):
  - Por defeito usa-se ``CrossEntropyLoss`` com pesos *balanced* por alvo (só
    treino), para reduzir recall 0 em classes raras. Ver
    ``docs/estrategia_recall_classes_minoritarias.md``. Desligar:
    ``BERTIMBAU_NO_CLASS_WEIGHTS=1``.
"""

# =============================================================================
# IMPORTS E CONFIGURAÇÃO
# =============================================================================

import json
import os
import hashlib
import subprocess
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Ordem ordinal da rúbrica (Baixo < Médio < Alto) para kappa ponderado e comparações antes/depois.
ORDINAL_EMPATHY_ASSERT = ["Baixo", "Médio", "Alto"]

import numpy as np
import pandas as pd
import torch
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    matthews_corrcoef,
    precision_score,
    recall_score,
    classification_report,
    confusion_matrix,
    cohen_kappa_score,
)
from torch.utils.data import Dataset
from transformers import (
    AutoTokenizer,
    AutoModel,
    get_linear_schedule_with_warmup,
)

warnings.filterwarnings("ignore")

# Caminhos: diretório do script, CSV de entrada e nome do modelo BERT no Hugging Face
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
# Baseline gerado pelo avaliador Next.js (web/app/api/*/route.ts → web/database/output.csv)
FRONTEND_BASELINE_PATH = REPO_ROOT / "web" / "database" / "output.csv"
# Cópia legada em scripts/ (se o frontend ainda não exportou)
FALLBACK_BASELINE_PATH = SCRIPT_DIR / "baseline_dataset.csv"
OUTPUT_RUNS_DIR = SCRIPT_DIR / "classification_runs"
BERTIMBAU_MODEL = "neuralmind/bert-base-portuguese-cased"


def resolve_dataset_path() -> tuple[Path, str]:
    """
    Define o CSV de entrada: prioriza o export do frontend, depois baseline local.

    Sobrescrever com variável de ambiente ``BERTIMBAU_DATASET`` (caminho absoluto ou relativo).
    Retorna ``(caminho, origem)`` com ``origem`` em ``{"env", "frontend", "fallback"}``.
    """
    override = (os.environ.get("BERTIMBAU_DATASET") or "").strip()
    if override:
        p = Path(override).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(
                f"BERTIMBAU_DATASET aponta para ficheiro inexistente: {p}"
            )
        return p, "env"
    if FRONTEND_BASELINE_PATH.is_file():
        return FRONTEND_BASELINE_PATH, "frontend"
    if FALLBACK_BASELINE_PATH.is_file():
        return FALLBACK_BASELINE_PATH, "fallback"
    raise FileNotFoundError(
        "Nenhum CSV de baseline encontrado. Opções:\n"
        f"  1) Exportar avaliações no frontend → {FRONTEND_BASELINE_PATH}\n"
        f"  2) Colocar uma cópia em {FALLBACK_BASELINE_PATH}\n"
        "  3) Definir BERTIMBAU_DATASET=/caminho/para/dataset.csv"
    )

# Hiperparâmetros de treino: semente para reprodutibilidade, 20% para teste,
# 3 épocas, batch 8, até 128 tokens por frase, learning rate e warmup (10% dos passos)
RANDOM_STATE = 42
TEST_SIZE = 0.2
EPOCHS = 3
BATCH_SIZE = 8
MAX_LENGTH = 128
LEARNING_RATE = 2e-5
WARMUP_RATIO = 0.1


def balanced_class_weights_tensor(y: np.ndarray, n_classes: int) -> torch.Tensor:
    """
    Pesos estilo sklearn ``balanced``: n_samples / (K * n_c) por classe c.
    Alinhados aos índices 0..n_classes-1. Classes sem exemplos no treino: 1.0.
    Normalizados para média 1.0 para manter escala da loss próxima da CE sem peso.
    """
    y = np.asarray(y, dtype=np.int64)
    counts = np.bincount(y, minlength=n_classes)
    n_samples = len(y)
    w = np.ones(n_classes, dtype=np.float64)
    for c in range(n_classes):
        if counts[c] > 0:
            w[c] = n_samples / (float(n_classes) * float(counts[c]))
        else:
            w[c] = 1.0
    m = w.mean()
    if m > 1e-12:
        w = w / m
    return torch.tensor(w, dtype=torch.float32)


# =============================================================================
# FASE 1: CARREGAMENTO E LIMPEZA DOS DADOS
# =============================================================================

def load_and_clean_data(path: Path) -> pd.DataFrame:
    """
    Carrega o CSV e prepara os dados para treino.
    - Lê o CSV com encoding UTF-8.
    - Remove espaços extras dos nomes das colunas e do texto da coluna 'frase'.
    - Remove linhas com rótulos faltando (empathy, assertiveness, tone) ou frase vazia.
    - Trata string vazia em rótulos como ausente (alinha com CSV com campo tone vazio).
    - Reindexa o DataFrame para índices sequenciais após as remoções.
    """
    df = pd.read_csv(path, encoding="utf-8")
    df = df.rename(columns={c: c.strip() for c in df.columns})
    df["frase"] = df["frase"].astype(str).str.strip()
    for col in ["empathy", "assertiveness", "tone"]:
        df[col] = df[col].apply(
            lambda x: x
            if pd.notna(x) and str(x).strip()
            else pd.NA
        )
    df = df.dropna(subset=["empathy", "assertiveness", "tone"])
    df = df[df["frase"].str.len() > 0]
    return df.reset_index(drop=True)


def sha256_file(path: Path) -> str:
    """Hash SHA-256 do arquivo (para rastrear exatamente qual CSV foi usado na rodada)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_git_commit(cwd: Path) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=8,
            check=True,
        )
        return proc.stdout.strip()
    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        FileNotFoundError,
        OSError,
    ):
        return None


def new_run_id() -> str:
    """Identificador único da rodada (UTC, ordenável por nome; inclui microsegundos)."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


# =============================================================================
# FASE 2: DATASET PyTorch (um exemplo = uma frase + três rótulos)
# =============================================================================

class MultiLabelDataset(Dataset):
    """
    Dataset PyTorch: cada item é uma frase tokenizada + os três rótulos (empatia, assertividade, tom).
    O tokenizer transforma o texto em input_ids e attention_mask (padding/truncagem em max_length).
    """

    def __init__(self, texts, empathy_ids, assert_ids, tone_ids, tokenizer, max_length):
        self.texts = list(texts)
        self.empathy_ids = torch.tensor(empathy_ids, dtype=torch.long)
        self.assert_ids = torch.tensor(assert_ids, dtype=torch.long)
        self.tone_ids = torch.tensor(tone_ids, dtype=torch.long)
        self.tokenizer = tokenizer
        self.max_length = max_length

    def __len__(self):
        return len(self.texts)

    def __getitem__(self, idx):
        # Tokenização: texto -> IDs e máscara de atenção (com padding/truncagem fixos)
        enc = self.tokenizer(
            self.texts[idx],
            max_length=self.max_length,
            padding="max_length",
            truncation=True,
            return_tensors="pt",
        )
        return {
            "input_ids": enc["input_ids"].squeeze(0),
            "attention_mask": enc["attention_mask"].squeeze(0),
            "empathy": self.empathy_ids[idx],
            "assertiveness": self.assert_ids[idx],
            "tone": self.tone_ids[idx],
        }


# =============================================================================
# FASE 3: MODELO — BERTimbau + três “cabeças” de classificação
# =============================================================================

class BERTimbauMultiHead(torch.nn.Module):
    """
    BERTimbau com três cabeças lineares (uma por alvo: empatia, assertividade, tom).
    Usa o vetor [CLS] da última camada do BERT, aplica dropout e projeta em n_classes por alvo.
    """

    def __init__(self, model_name, n_empathy, n_assert, n_tone, dropout=0.1):
        super().__init__()
        self.bert = AutoModel.from_pretrained(model_name)
        hidden = self.bert.config.hidden_size
        self.dropout = torch.nn.Dropout(dropout)
        self.empathy_head = torch.nn.Linear(hidden, n_empathy)
        self.assert_head = torch.nn.Linear(hidden, n_assert)
        self.tone_head = torch.nn.Linear(hidden, n_tone)

    def forward(self, input_ids, attention_mask):
        out = self.bert(input_ids=input_ids, attention_mask=attention_mask)
        cls = out.last_hidden_state[:, 0]  # representação [CLS] de cada frase no batch
        cls = self.dropout(cls)
        return self.empathy_head(cls), self.assert_head(cls), self.tone_head(cls)


# =============================================================================
# FASE 4: UMA ÉPOCA DE TREINO
# =============================================================================

def train_epoch(
    model,
    loader,
    device,
    optimizer,
    scheduler,
    crit_e: torch.nn.CrossEntropyLoss,
    crit_a: torch.nn.CrossEntropyLoss,
    crit_t: torch.nn.CrossEntropyLoss,
):
    """
    Roda uma época completa sobre o DataLoader de treino.
    Para cada batch: forward nos três alvos, soma das CrossEntropy, backward,
    gradient clipping (norma máx 1.0), step do optimizer e do scheduler.
    Retorna a perda média da época.
    """
    model.train()
    if len(loader) == 0:
        raise ValueError("DataLoader de treino está vazio; verifique o dataset e o split.")
    total_loss = 0.0
    for batch in loader:
        optimizer.zero_grad()
        input_ids = batch["input_ids"].to(device)
        attention_mask = batch["attention_mask"].to(device)
        e = batch["empathy"].to(device)
        a = batch["assertiveness"].to(device)
        t = batch["tone"].to(device)
        logits_e, logits_a, logits_t = model(input_ids, attention_mask)
        # Perda total = soma das perdas dos três alvos (classificação multiclasse cada um)
        loss = crit_e(logits_e, e) + crit_a(logits_a, a) + crit_t(logits_t, t)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        scheduler.step()
        total_loss += loss.item()
    return total_loss / len(loader)


# =============================================================================
# FASE 5: AVALIAÇÃO NO CONJUNTO DE TESTE (sem gradiente)
# =============================================================================

@torch.no_grad()
def evaluate(model, loader, device):
    """
    Avalia o modelo no loader (tipicamente teste): modo eval, sem calcular gradientes.
    Para cada batch obtém os logits dos três alvos e usa argmax para a classe predita.
    Concatena todos os rótulos verdadeiros e preditos (por alvo) e devolve arrays numpy.
    """
    model.eval()
    all_empathy_true, all_empathy_pred = [], []
    all_assert_true, all_assert_pred = [], []
    all_tone_true, all_tone_pred = [], []
    for batch in loader:
        input_ids = batch["input_ids"].to(device)
        attention_mask = batch["attention_mask"].to(device)
        logits_e, logits_a, logits_t = model(input_ids, attention_mask)
        all_empathy_true.append(batch["empathy"])
        all_empathy_pred.append(logits_e.argmax(dim=1).cpu())
        all_assert_true.append(batch["assertiveness"])
        all_assert_pred.append(logits_a.argmax(dim=1).cpu())
        all_tone_true.append(batch["tone"])
        all_tone_pred.append(logits_t.argmax(dim=1).cpu())
    y_emp_true = torch.cat(all_empathy_true).numpy()
    y_emp_pred = torch.cat(all_empathy_pred).numpy()
    y_assert_true = torch.cat(all_assert_true).numpy()
    y_assert_pred = torch.cat(all_assert_pred).numpy()
    y_tone_true = torch.cat(all_tone_true).numpy()
    y_tone_pred = torch.cat(all_tone_pred).numpy()
    return (
        (y_emp_true, y_emp_pred),
        (y_assert_true, y_assert_pred),
        (y_tone_true, y_tone_pred),
    )


# =============================================================================
# FASE 6: CÁLCULO DAS MÉTRICAS POR ALVO
# =============================================================================

def _ordinal_positions(
    y: np.ndarray, class_names: list[str], ordinal_order: list[str]
) -> np.ndarray:
    """Mapeia índices do LabelEncoder para posições 0..K-1 segundo a ordem ordinal."""
    name_to_pos = {n: i for i, n in enumerate(ordinal_order)}
    return np.array([name_to_pos[class_names[int(i)]] for i in y], dtype=int)


def _weighted_ordinal_kappas(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    class_names: list[str],
    ordinal_order: list[str],
) -> tuple[Optional[float], Optional[float]]:
    """
    Kappa de Cohen com pesos linear e quadrático (Fleiss & Cohen, 1973).
    Penaliza confusões entre classes mais distantes na escala ordinal.
    Requer que todas as classes do encoder estejam em ordinal_order.
    """
    if not set(class_names).issubset(set(ordinal_order)):
        return None, None
    K = len(ordinal_order)
    labels = list(range(K))
    try:
        yt = _ordinal_positions(y_true, class_names, ordinal_order)
        yp = _ordinal_positions(y_pred, class_names, ordinal_order)
        k_lin = cohen_kappa_score(yt, yp, labels=labels, weights="linear")
        k_quad = cohen_kappa_score(yt, yp, labels=labels, weights="quadratic")
    except (ValueError, KeyError):
        return None, None

    def _clean(x: Optional[float]) -> Optional[float]:
        if x is None:
            return None
        if isinstance(x, float) and np.isnan(x):
            return None
        return float(x)

    return _clean(k_lin), _clean(k_quad)


def _confusion_row_normalized(cm: np.ndarray) -> list[list[float]]:
    """Cada linha soma 1 (ou 0 se linha vazia): proporção por classe verdadeira."""
    cm = cm.astype(float)
    rs = cm.sum(axis=1, keepdims=True)
    out = np.zeros_like(cm)
    np.divide(cm, rs, out=out, where=rs != 0)
    return out.tolist()


def compute_metrics(
    y_true,
    y_pred,
    name,
    label_encoder,
    average="weighted",
    ordinal_order: Optional[list[str]] = None,
):
    """
    Métricas por alvo: acurácia; F1 weighted/macro/micro; P/R weighted e macro;
    acurácia balanceada; MCC; kappa de Cohen; kappa ordinal (linear/quadrático)
    se ordinal_order for informado; relatório; matriz bruta e por linha normalizada.
    """
    class_names = label_encoder.classes_.tolist()
    n_classes = len(class_names)
    labels_idx = np.arange(n_classes, dtype=int)
    y_true = np.asarray(y_true)
    y_pred = np.asarray(y_pred)
    acc = accuracy_score(y_true, y_pred)
    bal_acc = balanced_accuracy_score(y_true, y_pred)
    f1 = f1_score(y_true, y_pred, average=average, zero_division=0)
    f1_macro = f1_score(y_true, y_pred, average="macro", zero_division=0)
    f1_micro = f1_score(y_true, y_pred, average="micro", zero_division=0)
    prec = precision_score(y_true, y_pred, average=average, zero_division=0)
    rec = recall_score(y_true, y_pred, average=average, zero_division=0)
    prec_macro = precision_score(y_true, y_pred, average="macro", zero_division=0)
    rec_macro = recall_score(y_true, y_pred, average="macro", zero_division=0)
    mcc_raw = matthews_corrcoef(y_true, y_pred)
    mcc = float(mcc_raw) if not np.isnan(mcc_raw) else None
    kappa_raw = cohen_kappa_score(y_true, y_pred)
    kappa = float(kappa_raw) if not np.isnan(kappa_raw) else None
    kappa_ord_lin: Optional[float] = None
    kappa_ord_quad: Optional[float] = None
    if ordinal_order is not None:
        kappa_ord_lin, kappa_ord_quad = _weighted_ordinal_kappas(
            y_true, y_pred, class_names, ordinal_order
        )
    report = classification_report(
        y_true,
        y_pred,
        labels=labels_idx,
        target_names=class_names,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=labels_idx)
    cm_row_norm = _confusion_row_normalized(cm)
    pred_classes = label_encoder.inverse_transform(y_pred)
    return {
        "target": name,
        "accuracy": float(acc),
        "balanced_accuracy": float(bal_acc),
        "f1_weighted": float(f1),
        "f1_macro": float(f1_macro),
        "f1_micro": float(f1_micro),
        "precision_weighted": float(prec),
        "recall_weighted": float(rec),
        "precision_macro": float(prec_macro),
        "recall_macro": float(rec_macro),
        "matthews_corrcoef": mcc,
        "cohen_kappa": kappa,
        "cohen_kappa_ordinal_linear": kappa_ord_lin,
        "cohen_kappa_ordinal_quadratic": kappa_ord_quad,
        "classification_report": report,
        "confusion_matrix": cm.tolist(),
        "confusion_matrix_row_normalized": cm_row_norm,
        "predicted_classes": pred_classes.tolist(),
    }


# =============================================================================
# FASE 7: PIPELINE PRINCIPAL (main)
# =============================================================================

def main():
    # --- 7.1 Carregar e limpar dados ---
    print("Loading data...")
    dataset_path, dataset_source = resolve_dataset_path()
    print(f"  Dataset ({dataset_source}): {dataset_path}")
    dataset_sha256 = sha256_file(dataset_path)
    df = load_and_clean_data(dataset_path)
    df["_row_id"] = np.arange(len(df), dtype=int)
    print(f"Rows after cleanup: {len(df)}")

    # --- 7.2 Codificar rótulos (texto -> ID numérico) por alvo ---
    le_emp = LabelEncoder()
    le_assert = LabelEncoder()
    le_tone = LabelEncoder()
    df["empathy_id"] = le_emp.fit_transform(df["empathy"])
    df["assertiveness_id"] = le_assert.fit_transform(df["assertiveness"])
    df["tone_id"] = le_tone.fit_transform(df["tone"])

    # --- 7.3 Divisão 80% treino / 20% teste, estratificada por 'tone' (mantém proporção das classes) ---
    try:
        train_df, test_df = train_test_split(
            df, test_size=TEST_SIZE, stratify=df["tone"], random_state=RANDOM_STATE
        )
    except ValueError as e:
        raise ValueError(
            "Split estratificado por 'tone' falhou (classes com poucos exemplos?). "
            "Aumente o dataset ou use stratify=None / outra coluna."
        ) from e
    train_row_ids = train_df["_row_id"].astype(int).tolist()
    test_row_ids = test_df["_row_id"].astype(int).tolist()

    # --- 7.4 Carregar tokenizer e modelo BERTimbau (GPU se disponível) ---
    print("Loading BERTimbau tokenizer and model...")
    tokenizer = AutoTokenizer.from_pretrained(BERTIMBAU_MODEL)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = BERTimbauMultiHead(
        BERTIMBAU_MODEL,
        n_empathy=len(le_emp.classes_),
        n_assert=len(le_assert.classes_),
        n_tone=len(le_tone.classes_),
    ).to(device)

    # --- 7.5 Criar datasets e DataLoaders (treino com shuffle, teste sem) ---
    train_ds = MultiLabelDataset(
        train_df["frase"].tolist(),
        train_df["empathy_id"].tolist(),
        train_df["assertiveness_id"].tolist(),
        train_df["tone_id"].tolist(),
        tokenizer,
        MAX_LENGTH,
    )
    test_ds = MultiLabelDataset(
        test_df["frase"].tolist(),
        test_df["empathy_id"].tolist(),
        test_df["assertiveness_id"].tolist(),
        test_df["tone_id"].tolist(),
        tokenizer,
        MAX_LENGTH,
    )
    train_loader = torch.utils.data.DataLoader(
        train_ds, batch_size=BATCH_SIZE, shuffle=True
    )
    test_loader = torch.utils.data.DataLoader(
        test_ds, batch_size=BATCH_SIZE, shuffle=False
    )

    # --- 7.6 Optimizer (AdamW), agendador de LR com warmup e critério (CrossEntropy) ---
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE)
    total_steps = len(train_loader) * EPOCHS
    scheduler = get_linear_schedule_with_warmup(
        optimizer, num_warmup_steps=int(WARMUP_RATIO * total_steps), num_training_steps=total_steps
    )
    no_w = (os.environ.get("BERTIMBAU_NO_CLASS_WEIGHTS") or "").strip().lower()
    use_class_weights = no_w not in ("1", "true", "yes", "on")
    if use_class_weights:
        w_e = balanced_class_weights_tensor(
            train_df["empathy_id"].values, len(le_emp.classes_)
        ).to(device)
        w_a = balanced_class_weights_tensor(
            train_df["assertiveness_id"].values, len(le_assert.classes_)
        ).to(device)
        w_t = balanced_class_weights_tensor(
            train_df["tone_id"].values, len(le_tone.classes_)
        ).to(device)
        crit_e = torch.nn.CrossEntropyLoss(weight=w_e)
        crit_a = torch.nn.CrossEntropyLoss(weight=w_a)
        crit_t = torch.nn.CrossEntropyLoss(weight=w_t)
        print("  CrossEntropy: class weights ON (balanced on train set; see manifest training.class_weights)")
    else:
        crit_e = torch.nn.CrossEntropyLoss()
        crit_a = torch.nn.CrossEntropyLoss()
        crit_t = torch.nn.CrossEntropyLoss()
        print("  CrossEntropy: class weights OFF (BERTIMBAU_NO_CLASS_WEIGHTS set)")

    def _weights_by_label(le, w_tensor: torch.Tensor) -> dict[str, float]:
        w_cpu = w_tensor.detach().cpu()
        return {str(le.classes_[i]): float(w_cpu[i].item()) for i in range(len(le.classes_))}

    training_manifest: dict = {
        "class_weights": {
            "enabled": use_class_weights,
            "mode": "balanced_mean_normalized",
            "empathy": _weights_by_label(le_emp, w_e) if use_class_weights else None,
            "assertiveness": _weights_by_label(le_assert, w_a) if use_class_weights else None,
            "tone": _weights_by_label(le_tone, w_t) if use_class_weights else None,
        }
    }

    # --- 7.7 Loop de treino: EPOCHS épocas, imprimindo perda por época ---
    print(f"Training for {EPOCHS} epochs...")
    train_losses: list[float] = []
    for epoch in range(EPOCHS):
        loss = train_epoch(
            model, train_loader, device, optimizer, scheduler, crit_e, crit_a, crit_t
        )
        train_losses.append(float(loss))
        print(f"  Epoch {epoch + 1}/{EPOCHS} — train loss: {loss:.4f}")

    # --- 7.8 Avaliar no conjunto de teste (20% holdout) ---
    print("Evaluating on test set (20%)...")
    (emp_true, emp_pred), (assert_true, assert_pred), (tone_true, tone_pred) = evaluate(
        model, test_loader, device
    )

    # --- 7.9 Calcular métricas por alvo (kappa ordinal só em empatia/assertividade) ---
    results = {}
    for (y_true, y_pred), name, le, ord_spec in [
        ((emp_true, emp_pred), "empathy", le_emp, ORDINAL_EMPATHY_ASSERT),
        ((assert_true, assert_pred), "assertiveness", le_assert, ORDINAL_EMPATHY_ASSERT),
        ((tone_true, tone_pred), "tone", le_tone, None),
    ]:
        results[name] = compute_metrics(
            y_true, y_pred, name, le, ordinal_order=ord_spec
        )

    def _fmt_opt(x: Optional[float], nd: int = 4) -> str:
        return f"{x:.{nd}f}" if x is not None else "n/a"

    # --- 7.10 Resumo no console e salvamento das métricas em JSON ---
    print("\n" + "=" * 60)
    print("METRICS (test set, 20% holdout)")
    print("=" * 60)
    for name, m in results.items():
        print(f"\n--- {name.upper()} ---")
        print(f"  Accuracy:            {m['accuracy']:.4f}")
        print(f"  Balanced accuracy:   {m['balanced_accuracy']:.4f}")
        print(f"  MCC:                 {_fmt_opt(m['matthews_corrcoef'])}")
        print(f"  F1 (weighted):       {m['f1_weighted']:.4f}")
        print(f"  F1 (macro):          {m['f1_macro']:.4f}")
        print(f"  F1 (micro):          {m['f1_micro']:.4f}")
        print(f"  Precision (w / mac): {m['precision_weighted']:.4f} / {m['precision_macro']:.4f}")
        print(f"  Recall (w / mac):    {m['recall_weighted']:.4f} / {m['recall_macro']:.4f}")
        print(f"  Cohen's kappa:       {_fmt_opt(m['cohen_kappa'])}")
        print("  Kappa ordinal (lin):  " + _fmt_opt(m["cohen_kappa_ordinal_linear"]))
        print(
            "  Kappa ordinal (quad): "
            + _fmt_opt(m["cohen_kappa_ordinal_quadratic"])
        )
        print(f"  Predicted classes: {m['predicted_classes']}")
        print("  Classification report:")
        print(m["classification_report"])
        print("  Confusion matrix (counts):")
        print(np.array(m["confusion_matrix"]))
        print("  Confusion matrix (row-normalized):")
        print(np.array(m["confusion_matrix_row_normalized"]))

    # Métricas agregadas (gravadas em classification_runs/<run_id>/metrics.json)
    save_results = {
        k: {
            "accuracy": v["accuracy"],
            "balanced_accuracy": v["balanced_accuracy"],
            "matthews_corrcoef": v["matthews_corrcoef"],
            "f1_weighted": v["f1_weighted"],
            "f1_macro": v["f1_macro"],
            "f1_micro": v["f1_micro"],
            "precision_weighted": v["precision_weighted"],
            "recall_weighted": v["recall_weighted"],
            "precision_macro": v["precision_macro"],
            "recall_macro": v["recall_macro"],
            "cohen_kappa": v["cohen_kappa"],
            "cohen_kappa_ordinal_linear": v["cohen_kappa_ordinal_linear"],
            "cohen_kappa_ordinal_quadratic": v["cohen_kappa_ordinal_quadratic"],
            "predicted_classes": v["predicted_classes"],
            "classification_report": v["classification_report"],
            "confusion_matrix": v["confusion_matrix"],
            "confusion_matrix_row_normalized": v["confusion_matrix_row_normalized"],
        }
        for k, v in results.items()
    }

    # --- 7.11 Artefatos versionados (reprodutibilidade: seed, split, hash, predições) ---
    OUTPUT_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_dir = None
    for _ in range(5):
        run_id = new_run_id()
        candidate = OUTPUT_RUNS_DIR / run_id
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            run_dir = candidate
            break
        except FileExistsError:
            continue
    if run_dir is None:
        raise OSError("Não foi possível criar pasta de rodada única em classification_runs/.")

    def label_counts(series):
        return series.value_counts().to_dict()

    manifest = {
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "script": Path(__file__).name,
        "dataset": {
            "path": str(dataset_path.name),
            "path_resolved": str(dataset_path.resolve()),
            "source": dataset_source,
            "sha256": dataset_sha256,
            "n_rows": len(df),
        },
        "reproducibility": {
            "random_state": RANDOM_STATE,
            "test_size": TEST_SIZE,
            "stratify_column": "tone",
            "train_n": int(len(train_df)),
            "test_n": int(len(test_df)),
            "train_row_ids": train_row_ids,
            "test_row_ids": test_row_ids,
            "ordinal_kappa_baixo_medio_alto": {
                "empathy": ORDINAL_EMPATHY_ASSERT,
                "assertiveness": ORDINAL_EMPATHY_ASSERT,
                "tone": None,
            },
        },
        "label_distribution_full": {
            "empathy": {str(k): int(v) for k, v in label_counts(df["empathy"]).items()},
            "assertiveness": {
                str(k): int(v) for k, v in label_counts(df["assertiveness"]).items()
            },
            "tone": {str(k): int(v) for k, v in label_counts(df["tone"]).items()},
        },
        "hyperparameters": {
            "epochs": EPOCHS,
            "batch_size": BATCH_SIZE,
            "max_length": MAX_LENGTH,
            "learning_rate": LEARNING_RATE,
            "warmup_ratio": WARMUP_RATIO,
            "bert_model": BERTIMBAU_MODEL,
        },
        "training": training_manifest,
        "train_loss_per_epoch": train_losses,
        "git_commit": get_git_commit(SCRIPT_DIR.parent),
    }
    with open(run_dir / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    split_only = {
        "random_state": RANDOM_STATE,
        "test_size": TEST_SIZE,
        "stratify": "tone",
        "train_row_ids": train_row_ids,
        "test_row_ids": test_row_ids,
    }
    with open(run_dir / "split.json", "w", encoding="utf-8") as f:
        json.dump(split_only, f, ensure_ascii=False, indent=2)

    metrics_payload = {
        "run_id": run_id,
        "metrics_schema": "v2_extended",
        "targets": save_results,
    }
    with open(run_dir / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics_payload, f, ensure_ascii=False, indent=2)

    # Predições no holdout (ordem = test_loader com shuffle=False)
    emp_p = le_emp.inverse_transform(emp_pred)
    ass_p = le_assert.inverse_transform(assert_pred)
    ton_p = le_tone.inverse_transform(tone_pred)
    pred_rows = []
    for i in range(len(test_df)):
        pred_rows.append(
            {
                "row_id": int(test_df["_row_id"].iloc[i]),
                "frase": test_df["frase"].iloc[i],
                "empathy_gold": test_df["empathy"].iloc[i],
                "empathy_pred": emp_p[i],
                "assertiveness_gold": test_df["assertiveness"].iloc[i],
                "assertiveness_pred": ass_p[i],
                "tone_gold": test_df["tone"].iloc[i],
                "tone_pred": ton_p[i],
            }
        )
    pred_df = pd.DataFrame(pred_rows)
    pred_path = run_dir / "predictions_test.csv"
    pred_df.to_csv(pred_path, index=False, encoding="utf-8")

    latest_path = OUTPUT_RUNS_DIR / "LATEST_RUN.txt"
    with open(latest_path, "w", encoding="utf-8") as f:
        f.write(f"{run_id}\n{run_dir.resolve()}\n")

    print(f"\nVersioned run written to: {run_dir}")
    print(f"  manifest.json, split.json, metrics.json, predictions_test.csv")
    print(f"Latest run pointer: {latest_path}")

    return results


if __name__ == "__main__":
    main()
