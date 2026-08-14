"""Explainable PCOD/PCOS risk engine.

This is a calibrated educational risk score, not a diagnostic model. It fuses
sleep, stress, circadian, metabolic, glucose, activity, temperature and hormone
estimates into one transparent risk percentage.
"""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np

from src.config import RISK_HIGH, RISK_LOW, RISK_MEDIUM
from src.data_models import FeatureVector, HormoneEstimate, RiskResult
from src.utils.math_utils import clamp, rescale_0_100, sigmoid


class RiskEngine:
    def hormone_risk(self, hormones: Dict[str, HormoneEstimate], phase: str = "unknown") -> Tuple[float, Dict[str, float]]:
        def get(name: str, default: float) -> float:
            h = hormones.get(name)
            return h.value if h else default

        insulin_idx = rescale_0_100(get("Insulin", 8.0), 8.0, 25.0)
        testosterone_idx = rescale_0_100(get("Testosterone", 32.0), 35.0, 80.0)
        lh = get("LH", 6.0)
        fsh = max(get("FSH", 6.0), 0.1)
        lh_fsh_idx = rescale_0_100(lh / fsh, 1.2, 2.5)
        progesterone = get("Progesterone", 2.0)
        if phase == "luteal":
            low_prog_idx = clamp((8.0 - progesterone) / 8.0 * 100.0, 0.0, 100.0)
        else:
            low_prog_idx = clamp((2.0 - progesterone) / 2.0 * 50.0, 0.0, 60.0)
        cortisol_idx = rescale_0_100(get("Cortisol", 10.0), 15.0, 28.0)
        amh_idx = rescale_0_100(get("AMH", 4.0), 5.0, 10.0)
        estrogen_irreg_idx = 30.0  # weak/unobserved unless cycle data improves it.

        components = {
            "Insulin tendency": insulin_idx,
            "Testosterone tendency": testosterone_idx,
            "LH/FSH tendency": lh_fsh_idx,
            "Low progesterone tendency": low_prog_idx,
            "Cortisol tendency": cortisol_idx,
            "AMH tendency": amh_idx,
            "Estrogen irregularity": estrogen_irreg_idx,
        }
        h = (
            0.25 * insulin_idx
            + 0.20 * testosterone_idx
            + 0.15 * lh_fsh_idx
            + 0.15 * low_prog_idx
            + 0.10 * cortisol_idx
            + 0.10 * amh_idx
            + 0.05 * estrogen_irreg_idx
        )
        return float(clamp(h, 0.0, 100.0)), components

    def domain_scores(self, fv: FeatureVector, hormones: Dict[str, HormoneEstimate], phase: str = "unknown") -> Dict[str, float]:
        hormone_score, _ = self.hormone_risk(hormones, phase=phase)
        sleep_risk = 50.0 if fv.sleep_status == "unknown" else clamp(100.0 - fv.sleep_probability, 0.0, 100.0)
        return {
            "metabolic": clamp(fv.insulin_resistance_probability, 0.0, 100.0),
            "endocrine": hormone_score,
            "sleep": sleep_risk,
            "circadian": clamp(fv.circadian_disruption, 0.0, 100.0),
            "stress_autonomic": clamp(max(fv.stress_index, fv.autonomic_imbalance), 0.0, 100.0),
            "glucose": clamp(fv.glucose_risk, 0.0, 100.0),
            "low_activity": clamp(fv.low_activity_risk, 0.0, 100.0),
            "temperature_rhythm": clamp(fv.temperature_rhythm_disruption, 0.0, 100.0),
            "metabolic_vascular_challenge": clamp(fv.mv_challenge_risk, 0.0, 100.0),
            "voice_vasc_experimental": clamp(fv.voice_vasc_score, 0.0, 100.0),
        }

    def _risk_from_scores(self, d: Dict[str, float]) -> float:
        m = d["metabolic"] / 100.0
        h = d["endocrine"] / 100.0
        s = d["sleep"] / 100.0
        c = d["circadian"] / 100.0
        a = d["stress_autonomic"] / 100.0
        g = d["glucose"] / 100.0
        l = d["low_activity"] / 100.0
        t = d["temperature_rhythm"] / 100.0
        mv = d.get("metabolic_vascular_challenge", 0.0) / 100.0
        vv = d.get("voice_vasc_experimental", 0.0) / 100.0
        z = -2.3 + 1.20 * m + 0.90 * h + 0.65 * s + 0.60 * c + 0.50 * a + 0.45 * g + 0.30 * l + 0.20 * t + 0.35 * (m * h) + 0.35 * mv + 0.12 * vv
        return float(clamp(100.0 * sigmoid(z), 0.0, 100.0))

    def estimate(self, fv: FeatureVector, hormones: Dict[str, HormoneEstimate], phase: str = "unknown") -> RiskResult:
        domains = self.domain_scores(fv, hormones, phase=phase)
        risk = self._risk_from_scores(domains)
        ci_low, ci_high = self._bootstrap_ci(domains, fv, hormones)
        confidence = self._confidence(fv, hormones, ci_low, ci_high)
        category = self.category(risk)
        contributions = self._contributions(domains)
        explanation = self._explanation(risk, category, contributions, confidence)
        return RiskResult(
            risk_percent=risk,
            ci_low=ci_low,
            ci_high=ci_high,
            confidence=confidence,
            category=category,
            domain_scores=domains,
            contributions=contributions,
            explanation=explanation,
            hormone_estimates=hormones,
        )

    def _bootstrap_ci(self, domains: Dict[str, float], fv: FeatureVector, hormones: Dict[str, HormoneEstimate]) -> tuple[float, float]:
        rng = np.random.default_rng(42)
        risks = []
        # Domain uncertainty increases when signal quality/baseline is low.
        q = clamp(fv.signal_quality, 0.0, 1.0)
        sigma = 6.0 + (1.0 - q) * 16.0
        for _ in range(250):
            d = {}
            for k, v in domains.items():
                extra = 8.0 if k == "endocrine" else 0.0
                d[k] = clamp(float(rng.normal(v, sigma + extra)), 0.0, 100.0)
            risks.append(self._risk_from_scores(d))
        return float(np.percentile(risks, 5)), float(np.percentile(risks, 95))

    def _confidence(self, fv: FeatureVector, hormones: Dict[str, HormoneEstimate], ci_low: float, ci_high: float) -> float:
        hormone_conf = np.mean([h.confidence for h in hormones.values()]) / 100.0 if hormones else 0.2
        data_quality = clamp(fv.signal_quality, 0.0, 1.0)
        baseline = clamp(fv.baseline_completeness, 0.0, 1.0)
        ci_width = max(0.0, ci_high - ci_low)
        ci_score = clamp(1.0 - ci_width / 80.0, 0.0, 1.0)
        feature_completeness = np.mean([
            fv.hr_bpm is not None,
            fv.rmssd_ms is not None,
            fv.skin_temp_c is not None,
            fv.gsr_tonic is not None,
            fv.glucose_risk > 0,
        ])
        conf = 100.0 * (0.35 * data_quality + 0.20 * baseline + 0.20 * ci_score + 0.15 * hormone_conf + 0.10 * feature_completeness)
        return float(clamp(conf, 0.0, 100.0))

    def _contributions(self, domains: Dict[str, float]):
        names = {
            "metabolic": "Insulin resistance / metabolic risk",
            "endocrine": "Estimated endocrine pattern",
            "sleep": "Sleep disruption",
            "circadian": "Circadian rhythm disruption",
            "stress_autonomic": "Stress/autonomic imbalance",
            "glucose": "Manual glucose risk",
            "low_activity": "Low activity",
            "temperature_rhythm": "Temperature rhythm disruption",
            "metabolic_vascular_challenge": "Metabolic-vascular challenge response",
            "voice_vasc_experimental": "Experimental VoxVasc voice proxy",
        }
        weights = {
            "metabolic": 1.20,
            "endocrine": 0.90,
            "sleep": 0.65,
            "circadian": 0.60,
            "stress_autonomic": 0.50,
            "glucose": 0.45,
            "low_activity": 0.30,
            "temperature_rhythm": 0.20,
            "metabolic_vascular_challenge": 0.35,
            "voice_vasc_experimental": 0.12,
        }
        raw = [(names[k], weights[k] * domains[k] / 100.0, k) for k in domains]
        raw.sort(key=lambda x: x[1], reverse=True)
        return [(label, float(score * 10.0), key) for label, score, key in raw]

    def _explanation(self, risk: float, category: str, contributions, confidence: float) -> str:
        top = "; ".join(f"{name}" for name, _, _ in contributions[:3])
        return (
            f"Estimated risk is {risk:.1f}% ({category}). Main drivers: {top}. "
            f"Confidence is {confidence:.0f}%; low confidence means collect more baseline/sleep/glucose data. "
            "This is an educational risk estimate, not a diagnosis."
        )

    @staticmethod
    def category(risk: float) -> str:
        if risk < RISK_LOW:
            return "Low estimated risk"
        if risk < RISK_MEDIUM:
            return "Watch / lifestyle monitoring"
        if risk < RISK_HIGH:
            return "Elevated estimated risk"
        return "High estimated risk - consider professional evaluation if symptomatic"
