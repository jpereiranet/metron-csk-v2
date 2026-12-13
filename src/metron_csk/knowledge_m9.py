"""Multi-app M9 release bundle builder: camera_calibration + imageqa_evo + scientific_raw."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from metron_csk.capabilities.manifest import ingest_manifest
from metron_csk.capabilities.vocab_loader import load_vocabulary_yaml
from metron_csk.i18n.glossary import default_m9_glossary
from metron_csk.i18n.templates import text_sha256
from metron_csk.knowledge_m5 import build_m5_reference_bundle
from metron_csk.logic import StateVocabulary

REPO_ROOT = Path(__file__).resolve().parents[2]
IMAGEQA_MANIFEST = REPO_ROOT / "staging" / "manifests" / "imageqa_evo.manifest.json"
IMAGEQA_VOCAB = REPO_ROOT / "knowledge" / "vocabularies" / "imageqa_evo.state_vars.yaml"
SCIENTIFIC_RAW_MANIFEST = REPO_ROOT / "staging" / "manifests" / "scientific_raw.manifest.json"
SCIENTIFIC_RAW_VOCAB = REPO_ROOT / "knowledge" / "vocabularies" / "scientific_raw.state_vars.yaml"
DEFAULT_OUT_M9_BUNDLE = REPO_ROOT / "knowledge" / "releases" / "m9_multiapp_bundle.json"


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
        "reviewer": "jose",
        "reviewed_at": "2026-12-13T21:10:00Z",
        "glossary_version": "1.0.0",
    }


def _rebased_app_caps(
    manifest_path: Path,
    vocab_path: Path,
    *,
    cap_offset: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str], StateVocabulary]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    vocab, var_entities = load_vocabulary_yaml(vocab_path)
    cap_entities = ingest_manifest(manifest, vocab)
    cap_by_tool: dict[str, str] = {}
    for ent in cap_entities:
        num = int(str(ent["entity_id"]).split("-")[1])
        new_id = f"CAP-{cap_offset + num:06d}"
        ent["entity_id"] = new_id
        cap_by_tool[str(ent["body"]["tool_name"])] = new_id
    return var_entities, cap_entities, cap_by_tool, vocab


def _imageqa_entities_and_translations(
    cap_by_tool: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    review = {
        "reviewer": "jose",
        "reviewed_at": "2026-12-13T21:10:00Z",
        "verification_level": "verified",
    }
    claims = [
        {
            "claim_id": "CLM-100001",
            "chunk_id": None,
            "claim_kind": "precondition",
            "canonical_lang": "en",
            "statement": "ImageQA ROI placement is strictly manual; agents must never fabricate or move ROI coordinates.",
            "formal": {"var": "imageqa.roi_saved", "expected": True},
            "locator": "ImageQA Evolution Metrological Policy §2.1 / RUL-000009",
            "verification_level": "verified",
        },
        {
            "claim_id": "CLM-100002",
            "chunk_id": None,
            "claim_kind": "precondition",
            "canonical_lang": "en",
            "statement": "CGATS evaluation and moire OECF calibration require declared illuminant/observer and valid PCHIP LUT.",
            "formal": {"required_vars": ["imageqa.cgats_illuminant_declared", "imageqa.cgats_observer_declared"]},
            "locator": "ISO 28178:2009 & ImageQA Siemens Star Protocol §4",
            "verification_level": "verified",
        },
    ]

    rules_spec = [
        (
            "RUL-100001", "imageqa_roi_manual_only_guard", "safety",
            "Manual ROI required before ImageQA chart analysis",
            "ROI manual obligatoria antes del análisis en ImageQA",
            "Blocks automated chart analysis unless the operator has manually saved the ROI.",
            "Bloquea el análisis automático si la persona operadora no ha guardado manualmente la ROI.",
            {"op": "eq", "var": "imageqa.roi_saved", "value": True},
            "roi_saved_verified", "require_manual_roi_save", "block", "block",
            "imageqa.rule.roi_manual_only",
            "Manual ROI must be saved before running chart analysis (roi_saved={roi_saved}).",
            "Se debe guardar manualmente la ROI antes de analizar (roi_saved={roi_saved}).",
            ["CLM-100001"],
        ),
        (
            "RUL-100002", "imageqa_cgats_illuminant_observer_guard", "compliance",
            "CGATS illuminant and observer required for ImageQA",
            "Iluminante y observador CGATS obligatorios en ImageQA",
            "Blocks silent colorimetric inference when CGATS illuminant or observer is undeclared.",
            "Bloquea la inferencia colorimétrica silenciosa si faltan iluminante u observador CGATS.",
            {
                "op": "and",
                "args": [
                    {"op": "eq", "var": "imageqa.cgats_illuminant_declared", "value": True},
                    {"op": "eq", "var": "imageqa.cgats_observer_declared", "value": True},
                ],
            },
            "cgats_conditions_declared", "block_silent_colorimetric_inference", "block", "block",
            "imageqa.rule.cgats_conditions",
            "CGATS illuminant and observer must be declared.",
            "El iluminante y el observador CGATS deben estar declarados.",
            ["CLM-100002"],
        ),
        (
            "RUL-100003", "imageqa_oecf_uncalibrated_muare_guard", "applicability",
            "OECF PCHIP calibration guard for Siemens star moire",
            "Guarda de calibración OECF PCHIP para muaré",
            "Flags uncalibrated moire analysis when valid >=20-patch OECF LUT is absent.",
            "Marca el análisis de muaré como no calibrado si falta una LUT OECF válida (>=20 parches).",
            {"op": "eq", "var": "imageqa.oecf_pchip_lut_valid", "value": True},
            "oecf_pchip_ready", "emit_oecf_uncalibrated_flag", "warn", "warn",
            "imageqa.rule.oecf_moire",
            "Moire OECF PCHIP calibration valid={oecf_pchip_lut_valid}.",
            "Calibración OECF PCHIP para muaré válida={oecf_pchip_lut_valid}.",
            ["CLM-100002"],
        ),
        (
            "RUL-100004", "imageqa_icc_jacobian_smoothness_guard", "safety",
            "ICC 3D LUT Jacobian smoothness guard",
            "Guarda de suavidad jacobiana en LUT 3D ICC",
            "Flags non-invertible ICC 3D LUTs when minimum Jacobian determinant <= 0.",
            "Marca LUT 3D ICC no invertibles cuando el determinante jacobiano mínimo <= 0.",
            {"op": "gt", "var": "imageqa.icc_jacobian_min_det", "value": 0.0},
            "icc_lut_invertible", "flag_icc_lut_folding", "block", "error",
            "imageqa.rule.icc_jacobian",
            "ICC 3D LUT minimum Jacobian determinant ({icc_jacobian_min_det}) must be > 0.",
            "El determinante jacobiano mínimo de la LUT 3D ICC ({icc_jacobian_min_det}) debe ser > 0.",
            ["CLM-100002"],
        ),
    ]

    entities: list[dict[str, Any]] = []
    translations: list[dict[str, Any]] = []
    for (
        eid, slug, scope, l_en, l_es, s_en, s_es, pred, on_t, on_f, on_u, sev, mkey, m_en, m_es, grounds
    ) in rules_spec:
        entities.append(
            {
                "entity_id": eid,
                "kind": "rule",
                "slug": slug,
                "version": "1.0.0",
                "canonical_lang": "en",
                "status": "reviewed",
                "visibility": "licensed",
                "exposure": "eval_only" if scope in {"safety", "compliance"} else "bounded",
                "app_ids": ["imageqa_evo"],
                "product_modules": ["core_science", "imageqa_pro"],
                "domains": ["colorimetry", "spatial_image_quality"],
                "label": l_en,
                "summary": s_en,
                "body": {
                    "scope": scope,
                    "predicate": pred,
                    "on_true": on_t,
                    "on_false": on_f,
                    "on_unknown": on_u,
                    "severity": sev,
                    "message_key": mkey,
                    "message_template": m_en,
                    "std_entity": None,
                    "grounds": grounds,
                },
                "review": review,
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, "1.0.0", "label", l_es, l_en))
        translations.append(_human_tr(eid, "1.0.0", "summary", s_es, s_en))
        translations.append(_human_tr(eid, "1.0.0", "message_template", m_es, m_en))

    diags = [
        (
            "DIA-100001", "imageqa_slanted_edge_mtf_degradation",
            "Slanted-edge MTF degradation", "Degradación MTF en borde inclinado",
            "Compare MTF50/MTF10 across RGB channels and check Nyquist aliasing.",
            "Comparar MTF50/MTF10 entre canales RGB y comprobar aliasing en Nyquist.",
            ["Reduced MTF50 or MTF10 across slanted edge"],
            ["optical_defocus", "diffraction_limit", "demosaicing_aliasing"],
            ["Compare RGB channel MTF50/MTF10 and check Nyquist ratio"],
            ["Refocus optics or verify aperture diffraction limit"],
        ),
        (
            "DIA-100002", "imageqa_spatial_shading_vignetting",
            "Spatial shading and vignetting", "Sombreado espacial y viñeteado",
            "Evaluate radial luminance falloff and corner-to-center ΔE00 cast.",
            "Evaluar caída radial de luminancia y dominante ΔE00 centro-esquina.",
            ["Corner falloff or center-to-corner ΔE00 color cast"],
            ["lens_vignetting", "illumination_non_uniformity", "sensor_crosstalk"],
            ["Inspect ISO 17957 11x11 and ISO 19264-1 35x35 uniformity maps"],
            ["Re-align copy-stand lighting or apply flat-field correction"],
        ),
        (
            "DIA-100003", "imageqa_banding_and_hot_pixels",
            "Row/column banding and outlier pixels", "Banding por filas/columnas y píxeles atípicos",
            "Inspect 1D row/column FFT spectrum alongside isolated outlier pixel masks.",
            "Inspeccionar espectro FFT 1D de filas/columnas junto con máscara de candidatos.",
            ["Periodic row/column banding or isolated bright/dark outlier pixels"],
            ["row_column_fpn_banding", "hot_pixel_dark_current", "dead_pixel_cluster"],
            ["Inspect 1D FFT peak SNR and isolated candidate polarity"],
            ["Check sensor temperature/dark frame or flag defective pixels"],
        ),
        (
            "DIA-100004", "imageqa_siemens_star_aliasing_moire",
            "Siemens star aliasing and chroma moire", "Aliasing y muaré cromático en estrella Siemens",
            "Check Artmann sector aliasing ratio, Lab P95 chroma excess, and OECF state.",
            "Comprobar ratio Artmann, exceso de croma Lab P95 y calibración OECF.",
            ["Elevated Artmann aliasing ratio or chromatic moire ΔC*"],
            ["bayer_sub_nyquist_aliasing", "missing_optical_lpf", "uncalibrated_oecf_distortion"],
            ["Check Artmann ratio, Lab P95 chroma excess, and OECF LUT validity"],
            ["Verify >=20-patch OECF calibration and optical sampling limit"],
        ),
    ]
    for eid, slug, l_en, l_es, s_en, s_es, syms, causes, checks, rems in diags:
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
                "app_ids": ["imageqa_evo"],
                "product_modules": ["core_science", "imageqa_pro"],
                "domains": ["spatial_image_quality", "colorimetry"],
                "label": l_en,
                "summary": s_en,
                "body": {
                    "symptoms": syms,
                    "causes": causes,
                    "discriminating_checks": checks,
                    "remedies": rems,
                },
                "review": review,
                "ip_clearance": "proprietary_formalization",
            }
        )
        translations.append(_human_tr(eid, "1.0.0", "label", l_es, l_en))
        translations.append(_human_tr(eid, "1.0.0", "summary", s_es, s_en))

    # Goal + Method for ImageQA colorimetric/guide workflow
    entities.append(
        {
            "entity_id": "GOL-100001",
            "kind": "goal",
            "slug": "imageqa_chart_analysis_and_guide_evaluation",
            "version": "1.0.0",
            "canonical_lang": "en",
            "status": "reviewed",
            "visibility": "licensed",
            "exposure": "full",
            "app_ids": ["imageqa_evo"],
            "product_modules": ["core_science", "imageqa_pro"],
            "domains": ["colorimetry", "cultural_heritage_compliance"],
            "label": "Run ImageQA chart analysis and evaluate conformity guide",
            "summary": "Open project and chart, wait for manual ROI save, run analysis, evaluate guide, and generate PDF report.",
            "body": {
                "app_id": "imageqa_evo",
                "intent_keywords": ["imageqa", "delta-e", "oecf", "conformity", "guide", "report"],
                "example_requests": ["Analyze this chart in ImageQA and evaluate against ISO 19264-1"],
                "required_context": {"imageqa.project_open": True},
                "output_kinds": ["analysis_result", "pdf_report"],
            },
            "review": review,
            "ip_clearance": "proprietary_formalization",
        }
    )
    translations.append(
        _human_tr(
            "GOL-100001", "1.0.0", "label",
            "Ejecutar análisis de carta y evaluar guía en ImageQA",
            "Run ImageQA chart analysis and evaluate conformity guide",
        )
    )
    translations.append(
        _human_tr(
            "GOL-100001", "1.0.0", "summary",
            "Abrir proyecto e imagen, esperar ROI manual guardada, analizar, evaluar guía y generar informe PDF.",
            "Open project and chart, wait for manual ROI save, run analysis, evaluate guide, and generate PDF report.",
        )
    )

    m_steps = [
        {
            "step_id": "iq01_status",
            "step_kind": "capability",
            "intent": "Query ImageQA session state",
            "capability_any_of": [cap_by_tool["estado"]],
            "effects": [{"var": "imageqa.project_open", "set": True}],
        },
        {
            "step_id": "iq02_open_img",
            "step_kind": "capability",
            "intent": "Open chart image in Charts and ROI",
            "capability_any_of": [cap_by_tool["abrir_imagen"]],
            "guard": {"op": "eq", "var": "imageqa.project_open", "value": True},
            "effects": [{"var": "imageqa.active_image_id", "set": "chart_01"}],
        },
        {
            "step_id": "iq03_manual_roi",
            "step_kind": "user_gate",
            "intent": "Wait for user to place and save ROI manually in GUI",
            "effects": [{"var": "imageqa.roi_saved", "set": True}],
        },
        {
            "step_id": "iq04_analyze",
            "step_kind": "capability",
            "intent": "Run chart analysis",
            "capability_any_of": [cap_by_tool["ejecutar_analisis"]],
            "guard": {"op": "eq", "var": "imageqa.roi_saved", "value": True},
            "effects": [],
        },
        {
            "step_id": "iq05_evaluate_guide",
            "step_kind": "capability",
            "intent": "Evaluate conformity guide",
            "capability_any_of": [cap_by_tool["evaluar_guia"]],
            "guard": {"op": "eq", "var": "imageqa.roi_saved", "value": True},
            "effects": [],
        },
        {
            "step_id": "iq06_report",
            "step_kind": "capability",
            "intent": "Generate PDF report",
            "capability_any_of": [cap_by_tool["generar_informe"]],
            "effects": [{"var": "imageqa.report_generated", "set": True}],
        },
    ]
    entities.append(
        {
            "entity_id": "MTH-100001",
            "kind": "method",
            "slug": "method_imageqa_chart_and_guide",
            "version": "1.0.0",
            "canonical_lang": "en",
            "status": "reviewed",
            "visibility": "licensed",
            "exposure": "full",
            "app_ids": ["imageqa_evo"],
            "product_modules": ["core_science", "imageqa_pro"],
            "domains": ["colorimetry", "cultural_heritage_compliance"],
            "label": "ImageQA chart analysis and guide evaluation method",
            "summary": "Standard ImageQA workflow enforcing manual ROI gate before analysis and guide evaluation.",
            "body": {
                "goal_entity": "GOL-100001",
                "applicability": {"op": "eq", "var": "imageqa.project_open", "value": True},
                "exclusions": [],
                "origin": "curated",
                "min_autonomy": "reversible",
                "steps": m_steps,
                "edges": [
                    {
                        "src_step": m_steps[i]["step_id"],
                        "dst_step": m_steps[i + 1]["step_id"],
                        "condition": None,
                        "edge_kind": "seq",
                    }
                    for i in range(len(m_steps) - 1)
                ],
            },
            "review": review,
            "ip_clearance": "proprietary_formalization",
        }
    )
    translations.append(
        _human_tr(
            "MTH-100001", "1.0.0", "label",
            "Método de análisis de carta y evaluación frente a guía en ImageQA",
            "ImageQA chart analysis and guide evaluation method",
        )
    )
    translations.append(
        _human_tr(
            "MTH-100001", "1.0.0", "summary",
            "Flujo estándar de ImageQA con compuerta de ROI manual antes de analizar y evaluar guía.",
            "Standard ImageQA workflow enforcing manual ROI gate before analysis and guide evaluation.",
        )
    )

    return entities, translations, claims


def _scientific_raw_entities_and_translations(
    cap_by_tool: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    review = {
        "reviewer": "jose",
        "reviewed_at": "2026-12-13T21:10:00Z",
        "verification_level": "verified",
    }
    claims = [
        {
            "claim_id": "CLM-200001",
            "chunk_id": None,
            "claim_kind": "precondition",
            "canonical_lang": "en",
            "statement": "Linear scientific RAW export requires audited capture conditions and a validated develop recipe.",
            "formal": {"required_vars": ["raw.capture_conditions_audited", "raw.develop_recipe_audited"]},
            "locator": "Scientific RAW Machine Pipeline Specification §3.1",
            "verification_level": "verified",
        }
    ]
    entities: list[dict[str, Any]] = [
        {
            "entity_id": "RUL-200001",
            "kind": "rule",
            "slug": "scientific_raw_recipe_audit_gate",
            "version": "1.0.0",
            "canonical_lang": "en",
            "status": "reviewed",
            "visibility": "licensed",
            "exposure": "eval_only",
            "app_ids": ["scientific_raw"],
            "product_modules": ["core_science"],
            "domains": ["radiometry", "colorimetry"],
            "label": "Scientific RAW develop recipe audit gate",
            "summary": "Requires develop recipe and capture condition audits before linear export.",
            "body": {
                "scope": "safety",
                "predicate": {
                    "op": "and",
                    "args": [
                        {"op": "eq", "var": "raw.capture_conditions_audited", "value": True},
                        {"op": "eq", "var": "raw.develop_recipe_audited", "value": True},
                    ],
                },
                "on_true": "allow_linear_scientific_export",
                "on_false": "block_unaudited_export",
                "on_unknown": "block",
                "severity": "block",
                "message_key": "raw.rule.audit_gate",
                "message_template": "Capture conditions and develop recipe must be audited before export.",
                "std_entity": None,
                "grounds": ["CLM-200001"],
            },
            "review": review,
            "ip_clearance": "proprietary_formalization",
        },
        {
            "entity_id": "GOL-200001",
            "kind": "goal",
            "slug": "scientific_raw_linear_develop_and_export",
            "version": "1.0.0",
            "canonical_lang": "en",
            "status": "reviewed",
            "visibility": "licensed",
            "exposure": "full",
            "app_ids": ["scientific_raw"],
            "product_modules": ["core_science"],
            "domains": ["radiometry", "colorimetry"],
            "label": "Develop and export linear scientific RAW image",
            "summary": "Load RAW capture, calibrate WB and tone from chart, audit conditions and recipe, and export linear output.",
            "body": {
                "app_id": "scientific_raw",
                "intent_keywords": ["scientific raw", "linear export", "white balance", "tone", "develop"],
                "example_requests": ["Calibrate WB and tone from chart and export linear TIFF in Scientific RAW"],
                "required_context": {"raw.capture_loaded": True},
                "output_kinds": ["linear_tiff"],
            },
            "review": review,
            "ip_clearance": "proprietary_formalization",
        },
    ]
    steps = [
        {
            "step_id": "sr01_load",
            "step_kind": "capability",
            "intent": "Load RAW capture file",
            "capability_any_of": [cap_by_tool["load_raw_file"]],
            "effects": [{"var": "raw.capture_loaded", "set": True}],
        },
        {
            "step_id": "sr02_wb",
            "step_kind": "capability",
            "intent": "Calibrate white balance from chart",
            "capability_any_of": [cap_by_tool["apply_chart_wb"]],
            "guard": {"op": "eq", "var": "raw.capture_loaded", "value": True},
            "effects": [{"var": "raw.wb_calibrated", "set": True}],
        },
        {
            "step_id": "sr03_tone",
            "step_kind": "capability",
            "intent": "Calibrate tonal curve from chart",
            "capability_any_of": [cap_by_tool["apply_chart_tone"]],
            "guard": {"op": "eq", "var": "raw.capture_loaded", "value": True},
            "effects": [{"var": "raw.tone_calibrated", "set": True}],
        },
        {
            "step_id": "sr04_audit_cap",
            "step_kind": "capability",
            "intent": "Audit capture conditions",
            "capability_any_of": [cap_by_tool["audit_capture_conditions"]],
            "guard": {"op": "eq", "var": "raw.capture_loaded", "value": True},
            "effects": [{"var": "raw.capture_conditions_audited", "set": True}],
        },
        {
            "step_id": "sr05_audit_rec",
            "step_kind": "capability",
            "intent": "Audit develop recipe",
            "capability_any_of": [cap_by_tool["audit_develop_recipe"]],
            "guard": {"op": "eq", "var": "raw.wb_calibrated", "value": True},
            "effects": [{"var": "raw.develop_recipe_audited", "set": True}],
        },
        {
            "step_id": "sr06_export",
            "step_kind": "capability",
            "intent": "Develop and export linear scientific output",
            "capability_any_of": [cap_by_tool["develop_and_export"]],
            "guard": {
                "op": "and",
                "args": [
                    {"op": "eq", "var": "raw.capture_conditions_audited", "value": True},
                    {"op": "eq", "var": "raw.develop_recipe_audited", "value": True},
                ],
            },
            "effects": [{"var": "raw.linear_export_completed", "set": True}],
        },
    ]
    entities.append(
        {
            "entity_id": "MTH-200001",
            "kind": "method",
            "slug": "method_scientific_raw_linear_export",
            "version": "1.0.0",
            "canonical_lang": "en",
            "status": "reviewed",
            "visibility": "licensed",
            "exposure": "full",
            "app_ids": ["scientific_raw"],
            "product_modules": ["core_science"],
            "domains": ["radiometry", "colorimetry"],
            "label": "Scientific RAW linear develop and export method",
            "summary": "Audited linear RAW processing workflow from RAW ingestion to linear export.",
            "body": {
                "goal_entity": "GOL-200001",
                "applicability": {"op": "eq", "var": "raw.capture_loaded", "value": True},
                "exclusions": [],
                "origin": "curated",
                "min_autonomy": "reversible",
                "steps": steps,
                "edges": [
                    {
                        "src_step": steps[i]["step_id"],
                        "dst_step": steps[i + 1]["step_id"],
                        "condition": None,
                        "edge_kind": "seq",
                    }
                    for i in range(len(steps) - 1)
                ],
            },
            "review": review,
            "ip_clearance": "proprietary_formalization",
        }
    )

    translations = [
        _human_tr(
            "RUL-200001", "1.0.0", "label",
            "Compuerta de auditoría de receta en Scientific RAW",
            "Scientific RAW develop recipe audit gate",
        ),
        _human_tr(
            "RUL-200001", "1.0.0", "summary",
            "Exige auditar condiciones de captura y receta de revelado antes de exportar.",
            "Requires develop recipe and capture condition audits before linear export.",
        ),
        _human_tr(
            "RUL-200001", "1.0.0", "message_template",
            "Las condiciones de captura y la receta deben auditarse antes de exportar.",
            "Capture conditions and develop recipe must be audited before export.",
        ),
        _human_tr(
            "GOL-200001", "1.0.0", "label",
            "Revelar y exportar imagen RAW lineal científica",
            "Develop and export linear scientific RAW image",
        ),
        _human_tr(
            "GOL-200001", "1.0.0", "summary",
            "Cargar captura RAW, calibrar balance de blancos y tono, auditar y exportar salida lineal.",
            "Load RAW capture, calibrate WB and tone from chart, audit conditions and recipe, and export linear output.",
        ),
        _human_tr(
            "MTH-200001", "1.0.0", "label",
            "Método de revelado lineal y exportación en Scientific RAW",
            "Scientific RAW linear develop and export method",
        ),
        _human_tr(
            "MTH-200001", "1.0.0", "summary",
            "Flujo lineal auditado desde carga RAW hasta exportación científica.",
            "Audited linear RAW processing workflow from RAW ingestion to linear export.",
        ),
    ]
    return entities, translations, claims


def build_m9_multiapp_bundle() -> tuple[dict[str, Any], StateVocabulary]:
    """Combine camera_calibration (M5) + imageqa_evo + scientific_raw into one release bundle."""
    base_bundle, _m, base_vocab = build_m5_reference_bundle()

    iq_vars, iq_caps, iq_cap_map, iq_vocab = _rebased_app_caps(
        IMAGEQA_MANIFEST, IMAGEQA_VOCAB, cap_offset=100000
    )
    iq_ents, iq_trs, iq_clms = _imageqa_entities_and_translations(iq_cap_map)

    sr_vars, sr_caps, sr_cap_map, sr_vocab = _rebased_app_caps(
        SCIENTIFIC_RAW_MANIFEST, SCIENTIFIC_RAW_VOCAB, cap_offset=200000
    )
    sr_ents, sr_trs, sr_clms = _scientific_raw_entities_and_translations(sr_cap_map)

    combined_vocab = StateVocabulary(
        [
            *[base_vocab.get(n) for n in base_vocab.names()],
            *[iq_vocab.get(n) for n in iq_vocab.names()],
            *[sr_vocab.get(n) for n in sr_vocab.names()],
        ]
    )

    glossary = default_m9_glossary()
    bundle = {
        "release_id": "2026.12.13-m9-multiapp",
        "channel": "production",
        "capability_digest": base_bundle["capability_digest"],
        "required_user_langs": ["es"],
        "entities": [
            *base_bundle["entities"],
            *iq_vars,
            *iq_caps,
            *iq_ents,
            *sr_vars,
            *sr_caps,
            *sr_ents,
        ],
        "relations": [
            *base_bundle["relations"],
            {"src_id": "MTH-100001", "rel_type": "implements_goal", "dst_id": "GOL-100001", "attrs": {}},
            {"src_id": "MTH-200001", "rel_type": "implements_goal", "dst_id": "GOL-200001", "attrs": {}},
        ],
        "claims": [*base_bundle["claims"], *iq_clms, *sr_clms],
        "translations": [*base_bundle["translations"], *iq_trs, *sr_trs],
        "glossary": glossary.to_bundle_rows(),
    }
    return bundle, combined_vocab


def main() -> int:
    bundle, _vocab = build_m9_multiapp_bundle()
    DEFAULT_OUT_M9_BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUT_M9_BUNDLE.write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"Exported M9 multi-app bundle to {DEFAULT_OUT_M9_BUNDLE} "
        f"(entities={len(bundle['entities'])}, claims={len(bundle['claims'])}, "
        f"translations={len(bundle['translations'])}, glossary={len(bundle['glossary'])})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
