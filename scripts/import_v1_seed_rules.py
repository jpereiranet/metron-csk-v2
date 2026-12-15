"""Import v1 RUL/DIA/STD entities into v2 staging drafts (milestone M5).

Reads the frozen legacy ``metron-csk`` (v1) repository read-only and emits
schema-valid v2 ``draft`` entities in ``staging/m5_seed_drafts.json`` plus an
import report in ``staging/m5_seed_import_report.json``.

Legacy free-string predicates and copy-pasted diagnostic causes are upgraded to
closed-vocabulary JSON ASTs and distinct discriminating checks/causes.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from metron_csk.i18n.templates import text_sha256

DEFAULT_V1_ROOT = Path(r"c:\Users\jose\PycharmProjects\GITHUB\metron-csk")
DEFAULT_OUT_DRAFTS = Path("staging/m5_seed_drafts.json")
DEFAULT_OUT_REPORT = Path("staging/m5_seed_import_report.json")

_GLOSSARY_VERSION = "1.0.0"

# Typed JSON AST upgrades for v1 RUL-000001..008 (closed vocabulary + closed operators)
_RULE_TYPED_DEFS: dict[str, dict[str, Any]] = {
    "RUL-000001": {
        "scope": "safety",
        "predicate": {"op": "eq", "var": "saturated", "value": False},
        "on_true": "allow_white_preserving_ccm",
        "on_false": "exclude_white_preserving_ccm_and_warn",
        "on_unknown": "block",
        "severity": "warn",
        "message_key": "rule.white_patch_saturation_guard",
        "message_template": (
            "White-preserving CCM is excluded because patch saturation was detected "
            "(saturated={saturated})."
        ),
        "message_es": (
            "Se excluye el ajuste white_preserving_ccm porque se detectó saturación en parches "
            "(saturated={saturated})."
        ),
    },
    "RUL-000002": {
        "scope": "applicability",
        "predicate": {"op": "gt", "var": "gram_condition_number", "value": 1000.0},
        "on_true": "enforce_ridge_regularization_0_01",
        "on_false": "allow_unregularized_ols",
        "on_unknown": "warn",
        "severity": "warn",
        "message_key": "rule.gram_ill_conditioning_ridge",
        "message_template": (
            "Gram matrix is ill-conditioned (cond={gram_condition_number}); "
            "enforce Ridge regularization (lambda >= 0.01)."
        ),
        "message_es": (
            "La matriz de Gram está mal condicionada (cond={gram_condition_number}); "
            "aplicar regularización Ridge (lambda >= 0.01)."
        ),
    },
    "RUL-000003": {
        "scope": "acceptance",
        "predicate": {
            "op": "and",
            "args": [
                {"op": "gt", "var": "cv_delta_e00_mean", "value": 1.5},
                {"op": "lt", "var": "train_delta_e00_mean", "value": 1.0},
            ],
        },
        "on_true": "emit_overfitting_warning_and_reject_strict",
        "on_false": "accept_generalization_gap",
        "on_unknown": "ask",
        "severity": "warn",
        "message_key": "rule.overfitting_cv_train_divergence",
        "message_template": (
            "Grouped-CV mean ΔE00 ({cv_delta_e00_mean}) diverges from training mean ΔE00 "
            "({train_delta_e00_mean}); inspect overfitting."
        ),
        "message_es": (
            "El ΔE00 medio en validación cruzada ({cv_delta_e00_mean}) diverge del de entrenamiento "
            "({train_delta_e00_mean}); revisar sobreajuste."
        ),
    },
    "RUL-000004": {
        "scope": "compliance",
        "predicate": {"op": "lt", "var": "exposure_homogeneity_max_rel_err", "value": 1e-6},
        "on_true": "homogeneity_verified_for_dcp_and_heritage",
        "on_false": "block_dcp_and_heritage_non_homogeneous",
        "on_unknown": "block",
        "severity": "block",
        "message_key": "rule.exposure_homogeneity_gate",
        "message_template": (
            "Exposure homogeneity relative error ({exposure_homogeneity_max_rel_err}) must be "
            "below 1e-6 for DCP and heritage compliance."
        ),
        "message_es": (
            "El error relativo de homogeneidad de exposición ({exposure_homogeneity_max_rel_err}) "
            "debe ser inferior a 1e-6 para DCP y conformidad patrimonial."
        ),
    },
    "RUL-000005": {
        "scope": "safety",
        "predicate": {"op": "ge", "var": "kish_effective_sample_size", "value": 6.0},
        "on_true": "effective_sample_size_sufficient",
        "on_false": "block_weight_collapse",
        "on_unknown": "block",
        "severity": "block",
        "message_key": "rule.kish_neff_weight_collapse_floor",
        "message_template": (
            "Kish effective sample size ({kish_effective_sample_size}) must be at least 6.0 "
            "to prevent weight collapse."
        ),
        "message_es": (
            "El tamaño muestral efectivo de Kish ({kish_effective_sample_size}) debe ser al menos 6.0 "
            "para evitar colapso de pesos."
        ),
    },
    "RUL-000006": {
        "scope": "safety",
        "predicate": {"op": "gt", "var": "jacobian_min_det", "value": 0.0},
        "on_true": "lut_orientation_preserving",
        "on_false": "flag_non_invertible_lut",
        "on_unknown": "block",
        "severity": "error",
        "message_key": "rule.hexahedral_jacobian_folding_check",
        "message_template": (
            "3D LUT minimum Jacobian determinant ({jacobian_min_det}) must be strictly positive "
            "to avoid topological folding."
        ),
        "message_es": (
            "El determinante jacobiano mínimo de la LUT 3D ({jacobian_min_det}) debe ser "
            "estrictamente positivo para evitar plegamiento topológico."
        ),
    },
    "RUL-000007": {
        "scope": "compliance",
        "predicate": {
            "op": "and",
            "args": [
                {"op": "eq", "var": "illuminant_declared", "value": True},
                {"op": "eq", "var": "observer_declared", "value": True},
                {"op": "eq", "var": "xyz_scale_declared", "value": True},
            ],
        },
        "on_true": "cgats_metadata_complete",
        "on_false": "block_silent_inference",
        "on_unknown": "block",
        "severity": "block",
        "message_key": "rule.cgats_metadata_completeness_check",
        "message_template": (
            "CGATS reference must explicitly declare illuminant ({illuminant_declared}), "
            "observer ({observer_declared}), and XYZ scale ({xyz_scale_declared})."
        ),
        "message_es": (
            "La referencia CGATS debe declarar explícitamente iluminante ({illuminant_declared}), "
            "observador ({observer_declared}) y escala XYZ ({xyz_scale_declared})."
        ),
    },
    "RUL-000008": {
        "scope": "safety",
        "predicate": {"op": "le", "var": "dolp_max", "value": 1.0},
        "on_true": "dolp_within_physical_bounds",
        "on_false": "abstain_polarimetric_inversion",
        "on_unknown": "ask",
        "severity": "block",
        "message_key": "rule.multicapture_dolp_physical_bounds",
        "message_template": (
            "Maximum degree of linear polarization (dolp_max={dolp_max}) must not exceed 1.0."
        ),
        "message_es": (
            "El grado máximo de polarización lineal (dolp_max={dolp_max}) no debe superar 1.0."
        ),
    },
}

# Fix v1 copy-pasted competing_causes in DIA-000001..008
_DIA_UPGRADES: dict[str, dict[str, Any]] = {
    "DIA-000001": {
        "symptoms": ["Concentrated ΔE00 errors in dark and semi-gloss patches"],
        "causes": ["generic_cgats_reference_table", "specular_glare_on_dark_patches"],
        "discriminating_checks": [
            "Compare measured dark patch L* against batch-measured CGATS reference vs generic table"
        ],
        "remedies": ["Load batch-specific CGATS reference or inspect capture specular geometry"],
    },
    "DIA-000002": {
        "symptoms": ["Hue or chroma drift across exposure brackets"],
        "causes": ["non_homogeneous_model_selected", "unlinearized_input_data"],
        "discriminating_checks": [
            "Evaluate exposure_homogeneity_max_rel_err across exposure-scaled test vectors"
        ],
        "remedies": ["Switch to a homogeneous linear/matrix model or linearize Stage 01 input"],
    },
    "DIA-000003": {
        "symptoms": ["Spurious spatial shading learned as colorimetric correction"],
        "causes": ["missing_flat_field_correction", "non_uniform_illumination"],
        "discriminating_checks": [
            "Run Stage 05 virtual flat-field uniformity check and inspect uniformity_delta_l_max"
        ],
        "remedies": ["Apply flat-field illumination correction before Stage 07 fitting"],
    },
    "DIA-000004": {
        "symptoms": ["Global matrix skew toward clipped white patch"],
        "causes": ["white_patch_channel_clipping", "overexposed_capture"],
        "discriminating_checks": [
            "Inspect per-channel raw values of brightest patch and check saturated flag"
        ],
        "remedies": ["Exclude white_preserving_ccm and re-capture with lower exposure"],
    },
    "DIA-000005": {
        "symptoms": ["Low training ΔE00 paired with high grouped cross-validation ΔE00"],
        "causes": ["excessive_polynomial_degree", "insufficient_unique_patches"],
        "discriminating_checks": [
            "Compare train_delta_e00_mean vs cv_delta_e00_mean and check gram_condition_number"
        ],
        "remedies": ["Reduce model degree or enable Ridge regularization"],
    },
    "DIA-000006": {
        "symptoms": ["Color reversals or failed round-trip LUT inversion"],
        "causes": ["negative_lut_jacobian_determinant", "overfitted_3d_lut"],
        "discriminating_checks": [
            "Compute minimum 3D LUT Jacobian determinant (jacobian_min_det <= 0)"
        ],
        "remedies": ["Increase smoothness regularization or fall back to monotonic 3x3 + 1D TRC"],
    },
    "DIA-000007": {
        "symptoms": ["Chromatic bias in polarized fusion or DoLP > 1.0"],
        "causes": ["polarizer_spectral_transmittance_shift", "polarimetric_registration_or_clipping"],
        "discriminating_checks": [
            "Inspect dolp_max and compare normal vs parallel/crossed neutral-patch chromaticity"
        ],
        "remedies": ["Abstain polarimetric inversion if dolp_max > 1.0 or calibrate polarizer white"],
    },
    "DIA-000008": {
        "symptoms": ["Color discrepancy between linear validation and ACR/Lightroom rendering"],
        "causes": ["nonlinear_profile_tone_curve", "default_black_render_offset"],
        "discriminating_checks": [
            "Compare linear Stage 08 evaluation against Stage 08b tone-curve rendered target"
        ],
        "remedies": ["Inspect ProfileToneCurve and DefaultBlackRender tags in DCP export"],
    },
}


def _translation_row(
    entity_id: str,
    version: str,
    field: str,
    text_es: str,
    text_en: str,
) -> dict[str, Any]:
    return {
        "entity_id": entity_id,
        "version": version,
        "field": field,
        "lang": "es",
        "text": text_es,
        "translated_from_sha": text_sha256(text_en),
        "method": "machine_draft",
        "reviewer": None,
        "reviewed_at": None,
        "glossary_version": _GLOSSARY_VERSION,
    }


def _exposure_map(v1_exposure: str | None) -> str:
    if v1_exposure == "server_side_eval_only":
        return "eval_only"
    if v1_exposure == "decision_and_citations_only":
        return "decision_only"
    return "bounded"


def import_v1_seeds(v1_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read v1 RUL/DIA/STD entities read-only and convert camera_calibration seeds to v2 drafts."""
    entities_root = v1_root / "registry" / "entities"
    entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []
    imported: list[str] = []
    skipped: list[dict[str, str]] = []

    for kind_dir in ("RUL", "DIA", "STD"):
        for yaml_path in sorted((entities_root / kind_dir).glob("*/1.0.0.yaml")):
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            eid = str(raw["id"])
            app_ids = [str(b["app_id"]) for b in raw.get("application_bindings", [])]
            if "camera_calibration" not in app_ids:
                skipped.append({"entity_id": eid, "reason": "non_camera_calibration_m9"})
                continue

            version = str(raw.get("version", "1.0.0"))
            label_en = str(raw["labels"]["en"])
            label_es = str(raw["labels"]["es"])
            summary_en = str(raw["summary"]["en"])
            summary_es = str(raw["summary"]["es"])

            v2_kind = {
                "rule": "rule",
                "diagnostic_hypothesis": "diagnostic",
                "compliance_pack": "standard",
            }[str(raw["kind"])]

            body: dict[str, Any]
            if v2_kind == "rule":
                rdef = _RULE_TYPED_DEFS[eid]
                body = {
                    "scope": rdef["scope"],
                    "predicate": rdef["predicate"],
                    "on_true": rdef["on_true"],
                    "on_false": rdef["on_false"],
                    "on_unknown": rdef["on_unknown"],
                    "severity": rdef["severity"],
                    "message_key": rdef["message_key"],
                    "message_template": rdef["message_template"],
                    "std_entity": None,
                    "grounds": [],
                }
                translations.append(
                    _translation_row(
                        eid, version, "message_template", rdef["message_es"], rdef["message_template"]
                    )
                )
            elif v2_kind == "diagnostic":
                body = dict(_DIA_UPGRADES[eid])
            else:
                details = raw.get("details", {})
                body = {
                    "authority_body": details.get("authority_body", ""),
                    "edition_year": details.get("edition_year"),
                    "quality_tiers": details.get("quality_tiers", []),
                    "applicability_conditions": details.get("applicability_conditions", []),
                    "rule_bindings": details.get("rule_bindings", []),
                    "non_equivalence_warnings": details.get("non_equivalence_warnings", []),
                }

            ent: dict[str, Any] = {
                "entity_id": eid,
                "kind": v2_kind,
                "slug": str(raw["slug"]),
                "version": version,
                "canonical_lang": "en",
                "status": "draft",
                "visibility": str(raw.get("visibility", "licensed")),
                "exposure": _exposure_map(raw.get("commercial", {}).get("kaas_exposure")),
                "app_ids": ["camera_calibration"],
                "product_modules": list(raw.get("commercial", {}).get("product_modules", ["core_science"])),
                "domains": list(raw.get("scientific_domains", ["colorimetry"])),
                "label": label_en,
                "summary": summary_en,
                "body": body,
                "review": {"verification_level": "pending_visual_check"},
                "ip_clearance": str(
                    raw.get("commercial", {}).get("ip_clearance", "proprietary_formalization")
                ),
            }
            entities.append(ent)
            translations.append(_translation_row(eid, version, "label", label_es, label_en))
            translations.append(_translation_row(eid, version, "summary", summary_es, summary_en))
            imported.append(eid)

    bundle = {
        "release_id": "m5-seed-drafts",
        "channel": "staging",
        "required_user_langs": ["es"],
        "entities": entities,
        "translations": translations,
    }
    report = {
        "v1_root": str(v1_root),
        "imported_count": len(imported),
        "imported_ids": imported,
        "skipped_count": len(skipped),
        "skipped": skipped,
    }
    return bundle, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python scripts/import_v1_seed_rules.py",
        description="Import v1 RUL/DIA/STD seed entities into staging/.",
    )
    parser.add_argument("--v1-root", type=Path, default=DEFAULT_V1_ROOT)
    parser.add_argument("--out-drafts", type=Path, default=DEFAULT_OUT_DRAFTS)
    parser.add_argument("--out-report", type=Path, default=DEFAULT_OUT_REPORT)
    args = parser.parse_args(argv)

    bundle, report = import_v1_seeds(args.v1_root)
    args.out_drafts.parent.mkdir(parents=True, exist_ok=True)
    args.out_drafts.write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    args.out_report.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"Imported {report['imported_count']} entities to {args.out_drafts} "
        f"(skipped {report['skipped_count']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
