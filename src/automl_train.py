# src/automl_train.py

import pandas as pd
from pathlib import Path

from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier

import joblib

DATA_PATH = Path("data/automl_dataset.csv")
MODEL_PATH = Path("models/automl_model.pkl")


def load_dataset():
    print(f"[TRAIN] Cargando dataset desde {DATA_PATH}...")
    df = pd.read_csv(DATA_PATH)
    print(f"[TRAIN] Dataset shape={df.shape}")

    # Distribución del target
    if "target_up" not in df.columns:
        raise ValueError("[TRAIN] No existe la columna 'target_up' en el dataset")

    dist = df["target_up"].value_counts(normalize=True).to_dict()
    print(f"[TRAIN] Distribución target_up (proporción): {dist}")

    drop_cols = [
        "open_time",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "future_close",
        "target_up",
        "symbol",
    ]

    feature_cols = [c for c in df.columns if c not in drop_cols]
    print(f"[TRAIN] Nº de features: {len(feature_cols)} -> {feature_cols}")

    X = df[feature_cols].values
    y = df["target_up"].values

    return X, y, feature_cols


def train_automl():
    X, y, feature_cols = load_dataset()

    X_train, X_val, y_train, y_val = train_test_split(
        X,
        y,
        test_size=0.2,
        shuffle=True,
        random_state=42,
        stratify=y,
    )

    # 🔧 Ajuste: logreg sin paralelismo raro en Windows (n_jobs=1)
    models = {
        "logreg": LogisticRegression(
            max_iter=500,
            n_jobs=1,
            solver="lbfgs",
        ),
        "rf": RandomForestClassifier(
            n_estimators=300,
            max_depth=6,
            random_state=42,
        ),
        "gb": GradientBoostingClassifier(random_state=42),
    }

    best_name = None
    best_model = None
    best_auc = -1.0

    for name, model in models.items():
        print(f"[TRAIN] Entrenando modelo: {name}...")
        model.fit(X_train, y_train)
        proba = model.predict_proba(X_val)[:, 1]
        auc = roc_auc_score(y_val, proba)
        print(f"[TRAIN] {name} AUC = {auc:.4f}")

        if auc > best_auc:
            best_auc = auc
            best_name = name
            best_model = model

    print(f"[TRAIN] Mejor modelo: {best_name} con AUC={best_auc:.4f}")

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "model_name": best_name,
        "model": best_model,
        "feature_cols": feature_cols,
    }

    joblib.dump(payload, MODEL_PATH)
    print(f"[TRAIN] Guardado en: {MODEL_PATH}")


if __name__ == "__main__":
    train_automl()
