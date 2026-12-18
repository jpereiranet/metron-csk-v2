"""Curated M5 reference-case release builder and method simulator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.i18n.templates import text_sha256
from metron_csk.logic import (
    SimulatedStep,
    SimulationResult,
    StateVocabulary,
    parse_effect,
    simulate_steps,
)

DEFAULT_MANIFEST_PATH = Path("staging/manifests/camera_calibration.manifest.json")
DEFAULT_VOCAB_PATH = Path("knowledge/vocabularies/camera_calibration.state_vars.yaml")
DEFAULT_OUT_BUNDLE = Path("knowledge/releases/m5_reference_case.json")

_GLOSSARY_VERSION = "1.0.0"
# Entities whose content changed after first publication (published versions are immutable).
_VERSION_OVERRIDES = {"RUL-000001": "1.0.1", "MTH-000001": "1.1.0"}
_REVIEWER = "jose"
_REVIEWED_AT = "2026-12-13T20:00:00Z"


def _human_tr(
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
        "method": "human",
        "reviewer": _REVIEWER,
        "reviewed_at": _REVIEWED_AT,
        "glossary_version": _GLOSSARY_VERSION,
    }


def _verified_review() -> dict[str, Any]:
    return {
        "reviewer": _REVIEWER,
        "reviewed_at": _REVIEWED_AT,
        "verification_level": "verified",
    }


def _claims() -> list[dict[str, Any]]:
    return [
        {
            "claim_id": "CLM-000001",
            "chunk_id": None,
            "claim_kind": "precondition",
            "canonical_lang": "en",
            "statement": "White-preserving CCM constraints distort global chromaticity when the white anchor patch is channel-clipped.",
            "formal": {"var": "saturated", "expected": False},
            "locator": "DNG Specification v1.6 §ColorMatrix / camera_calibration heuristics",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000002",
            "chunk_id": None,
            "claim_kind": "threshold",
            "canonical_lang": "en",
            "statement": "Ill-conditioned polynomial/color Gram matrices (cond > 1000) require Tikhonov/Ridge regularization (lambda >= 0.01).",
            "formal": {"var": "gram_condition_number", "op": "gt", "value": 1000.0},
            "locator": "Hong, Luo & Rhodes (2001), Color Res. Appl. 26(1) §III",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000003",
            "chunk_id": None,
            "claim_kind": "limitation",
            "canonical_lang": "en",
            "statement": "Grouped cross-validation ΔE00 diverging above 1.5 while training ΔE00 < 1.0 indicates small-sample polynomial overfitting.",
            "formal": {"cv_delta_e00_mean_gt": 1.5, "train_delta_e00_mean_lt": 1.0},
            "locator": "ISO 17321-1:2012 §6 / grouped-CV protocol",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000004",
            "chunk_id": None,
            "claim_kind": "convention",
            "canonical_lang": "en",
            "statement": "DNG/DCP forward matrices and heritage archival models require exposure-scale homogeneity within 1e-6 relative error.",
            "formal": {"var": "exposure_homogeneity_max_rel_err", "op": "lt", "value": 1e-6},
            "locator": "Adobe DNG SDK §ForwardMatrix & ISO 19264-1:2021 §7",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000005",
            "chunk_id": None,
            "claim_kind": "threshold",
            "canonical_lang": "en",
            "statement": "Weighted regression requires Kish effective sample size N_eff >= 6.0 to prevent single-patch weight collapse.",
            "formal": {"var": "kish_effective_sample_size", "op": "ge", "value": 6.0},
            "locator": "Kish (1965) Survey Sampling §8.2 / weighted CCM guard",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000006",
            "chunk_id": None,
            "claim_kind": "precondition",
            "canonical_lang": "en",
            "statement": "3D LUT color transforms must maintain strictly positive minimum Jacobian determinant (det > 0) to remain invertible.",
            "formal": {"var": "jacobian_min_det", "op": "gt", "value": 0.0},
            "locator": "ICC.1:2022 §10.8 / hexahedral LUT invertibility",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000007",
            "chunk_id": None,
            "claim_kind": "precondition",
            "canonical_lang": "en",
            "statement": "CGATS colorimetric evaluation requires explicit declaration of illuminant, standard observer, and XYZ normalization scale.",
            "formal": {"required_flags": ["illuminant_declared", "observer_declared", "xyz_scale_declared"]},
            "locator": "ISO 28178:2009 (CGATS.17) §4.2",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000008",
            "chunk_id": None,
            "claim_kind": "threshold",
            "canonical_lang": "en",
            "statement": "Physical degree of linear polarization (DoLP) cannot exceed 1.0; values > 1.0 invalidate polarimetric fusion.",
            "formal": {"var": "dolp_max", "op": "le", "value": 1.0},
            "locator": "ATBD-02 Polarimetric Multicapture §3.2",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000009",
            "chunk_id": None,
            "claim_kind": "threshold",
            "canonical_lang": "en",
            "statement": "ISO 19264-1:2021 Level A specifies ΔE00 P95 <= 2.0 and spatial lightness non-uniformity ΔL* <= 3.0; FADGI 2023 4-Star specifies ΔE00 P95 <= 3.0.",
            "formal": {"iso_level_a_de00_p95": 2.0, "iso_level_a_unif_dl": 3.0, "fadgi_4star_de00_p95": 3.0},
            "locator": "ISO 19264-1:2021 Table 1 & FADGI 2023 3rd ed. §3",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-000010",
            "chunk_id": None,
            "claim_kind": "threshold",
            "canonical_lang": "en",
            "statement": "Metamorfoze 2012 Strict edition specifies CIE76 ΔE*ab max <= 4.0 under declared illuminant and observer.",
            "formal": {"metamorfoze_strict_de76_max": 4.0},
            "locator": "Metamorfoze Preservation Imaging Guidelines v1.0 (2012) §4.1",
            "verification_level": "verified",
        },
    ]


def _standards_and_translations() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    specs = [
        (
            "STD-000001",
            "iso_19264_1_2021_compliance",
            "ISO 19264-1:2021 Archiving Compliance Pack",
            "Paquete Normativo ISO 19264-1:2021 (Archivo)",
            "Requires ΔE00 with lightness weighting SL=1 and full imaging-chain target evaluation.",
            "Exige ΔE00 con ponderación de claridad SL=1 y evaluación sobre cadena completa en carta.",
            {
                "authority_body": "ISO",
                "edition_year": 2021,
                "quality_tiers": ["Level_A", "Level_B", "Level_C"],
                "applicability_conditions": [
                    "Requires ΔE00 with lightness weighting SL=1 and full imaging-chain target evaluation."
                ],
                "rule_bindings": ["RUL-000003", "RUL-000004", "RUL-000007", "RUL-000009", "RUL-000010"],
                "non_equivalence_warnings": [
                    "Isolated 3x3 matrix fit error never certifies full standard compliance."
                ],
            },
        ),
        (
            "STD-000002",
            "fadgi_2023_3rd_ed_compliance",
            "FADGI 2023 (3rd Ed.) Archiving Compliance Pack",
            "Paquete Normativo FADGI 2023 (3.ª ed.)",
            "Material-category tolerances across color accuracy, OECF, and spatial uniformity.",
            "Tolerancias por categoría de material en exactitud de color, OECF y uniformidad espacial.",
            {
                "authority_body": "FADGI",
                "edition_year": 2023,
                "quality_tiers": ["4_Star", "3_Star", "2_Star", "1_Star"],
                "applicability_conditions": [
                    "Material-category dependent tolerances across color, OECF, and uniformity."
                ],
                "rule_bindings": ["RUL-000003", "RUL-000004", "RUL-000007", "RUL-000011"],
                "non_equivalence_warnings": [
                    "Isolated 3x3 matrix fit error never certifies full standard compliance."
                ],
            },
        ),
        (
            "STD-000003",
            "metamorfoze_preservation_compliance",
            "Metamorfoze 2012 Preservation Compliance Pack",
            "Paquete Normativo Metamorfoze 2012 (Conservación)",
            "Evaluates preservation imaging color accuracy using CIE76 thresholds.",
            "Evalúa exactitud de color para preservación patrimonial mediante umbrales CIE76.",
            {
                "authority_body": "Metamorfoze",
                "edition_year": 2012,
                "quality_tiers": ["Strict", "Light", "Extra_Light"],
                "applicability_conditions": [
                    "Distinguishes v1.0 (2012, CIE76) from v2.0 (2025) thresholds without mixing editions."
                ],
                "rule_bindings": ["RUL-000003", "RUL-000004", "RUL-000007", "RUL-000012"],
                "non_equivalence_warnings": [
                    "Isolated 3x3 matrix fit error never certifies full standard compliance."
                ],
            },
        ),
    ]
    entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []
    for eid, slug, label_en, label_es, sum_en, sum_es, body in specs:
        entities.append(
            {
                "entity_id": eid,
                "kind": "standard",
                "slug": slug,
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": "eval_only",
                "app_ids": ["camera_calibration"],
                "product_modules": ["heritage_compliance_kaas"],
                "domains": ["cultural_heritage_compliance", "colorimetry"],
                "label": label_en,
                "summary": sum_en,
                "body": body,
                "review": _verified_review(),
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, "1.0.0", "label", label_es, label_en))
        translations.append(_human_tr(eid, "1.0.0", "summary", sum_es, sum_en))
    return entities, translations


def _rules_and_translations() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rule_defs = [
        (
            "RUL-000001", "white_patch_saturation_guard", "safety", "eval_only",
            "White-patch saturation guard", "Guarda de saturación en parche blanco",
            "Excludes white_preserving_ccm when brightest reference patch exhibits channel clipping.",
            "Excluye white_preserving_ccm cuando el parche más brillante presenta recorte de canal.",
            {"op": "eq", "var": "saturated", "value": False},
            "allow_white_preserving_ccm", "exclude_white_preserving_ccm_and_warn", "block", "warn",
            "rule.white_patch_saturation_guard",
            "White-preserving CCM is excluded because patch saturation was detected (saturated={saturated}).",
            "Se excluye white_preserving_ccm porque se detectó saturación en parches (saturated={saturated}).",
            None, ["CLM-000001"],
        ),
        (
            "RUL-000002", "gram_ill_conditioning_ridge", "applicability", "bounded",
            "Gram matrix ill-conditioning Ridge guard", "Guarda Ridge por mal condicionamiento de Gram",
            "Enforces Ridge regularization when Gram matrix condition number exceeds 1000.",
            "Aplica regularización Ridge cuando el número de condición de Gram supera 1000.",
            {"op": "gt", "var": "gram_condition_number", "value": 1000.0},
            "enforce_ridge_regularization_0_01", "allow_unregularized_ols", "warn", "warn",
            "rule.gram_ill_conditioning_ridge",
            "Gram matrix is ill-conditioned (cond={gram_condition_number}); enforce Ridge regularization (lambda >= 0.01).",
            "La matriz de Gram está mal condicionada (cond={gram_condition_number}); aplicar regularización Ridge (lambda >= 0.01).",
            None, ["CLM-000002"],
        ),
        (
            "RUL-000003", "overfitting_cv_train_divergence", "acceptance", "eval_only",
            "Cross-validation vs training ΔE00 divergence guard", "Guarda de divergencia entre ΔE00 de validación cruzada y entrenamiento",
            "Detects polynomial overfitting when grouped-CV ΔE00 exceeds 1.5 while training ΔE00 is below 1.0.",
            "Detecta sobreajuste polinómico cuando el ΔE00 de validación cruzada supera 1.5 con entrenamiento menor de 1.0.",
            {
                "op": "and",
                "args": [
                    {"op": "gt", "var": "cv_delta_e00_mean", "value": 1.5},
                    {"op": "lt", "var": "train_delta_e00_mean", "value": 1.0},
                ],
            },
            "emit_overfitting_warning_and_reject_strict", "accept_generalization_gap", "ask", "warn",
            "rule.overfitting_cv_train_divergence",
            "Grouped-CV mean ΔE00 ({cv_delta_e00_mean}) diverges from training mean ΔE00 ({train_delta_e00_mean}); inspect overfitting.",
            "El ΔE00 medio en validación cruzada ({cv_delta_e00_mean}) diverge del de entrenamiento ({train_delta_e00_mean}); revisar sobreajuste.",
            None, ["CLM-000003"],
        ),
        (
            "RUL-000004", "exposure_homogeneity_gate", "compliance", "eval_only",
            "Exposure homogeneity gate", "Compuerta de homogeneidad de exposición",
            "Requires exposure-scaling homogeneity within 1e-6 relative error for DCP and heritage compliance.",
            "Exige homogeneidad de escala de exposición por debajo de 1e-6 para DCP y conformidad patrimonial.",
            {"op": "lt", "var": "exposure_homogeneity_max_rel_err", "value": 1e-6},
            "homogeneity_verified_for_dcp_and_heritage", "block_dcp_and_heritage_non_homogeneous", "block", "block",
            "rule.exposure_homogeneity_gate",
            "Exposure homogeneity relative error ({exposure_homogeneity_max_rel_err}) must be below 1e-6 for DCP and heritage compliance.",
            "El error relativo de homogeneidad de exposición ({exposure_homogeneity_max_rel_err}) debe ser inferior a 1e-6 para DCP y conformidad patrimonial.",
            "STD-000001", ["CLM-000004"],
        ),
        (
            "RUL-000005", "kish_neff_weight_collapse_floor", "safety", "eval_only",
            "Kish effective sample size floor", "Suelo de tamaño muestral efectivo de Kish",
            "Blocks weighted regression when Kish N_eff drops below 6.0.",
            "Bloquea la regresión ponderada cuando el tamaño efectivo de Kish cae por debajo de 6.0.",
            {"op": "ge", "var": "kish_effective_sample_size", "value": 6.0},
            "effective_sample_size_sufficient", "block_weight_collapse", "block", "block",
            "rule.kish_neff_weight_collapse_floor",
            "Kish effective sample size ({kish_effective_sample_size}) must be at least 6.0 to prevent weight collapse.",
            "El tamaño muestral efectivo de Kish ({kish_effective_sample_size}) debe ser al menos 6.0 para evitar colapso de pesos.",
            None, ["CLM-000005"],
        ),
        (
            "RUL-000006", "hexahedral_jacobian_folding_check", "safety", "eval_only",
            "3D LUT Jacobian folding check", "Comprobación de plegamiento jacobiano en LUT 3D",
            "Flags non-invertible 3D LUTs when minimum Jacobian determinant is <= 0.",
            "Marca LUT 3D no invertibles cuando el determinante jacobiano mínimo es <= 0.",
            {"op": "gt", "var": "jacobian_min_det", "value": 0.0},
            "lut_orientation_preserving", "flag_non_invertible_lut", "block", "error",
            "rule.hexahedral_jacobian_folding_check",
            "3D LUT minimum Jacobian determinant ({jacobian_min_det}) must be strictly positive to avoid topological folding.",
            "El determinante jacobiano mínimo de la LUT 3D ({jacobian_min_det}) debe ser estrictamente positivo para evitar plegamiento topológico.",
            None, ["CLM-000006"],
        ),
        (
            "RUL-000007", "cgats_metadata_completeness_check", "compliance", "eval_only",
            "CGATS metadata completeness check", "Comprobación de completitud de metadatos CGATS",
            "Blocks silent colorimetric inference when illuminant, observer, or XYZ scale is undeclared.",
            "Bloquea la inferencia colorimétrica silenciosa si faltan iluminante, observador o escala XYZ.",
            {
                "op": "and",
                "args": [
                    {"op": "eq", "var": "illuminant_declared", "value": True},
                    {"op": "eq", "var": "observer_declared", "value": True},
                    {"op": "eq", "var": "xyz_scale_declared", "value": True},
                ],
            },
            "cgats_metadata_complete", "block_silent_inference", "block", "block",
            "rule.cgats_metadata_completeness_check",
            "CGATS reference must explicitly declare illuminant ({illuminant_declared}), observer ({observer_declared}), and XYZ scale ({xyz_scale_declared}).",
            "La referencia CGATS debe declarar explícitamente iluminante ({illuminant_declared}), observador ({observer_declared}) y escala XYZ ({xyz_scale_declared}).",
            "STD-000001", ["CLM-000007"],
        ),
        (
            "RUL-000008", "multicapture_dolp_physical_bounds", "safety", "eval_only",
            "Multicapture DoLP physical upper bound", "Límite físico superior de DoLP en multicaptura",
            "Abstains polarimetric inversion when measured DoLP exceeds 1.0.",
            "Abstiene la inversión polarimétrica cuando el DoLP medido supera 1.0.",
            {"op": "le", "var": "dolp_max", "value": 1.0},
            "dolp_within_physical_bounds", "abstain_polarimetric_inversion", "ask", "block",
            "rule.multicapture_dolp_physical_bounds",
            "Maximum degree of linear polarization (dolp_max={dolp_max}) must not exceed 1.0.",
            "El grado máximo de polarización lineal (dolp_max={dolp_max}) no debe superar 1.0.",
            None, ["CLM-000008"],
        ),
        # Ex-Python audit_compliance rules expressed as typed data rules
        (
            "RUL-000009", "iso_19264_1_level_a_color_p95", "compliance", "eval_only",
            "ISO 19264-1:2021 Level A color accuracy (ΔE00 P95)",
            "Exactitud de color ISO 19264-1:2021 Nivel A (ΔE00 P95)",
            "Requires ΔE00 P95 <= 2.0 with declared illuminant and observer.",
            "Exige ΔE00 P95 <= 2.0 con iluminante y observador declarados.",
            {
                "op": "and",
                "args": [
                    {"op": "le", "var": "delta_e00_p95", "value": 2.0},
                    {"op": "eq", "var": "illuminant_declared", "value": True},
                    {"op": "eq", "var": "observer_declared", "value": True},
                ],
            },
            "iso_level_a_color_pass", "iso_level_a_color_fail", "block", "block",
            "rule.iso_19264_1_level_a_color_p95",
            "ISO 19264-1:2021 Level A requires ΔE00 P95 <= 2.0 (measured={delta_e00_p95}).",
            "ISO 19264-1:2021 Nivel A exige ΔE00 P95 <= 2.0 (medido={delta_e00_p95}).",
            "STD-000001", ["CLM-000009"],
        ),
        (
            "RUL-000010", "iso_19264_1_level_a_uniformity", "compliance", "eval_only",
            "ISO 19264-1:2021 Level A spatial uniformity (ΔL*)",
            "Uniformidad espacial ISO 19264-1:2021 Nivel A (ΔL*)",
            "Requires spatial lightness non-uniformity ΔL* <= 3.0.",
            "Exige no uniformidad espacial de claridad ΔL* <= 3.0.",
            {"op": "le", "var": "uniformity_delta_l_max", "value": 3.0},
            "iso_level_a_uniformity_pass", "iso_level_a_uniformity_fail", "block", "block",
            "rule.iso_19264_1_level_a_uniformity",
            "ISO 19264-1:2021 Level A requires spatial uniformity ΔL* <= 3.0 (measured={uniformity_delta_l_max}).",
            "ISO 19264-1:2021 Nivel A exige uniformidad espacial ΔL* <= 3.0 (medido={uniformity_delta_l_max}).",
            "STD-000001", ["CLM-000009"],
        ),
        (
            "RUL-000011", "fadgi_2023_4star_color_p95", "compliance", "eval_only",
            "FADGI 2023 4-Star color accuracy (ΔE00 P95)",
            "Exactitud de color FADGI 2023 4 Estrellas (ΔE00 P95)",
            "Requires ΔE00 P95 <= 3.0 with declared illuminant and observer.",
            "Exige ΔE00 P95 <= 3.0 con iluminante y observador declarados.",
            {
                "op": "and",
                "args": [
                    {"op": "le", "var": "delta_e00_p95", "value": 3.0},
                    {"op": "eq", "var": "illuminant_declared", "value": True},
                    {"op": "eq", "var": "observer_declared", "value": True},
                ],
            },
            "fadgi_4star_color_pass", "fadgi_4star_color_fail", "block", "block",
            "rule.fadgi_2023_4star_color_p95",
            "FADGI 2023 4-Star requires ΔE00 P95 <= 3.0 (measured={delta_e00_p95}).",
            "FADGI 2023 4 Estrellas exige ΔE00 P95 <= 3.0 (medido={delta_e00_p95}).",
            "STD-000002", ["CLM-000009"],
        ),
        (
            "RUL-000012", "metamorfoze_2012_strict_cie76", "compliance", "eval_only",
            "Metamorfoze 2012 Strict CIE76 color accuracy",
            "Exactitud de color CIE76 Metamorfoze 2012 Strict",
            "Requires CIE76 ΔE*ab max <= 4.0 under declared illuminant and observer.",
            "Exige CIE76 ΔE*ab máximo <= 4.0 con iluminante y observador declarados.",
            {
                "op": "and",
                "args": [
                    {"op": "le", "var": "delta_e76_max", "value": 4.0},
                    {"op": "eq", "var": "illuminant_declared", "value": True},
                    {"op": "eq", "var": "observer_declared", "value": True},
                ],
            },
            "metamorfoze_strict_pass", "metamorfoze_strict_fail", "block", "block",
            "rule.metamorfoze_2012_strict_cie76",
            "Metamorfoze 2012 Strict requires max ΔE76 <= 4.0 (measured={delta_e76_max}).",
            "Metamorfoze 2012 Strict exige ΔE76 máximo <= 4.0 (medido={delta_e76_max}).",
            "STD-000003", ["CLM-000010"],
        ),
    ]

    entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []
    for (
        eid, slug, scope, exposure, label_en, label_es, sum_en, sum_es,
        pred, on_true, on_false, on_unknown, severity, msg_key, msg_en, msg_es,
        std_ent, grounds,
    ) in rule_defs:
        entities.append(
            {
                "entity_id": eid,
                "kind": "rule",
                "slug": slug,
                "version": _VERSION_OVERRIDES.get(eid, "1.0.0"),
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": exposure,
                "app_ids": ["camera_calibration"],
                "product_modules": ["core_science", "heritage_compliance_kaas"],
                "domains": ["colorimetry", "cultural_heritage_compliance"],
                "label": label_en,
                "summary": sum_en,
                "body": {
                    "scope": scope,
                    "predicate": pred,
                    "on_true": on_true,
                    "on_false": on_false,
                    "on_unknown": on_unknown,
                    "severity": severity,
                    "message_key": msg_key,
                    "message_template": msg_en,
                    "std_entity": std_ent,
                    "grounds": grounds,
                },
                "review": _verified_review(),
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, _VERSION_OVERRIDES.get(eid, "1.0.0"), "label", label_es, label_en))
        translations.append(_human_tr(eid, _VERSION_OVERRIDES.get(eid, "1.0.0"), "summary", sum_es, sum_en))
        translations.append(_human_tr(eid, _VERSION_OVERRIDES.get(eid, "1.0.0"), "message_template", msg_es, msg_en))
    return entities, translations


def _diagnostics_and_translations() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    diags = [
        (
            "DIA-000001", "dark_patch_reference_mismatch",
            "Dark semi-gloss patch CGATS mismatch",
            "Discrepancia en parches oscuros por referencia CGATS genérica",
            "Concentrated ΔE00 errors in dark semi-gloss patches caused by generic table vs physical chart.",
            "Errores ΔE00 concentrados en parches oscuros por tabla genérica frente a carta física.",
            ["Concentrated ΔE00 errors in dark and semi-gloss patches"],
            ["generic_cgats_reference_table", "specular_glare_on_dark_patches"],
            ["Compare measured dark patch L* against batch-measured CGATS reference vs generic table"],
            ["Load batch-specific CGATS reference or inspect capture specular geometry"],
        ),
        (
            "DIA-000002", "exposure_dependent_hue_shift",
            "Exposure-dependent hue shift",
            "Deriva de tono dependiente de exposición",
            "Hue/chroma drift across exposure brackets caused by non-homogeneous model or unlinearized input.",
            "Deriva de tono o croma entre exposiciones por modelo no homogéneo o entrada sin linealizar.",
            ["Hue or chroma drift across exposure brackets"],
            ["non_homogeneous_model_selected", "unlinearized_input_data"],
            ["Evaluate exposure_homogeneity_max_rel_err across exposure-scaled test vectors"],
            ["Switch to a homogeneous linear/matrix model or linearize Stage 01 input"],
        ),
        (
            "DIA-000003", "spatial_irradiance_gradient",
            "Spatial irradiance gradient coupling",
            "Gradiente espacial de irradiancia acoplado",
            "Regressor learns spurious spatial shading coupled to patch position when flat-field correction is omitted.",
            "El regresor aprende sombreado espacial espurio si se omite la corrección de campo plano.",
            ["Spurious spatial shading learned as colorimetric correction"],
            ["missing_flat_field_correction", "non_uniform_illumination"],
            ["Run Stage 05 virtual flat-field uniformity check and inspect uniformity_delta_l_max"],
            ["Apply flat-field illumination correction before Stage 07 fitting"],
        ),
        (
            "DIA-000004", "white_clipping_anchor_bias",
            "White clipping anchor bias",
            "Sesgo de anclaje por recorte en blanco",
            "Global matrix skew caused by enforcing white-point constraint on a channel-clipped white patch.",
            "Sesgo global de matriz al forzar el punto blanco sobre un parche saturado.",
            ["Global matrix skew toward clipped white patch"],
            ["white_patch_channel_clipping", "overexposed_capture"],
            ["Inspect per-channel raw values of brightest patch and check saturated flag"],
            ["Exclude white_preserving_ccm and re-capture with lower exposure"],
        ),
        (
            "DIA-000005", "small_sample_overfitting",
            "Small-sample polynomial overfitting",
            "Sobreajuste polinómico con muestra pequeña",
            "Low training ΔE00 paired with degraded grouped-CV ΔE00 due to excessive polynomial degree.",
            "ΔE00 bajo en entrenamiento con degradación en validación cruzada por grado polinómico excesivo.",
            ["Low training ΔE00 paired with high grouped cross-validation ΔE00"],
            ["excessive_polynomial_degree", "insufficient_unique_patches"],
            ["Compare train_delta_e00_mean vs cv_delta_e00_mean and check gram_condition_number"],
            ["Reduce model degree or enable Ridge regularization"],
        ),
        (
            "DIA-000006", "lut_topological_folding",
            "3D LUT topological folding",
            "Plegamiento topológico de LUT 3D",
            "Non-monotonic LUT region causing color reversals and failed round-trip inversion.",
            "Región no monótona en la LUT que provoca inversiones de color y fallo de inversión.",
            ["Color reversals or failed round-trip LUT inversion"],
            ["negative_lut_jacobian_determinant", "overfitted_3d_lut"],
            ["Compute minimum 3D LUT Jacobian determinant (jacobian_min_det <= 0)"],
            ["Increase smoothness regularization or fall back to monotonic 3x3 + 1D TRC"],
        ),
        (
            "DIA-000007", "cross_polarization_spectral_shift",
            "Cross-polarization spectral shift",
            "Desplazamiento espectral por polarización cruzada",
            "Residual chromatic bias in polarized capture due to polarizer spectral transmittance or DoLP > 1.",
            "Sesgo cromático residual en captura polarizada por transmitancia del polarizador o DoLP > 1.",
            ["Chromatic bias in polarized fusion or DoLP > 1.0"],
            ["polarizer_spectral_transmittance_shift", "polarimetric_registration_or_clipping"],
            ["Inspect dolp_max and compare normal vs parallel/crossed neutral-patch chromaticity"],
            ["Abstain polarimetric inversion if dolp_max > 1.0 or calibrate polarizer white"],
        ),
        (
            "DIA-000008", "acr_black_render_curve_mismatch",
            "ACR/Lightroom tone curve & black render mismatch",
            "Discrepancia por curva tonal y negro en ACR/Lightroom",
            "Color discrepancy between linear validation and ACR rendering caused by ProfileToneCurve or DefaultBlackRender.",
            "Discrepancia entre validación lineal y renderizado ACR por ProfileToneCurve o DefaultBlackRender.",
            ["Color discrepancy between linear validation and ACR/Lightroom rendering"],
            ["nonlinear_profile_tone_curve", "default_black_render_offset"],
            ["Compare linear Stage 08 evaluation against Stage 08b tone-curve rendered target"],
            ["Inspect ProfileToneCurve and DefaultBlackRender tags in DCP export"],
        ),
    ]
    entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []
    for eid, slug, label_en, label_es, sum_en, sum_es, syms, causes, checks, rems in diags:
        entities.append(
            {
                "entity_id": eid,
                "kind": "diagnostic",
                "slug": slug,
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": "decision_only",
                "app_ids": ["camera_calibration"],
                "product_modules": ["pro_calibration", "profile_forensics_kaas"],
                "domains": ["colorimetry", "cultural_heritage_compliance"],
                "label": label_en,
                "summary": sum_en,
                "body": {
                    "symptoms": syms,
                    "causes": causes,
                    "discriminating_checks": checks,
                    "remedies": rems,
                },
                "review": _verified_review(),
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, "1.0.0", "label", label_es, label_en))
        translations.append(_human_tr(eid, "1.0.0", "summary", sum_es, sum_en))
    return entities, translations


def _report_template_and_translations() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    eid = "RPT-000001"
    label_en = "Camera Calibration Findings & Limitations Report"
    label_es = "Informe de Hallazgos y Limitaciones de Calibración de Cámara"
    sum_en = "Structured calibration report organized by colorimetric, spatial, and compliance dimensions."
    sum_es = "Informe estructurado de calibración por dimensiones colorimétrica, espacial y normativa."
    i18n_fields_en = {
        "title_findings": "Calibration Findings by Dimension",
        "title_compliance": "Compliance Summary (Indicative / Fail-Closed)",
        "title_limitations": "Method Limitations and Open Warnings",
    }
    i18n_fields_es = {
        "title_findings": "Hallazgos de Calibración por Dimensión",
        "title_compliance": "Resumen de Conformidad (Indicativo / Fail-Closed)",
        "title_limitations": "Limitaciones del Método y Advertencias Abiertas",
    }
    ent = {
        "entity_id": eid,
        "kind": "report_template",
        "slug": "camera_calibration_findings_report",
        "version": "1.0.0",
        "canonical_lang": "en",
        "status": "reviewed",
        "visibility": "licensed",
        "exposure": "bounded",
        "app_ids": ["camera_calibration"],
        "product_modules": ["core_science", "heritage_compliance_kaas"],
        "domains": ["colorimetry", "cultural_heritage_compliance"],
        "label": label_en,
        "summary": sum_en,
        "body": {
            "sections": [
                {"key": "colorimetry", "metrics": ["train_delta_e00_mean", "cv_delta_e00_mean", "delta_e00_p95"]},
                {"key": "spatial_uniformity", "metrics": ["uniformity_delta_l_max"]},
                {"key": "compliance", "metrics": ["compliance_standard", "compliance_tier", "compliance_verdict"]},
                {"key": "limitations", "metrics": ["saturated", "jacobian_min_det", "dolp_max"]},
            ],
            "i18n_fields": i18n_fields_en,
        },
        "review": _verified_review(),
        "ip_clearance": "proprietary_formalization",
    }
    trs = [
        _human_tr(eid, "1.0.0", "label", label_es, label_en),
        _human_tr(eid, "1.0.0", "summary", sum_es, sum_en),
    ]
    for field_name, en_text in i18n_fields_en.items():
        trs.append(_human_tr(eid, "1.0.0", field_name, i18n_fields_es[field_name], en_text))
    return ent, trs


def _goals_methods_and_translations(
    cap_by_tool: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []

    goals_spec = [
        (
            "GOL-000001", "single_capture_raw_dcp_profile",
            "Generate single-capture RAW-to-DCP profile",
            "Generar perfil RAW a DCP en monocaptura",
            "Calibrate a single RAW capture of a classic color chart into a validated DCP profile.",
            "Calibrar una captura RAW única de carta clásica en un perfil DCP validado.",
            ["raw", "dcp", "single capture", "classic chart", "profile"],
            ["Create a DCP profile from this RAW capture of a ColorChecker Classic"],
            {"workflow_mode": "RAW_TO_DCP"},
            ["DCP", "validation_report"],
        ),
        (
            "GOL-000002", "recover_undetected_target_roi",
            "Recover undetected chart geometry via manual ROI",
            "Recuperar geometría de carta no detectada mediante ROI manual",
            "Guide manual 4-corner ROI confirmation and proceed to CGATS loading and patch sampling when automatic detection fails.",
            "Guiar la confirmación manual de ROI de 4 esquinas y continuar con carga CGATS y muestreo cuando falla la detección automática.",
            ["target not detected", "manual roi", "recovery", "stage 02"],
            ["Automatic chart detection failed; help me finish ROI selection and sampling"],
            {"raw_loaded": True},
            ["sampled_measurements"],
        ),
    ]
    for eid, slug, label_en, label_es, sum_en, sum_es, kw, ex, req_ctx, out_kinds in goals_spec:
        entities.append(
            {
                "entity_id": eid,
                "kind": "goal",
                "slug": slug,
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["core_science", "pro_calibration"],
                "domains": ["colorimetry", "device_characterization"],
                "label": label_en,
                "summary": sum_en,
                "body": {
                    "app_id": "camera_calibration",
                    "intent_keywords": kw,
                    "example_requests": ex,
                    "required_context": req_ctx,
                    "output_kinds": out_kinds,
                },
                "review": _verified_review(),
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, "1.0.0", "label", label_es, label_en))
        translations.append(_human_tr(eid, "1.0.0", "summary", sum_es, sum_en))

    def step(
        sid: str,
        kind: str,
        intent: str,
        tool: str | None = None,
        guard: dict[str, Any] | None = None,
        effects: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        s: dict[str, Any] = {
            "step_id": sid,
            "step_kind": kind,
            "intent": intent,
            "effects": effects or [],
        }
        if tool is not None:
            s["capability_any_of"] = [cap_by_tool[tool]]
        if guard is not None:
            s["guard"] = guard
        return s

    def seq_edges(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "src_step": steps[i]["step_id"],
                "dst_step": steps[i + 1]["step_id"],
                "condition": None,
                "edge_kind": "seq",
            }
            for i in range(len(steps) - 1)
        ]

    # MTH-000001: Single-capture RAW -> DCP
    m1_steps = [
        step("s01_load", "capability", "Load RAW image in Stage 01", "load_stage_01_image",
             effects=[{"var": "raw_loaded", "set": True}, {"var": "workflow_mode", "set": "RAW_TO_DCP"}]),
        step("s02_detect", "capability", "Detect chart corners in Stage 02", "detect_stage_02_target",
             guard={"op": "eq", "var": "raw_loaded", "value": True},
             effects=[{"var": "target_detected", "set": True}]),
        step("s03_confirm", "capability", "Confirm 4-corner ROI geometry", "confirm_stage_02_target",
             guard={"op": "eq", "var": "target_detected", "value": True},
             effects=[{"var": "target_geometry_confirmed", "set": True}]),
        step("s04_cgats", "capability", "Load CGATS reference data in Stage 03", "load_stage_03_cgats",
             effects=[{"var": "reference_loaded", "set": True}, {"var": "illuminant_declared", "set": True}, {"var": "observer_declared", "set": True}, {"var": "xyz_scale_declared", "set": True}]),
        step("s05_sample", "capability", "Sample patch RGB values in Stage 04", "run_stage_04_sampling",
             guard={"op": "and", "args": [{"op": "eq", "var": "target_geometry_confirmed", "value": True}, {"op": "eq", "var": "reference_loaded", "value": True}]},
             effects=[{"var": "measurements_sampled", "set": True}]),
        step("s06_uniformity", "capability", "Run Stage 05 spatial uniformity check", "run_stage_05_uniformity",
             guard={"op": "eq", "var": "measurements_sampled", "value": True},
             effects=[{"var": "uniformity_checked", "set": True}]),
        step("s07_prepare", "capability", "Prepare calibration dataset in Stage 05-06", "prepare_stage_05_06_dataset",
             guard={"op": "eq", "var": "measurements_sampled", "value": True},
             effects=[{"var": "prepared_dataset_available", "set": True}]),
        step("s08_fit", "capability", "Fit and compare Stage 07 RGB-to-XYZ models", "fit_and_compare_stage_07_models",
             guard={"op": "eq", "var": "prepared_dataset_available", "value": True},
             effects=[{"var": "fitted_model_count", "set": 1}]),
        step("s09_validate", "capability", "Validate fitted model in Stage 08", "run_stage_08_validation",
             guard={"op": "ge", "var": "fitted_model_count", "value": 1}),
        step("s10_tone", "capability", "Configure Stage 08b tone curve", "configure_stage_08b_tone_curve",
             effects=[{"var": "tone_curve_preset", "set": "LINEAR_IDENTITY"}]),
        step("s11_export", "capability", "Export DCP profile in Stage 09", "export_stage_09_profile",
             guard={"op": "ge", "var": "fitted_model_count", "value": 1},
             effects=[{"var": "profile_exported", "set": True}]),
    ]

    # MTH-000002: Recovery when automatic chart detection fails
    m2_steps = [
        step("r01_load", "capability", "Load capture image in Stage 01", "load_stage_01_image",
             effects=[{"var": "raw_loaded", "set": True}]),
        step("r02_detect_attempt", "capability", "Attempt automatic chart detection", "detect_stage_02_target",
             guard={"op": "eq", "var": "raw_loaded", "value": True},
             effects=[{"var": "target_detected", "set": False}]),
        step("r03_manual_roi_gate", "user_gate", "Ask user to place 4-corner ROI manually in GUI",
             guard={"op": "eq", "var": "target_detected", "value": False},
             effects=[{"var": "target_detected", "set": True}]),
        step("r04_confirm", "capability", "Confirm manual 4-corner ROI geometry", "confirm_stage_02_target",
             guard={"op": "eq", "var": "target_detected", "value": True},
             effects=[{"var": "target_geometry_confirmed", "set": True}]),
        step("r05_cgats", "capability", "Load CGATS reference data", "load_stage_03_cgats",
             effects=[{"var": "reference_loaded", "set": True}]),
        step("r06_sample", "capability", "Run Stage 04 patch sampling", "run_stage_04_sampling",
             guard={"op": "and", "args": [{"op": "eq", "var": "target_geometry_confirmed", "value": True}, {"op": "eq", "var": "reference_loaded", "value": True}]},
             effects=[{"var": "measurements_sampled", "set": True}]),
    ]

    methods_spec = [
        (
            "MTH-000001", "method_single_capture_raw_dcp", "GOL-000001",
            "Single-capture RAW-to-DCP calibration method",
            "Método de calibración monocaptura RAW a DCP",
            "End-to-end single-capture RAW calibration procedure from Stage 01 through Stage 09 DCP export.",
            "Procedimiento completo de calibración monocaptura RAW desde la etapa 01 hasta la exportación DCP en etapa 09.",
            {"op": "eq", "var": "workflow_mode", "value": "RAW_TO_DCP"},
            m1_steps,
        ),
        (
            "MTH-000002", "method_recover_undetected_target_roi", "GOL-000002",
            "Undetected target ROI manual recovery method",
            "Método de recuperación manual de ROI ante fallo de detección",
            "Recovery procedure using a manual user_gate to place 4-corner ROI before sampling.",
            "Procedimiento de recuperación mediante compuerta manual para situar las 4 esquinas de la ROI antes del muestreo.",
            {"op": "eq", "var": "raw_loaded", "value": True},
            m2_steps,
        ),
    ]
    for eid, slug, goal_eid, label_en, label_es, sum_en, sum_es, app_pred, steps in methods_spec:
        entities.append(
            {
                "entity_id": eid,
                "kind": "method",
                "slug": slug,
                "version": _VERSION_OVERRIDES.get(eid, "1.0.0"),
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": "full",
                "app_ids": ["camera_calibration"],
                "product_modules": ["core_science", "pro_calibration"],
                "domains": ["colorimetry", "device_characterization"],
                "label": label_en,
                "summary": sum_en,
                "body": {
                    "goal_entity": goal_eid,
                    "applicability": app_pred,
                    "exclusions": [],
                    "origin": "curated",
                    "min_autonomy": "reversible",
                    "report_template": "RPT-000001",
                    "steps": steps,
                    "edges": seq_edges(steps),
                },
                "review": _verified_review(),
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, _VERSION_OVERRIDES.get(eid, "1.0.0"), "label", label_es, label_en))
        translations.append(_human_tr(eid, _VERSION_OVERRIDES.get(eid, "1.0.0"), "summary", sum_es, sum_en))

    return entities, translations


def simulate_method_entity(
    method_entity: Mapping_or_dict,
    initial_state: dict[str, Any],
    vocab: StateVocabulary,
) -> SimulationResult:
    """Run ``metron_csk.logic.simulate_steps`` across a curated method entity."""
    sim_steps: list[SimulatedStep] = []
    for raw_step in method_entity["body"]["steps"]:
        effs = tuple(parse_effect(e) for e in raw_step.get("effects", []))
        sim_steps.append(
            SimulatedStep(
                step_id=str(raw_step["step_id"]),
                guard=raw_step.get("guard"),
                effects=effs,
            )
        )
    return simulate_steps(initial_state, sim_steps, vocab)


Mapping_or_dict = dict[str, Any]


def build_m5_reference_bundle(
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    vocab_path: Path = DEFAULT_VOCAB_PATH,
) -> tuple[dict[str, Any], dict[str, Any], StateVocabulary]:
    """Build the complete M5 reference-case release bundle ready for ``validate_release_bundle``."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    vocab, var_entities = load_vocabulary_yaml(vocab_path)
    cap_entities = ingest_manifest(manifest, vocab)
    cap_by_tool = {
        e["body"]["tool_name"]: e["entity_id"]
        for e in cap_entities
        if e["kind"] == "capability"
    }

    std_ents, std_trs = _standards_and_translations()
    rul_ents, rul_trs = _rules_and_translations()
    dia_ents, dia_trs = _diagnostics_and_translations()
    rpt_ent, rpt_trs = _report_template_and_translations()
    gm_ents, gm_trs = _goals_methods_and_translations(cap_by_tool)

    all_entities = [*var_entities, *cap_entities, *std_ents, *rul_ents, *dia_ents, rpt_ent, *gm_ents]
    all_translations = [*std_trs, *rul_trs, *dia_trs, *rpt_trs, *gm_trs]

    relations: list[dict[str, Any]] = []
    for rul in rul_ents:
        if rul["body"].get("std_entity"):
            relations.append(
                {
                    "src_id": rul["entity_id"],
                    "rel_type": "enforces_standard",
                    "dst_id": rul["body"]["std_entity"],
                    "attrs": {},
                }
            )
    for ent in gm_ents:
        if ent["kind"] == "method":
            relations.append(
                {
                    "src_id": ent["entity_id"],
                    "rel_type": "implements_goal",
                    "dst_id": ent["body"]["goal_entity"],
                    "attrs": {},
                }
            )

    bundle = {
        "release_id": "2026.12.13-m5-reference",
        "channel": "production",
        "capability_digest": manifest["capability_digest"],
        "required_user_langs": ["es"],
        "entities": all_entities,
        "relations": relations,
        "claims": _claims(),
        "translations": all_translations,
    }
    return bundle, manifest, vocab


def main() -> int:
    bundle, _manifest, _vocab = build_m5_reference_bundle()
    DEFAULT_OUT_BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUT_BUNDLE.write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Exported M5 reference bundle to {DEFAULT_OUT_BUNDLE} "
        f"(entities={len(bundle['entities'])}, claims={len(bundle['claims'])}, "
        f"translations={len(bundle['translations'])})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
