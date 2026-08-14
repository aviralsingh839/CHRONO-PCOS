"""Train a clinical PCOS risk baseline model from a public PCOS CSV.

Usage:
    python scripts/train_pcos_risk_model.py --csv data/public/PCOS_data.csv --out models/pcos_risk_model.joblib

The model is trained only on columns available in the downloaded public dataset.
It is used for feature-importance education and optional calibration. The live
risk engine remains a separate physiological hybrid model because live Arduino
features are not identical to clinical PCOS dataset fields.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier, VotingClassifier
from sklearn.calibration import CalibratedClassifierCV


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip().replace("\n", " ").replace("  ", " ") for c in df.columns]
    return df


def find_target(df: pd.DataFrame) -> str:
    candidates = [c for c in df.columns if "pcos" in c.lower() and ("y" in c.lower() or "n" in c.lower() or c.lower().strip() == "pcos")]
    if candidates:
        return candidates[0]
    for c in df.columns:
        vals = set(pd.Series(df[c]).dropna().unique())
        if vals.issubset({0, 1, "0", "1", "Y", "N", "Yes", "No"}) and "pcos" in c.lower():
            return c
    raise SystemExit("Could not find PCOS target column. Rename target to 'PCOS (Y/N)'.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", default="models/pcos_risk_model.joblib")
    args = ap.parse_args()

    df = normalize_columns(pd.read_csv(args.csv))
    target = find_target(df)
    y = df[target].replace({"Y": 1, "N": 0, "Yes": 1, "No": 0}).astype(int)
    X = df.drop(columns=[target])
    # Drop obvious identifiers.
    X = X.drop(columns=[c for c in X.columns if "sl." in c.lower() or "file" in c.lower() or "patient" in c.lower()], errors="ignore")
    for c in X.columns:
        X[c] = pd.to_numeric(X[c], errors="coerce")
    numeric_features = list(X.columns)

    pre = ColumnTransformer([
        ("num", Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]), numeric_features)
    ])
    logreg = Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=2000, class_weight="balanced"))])
    rf = Pipeline([("pre", pre), ("clf", RandomForestClassifier(n_estimators=400, min_samples_leaf=3, class_weight="balanced_subsample", random_state=42))])
    vote = VotingClassifier([("logreg", logreg), ("rf", rf)], voting="soft", weights=[0.55, 0.45])
    calibrated = CalibratedClassifierCV(vote, method="isotonic", cv=3)

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    proba = cross_val_predict(calibrated, X, y, cv=cv, method="predict_proba")[:, 1]
    print("CV ROC-AUC:", roc_auc_score(y, proba))
    print(classification_report(y, proba >= 0.5))

    calibrated.fit(X, y)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": calibrated, "feature_names": numeric_features, "target": target}, args.out)
    print("Saved", args.out)


if __name__ == "__main__":
    main()
