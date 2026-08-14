"""Metabolic risk estimators using manual glucose and physiology."""
from __future__ import annotations

from src.config import UserProfile
from src.data_models import FeatureVector
from src.utils.math_utils import clamp, sigmoid


class MetabolicEstimator:
    def glucose_risk(self, profile: UserProfile) -> float:
        g = profile.glucose_mg_dl
        if g is None:
            return 0.0
        ctx = (profile.glucose_context or "unknown").lower()
        if "fast" in ctx:
            return float(clamp(100.0 * sigmoid((g - 100.0) / 12.0), 0.0, 100.0))
        if "2" in ctx or "post" in ctx:
            return float(clamp(100.0 * sigmoid((g - 140.0) / 20.0), 0.0, 100.0))
        # Random values are harder to interpret.
        return float(clamp(100.0 * sigmoid((g - 160.0) / 30.0), 0.0, 100.0))

    def estimate(self, fv: FeatureVector, profile: UserProfile) -> dict[str, float]:
        glucose_risk = self.glucose_risk(profile)
        bmi = profile.bmi_effective() if profile.bmi_effective() is not None else 23.0
        bmi_risk = clamp((bmi - 22.0) / 10.0 * 100.0, 0.0, 100.0)
        waist_cm = profile.waist_cm
        if waist_cm is not None and waist_cm > 0:
            # Waist circumference adds modest independent metabolic risk.
            bmi_risk = clamp(bmi_risk + max(0.0, (waist_cm - 80.0) / 80.0 * 15.0), 0.0, 100.0)
        sleep_risk = clamp(100.0 - fv.sleep_probability, 0.0, 100.0) if fv.sleep_status != "unknown" else 50.0
        stress = fv.chronic_stress or fv.stress_index
        crd = fv.circadian_disruption
        activity_score = fv.activity_level

        ir = 100.0 * sigmoid(
            -2.0
            + 0.025 * ((profile.glucose_mg_dl or 90.0) - 90.0)
            + 0.045 * (bmi - 23.0)
            + 0.008 * sleep_risk
            + 0.007 * stress
            + 0.005 * crd
            - 0.006 * activity_score
        )
        metsyn = 0.35 * glucose_risk + 0.25 * bmi_risk + 0.15 * (100.0 - activity_score) + 0.15 * sleep_risk + 0.10 * stress
        temp_elev = max(0.0, (fv.skin_temp_c or 32.5) - 33.5) * 25.0
        inflammation = 100.0 * sigmoid(
            -1.5
            + 0.004 * ((fv.hr_bpm or 72.0) - 72.0)
            + 0.004 * temp_elev
            + 0.004 * sleep_risk
            + 0.004 * glucose_risk
            + 0.003 * stress
        )
        return {
            "glucose_risk": float(clamp(glucose_risk, 0.0, 100.0)),
            "insulin_resistance_probability": float(clamp(ir, 0.0, 100.0)),
            "metabolic_syndrome_proxy": float(clamp(metsyn, 0.0, 100.0)),
            "inflammation_score": float(clamp(inflammation, 0.0, 100.0)),
        }
