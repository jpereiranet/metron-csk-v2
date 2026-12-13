# Cross-Application Standard: UI Internationalization, `ui_id` Contract & Manifest Alignment

**Status:** Normative (Metron CSK v2 cross-application contract)  
**Applies to:** `camera_calibration`, `imageqa_evo`, `raw_machine`, and all PySide6 / PyQt6 / Python desktop or studio applications connected to Metron CSK v2.

---

## 1. Purpose {#purpose}

Every Metron-connected laboratory application shares one standard so that:

1. **Agents, playbooks, help manuals, and MCP manifests never break when the GUI language changes.**
2. **Every visible UI element** (tab, menu, action, button, parameter label, tooltip, group box, table column, dialog, status/guidance banner) has **one immutable `ui_id`** plus **canonical English (`en`) source text** and version-controlled translations (starting with Spanish `es`).
3. **Human users can switch languages live at runtime** (or via `--lang` / persisted `QSettings`) using the official Qt Linguist standard (`.ts` XML + compiled `.qm` + `QTranslator` + `QEvent.LanguageChange`).
4. **Automated drift checks** verify parity between code (`QCoreApplication.translate` / `tr_ui`), `.ts`/`.qm` catalogs, `AgentUiHighlighter`, and the `ui_catalog` section exported in each app's MCP capability manifest.

---

## 2. Translation Technology Standard (PySide6 / PyQt6) {#qt_linguist_standard}

All Qt-based Python applications MUST use the **official Qt Linguist workflow**:

1. **Canonical source language in Python code:** English (`en`, BCP-47 tag `"en"`).
   - Aligns with Metron CSK v2's canonical English rule (`AGENTS.md` §3).
   - When the active language is `en`, Qt returns the source string directly with zero `.qm` lookup dependency (even if `.qm` files are missing, `en` works natively).
2. **Qt translation API with explicit `ui_id` disambiguation:**
   - Every UI string MUST go through a thin helper around Qt's standard `QCoreApplication.translate(context, source_text, disambiguation)`:
     ```python
     QCoreApplication.translate(context, en_text, ui_id)
     ```
   - Standard wrapper helper (`tr_ui(context, ui_id, en_text, **kwargs)`):
     - Calls `QCoreApplication.translate(context, en_text, ui_id)`.
     - Never strips `[1.1.1]` section/step numbering if part of structured log blocks, and never translates numbers, units (`K`, `nm`, `%`, `dE`), color space codes (`CIELAB`, `XYZ`, `D50`), or enum keys.
     - Dynamic runtime values MUST use Python `.format(**kwargs)` on named placeholders (e.g., `"Loaded {count} patches from {name}"`), NEVER string concatenation or positional `%s`.
3. **Translation source & binary formats:**
   - Human-editable / tool-editable source: **Qt TS XML (`.ts`)** in `resources/i18n/<app_id>_<lang>.ts` (`TS` version `2.1`).
     - `<context><name>...</name><message><source>en_text</source><comment>ui_id</comment><translation>es_text</translation></message></context>`
     - Note: in Qt TS XML, the 3rd argument of `QCoreApplication.translate(context, source, disambiguation)` maps directly to `<comment>ui_id</comment>` inside `<message>`, making every translation entry uniquely keyed by `(context, source, ui_id)` even when two buttons share the same English label (e.g., `"Load"`, `"Browse..."`, `"Run"`).
   - Runtime compiled binary: **Qt `.qm`** compiled strictly with `pyside6-lrelease` (stored inside package resources `src/<package>/resources/i18n/<app_id>_<lang>.qm` for wheel bundling, or generated reproducibly in build/CI).
4. **Runtime loading & hot-reload (`QTranslator` + `QEvent.LanguageChange`):**
   - `QApplication` installs/removes the `QTranslator` through a shared `TranslationManager`.
   - Switching language installs the new `.qm` (or removes translator for `"en"`), persists preference in `QSettings`, and Qt automatically broadcasts `QEvent.LanguageChange` to all widgets.
   - Every window, panel, dialog, and custom widget with text implements `changeEvent(self, event)` to call `self.retranslate_ui()` (and `Ui_*.retranslateUi(self)` for generated forms) on `QEvent.LanguageChange`.

---

## 3. Unambiguous `ui_id` Specification {#ui_id_specification}

### 3.1 Identifier Grammar

- **Local `ui_id` (inside an app, Qt `<comment>`, `AgentUiHighlighter`, `ui_catalog`):**
  ```text
  <scope>.<element_key>
  ```
  Regex: `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$`

- **Global Metron / Playbook `ui_id` (cross-app):**
  ```text
  <app_id>:<scope>.<element_key>
  ```
  Example: `camera_calibration:raw_target.load_raw_btn`, `imageqa_evo:roi.threshold_spin`

### 3.2 Standard Scopes & Suffix Conventions

- **Scopes (`<scope>`):**
  - Shell / chrome: `main_window.menu.*`, `main_window.tab.*`, `main_window.status.*`, `main_window.dialog.*`
  - Auxiliary dialogs/widgets: `auth_dialog.*`, `widget.<widget_name>.*`
  - Stage / workflow panels: match the stage/panel key registered in `TOOL_TO_UI_TARGET` and manifest `stage` (for `camera_calibration`: `raw_target`, `multicapture`, `cgats_sample`, `uniformity`, `radio_color`, `models`, `analysis`, `refinement`, `tone_curve`, `profiles`, `experiments`, `inspection`).
- **Recommended element suffixes:**
  - Buttons: `*_btn` | Combo boxes: `*_combo` | Spin boxes: `*_spin` | Line edits: `*_edit` | Checkboxes: `*_chk` | Radio buttons: `*_radio` | Tables/trees: `*_table`, `*_tree` | Labels/readouts: `*_label` | Group boxes: `*_group` | Menu items/actions: `action_*` | Tabs: `tab_*` | Dialog/status/help strings: `msg_*`, `title_*`, `status_*`, `tooltip_*`, `col_*`, `opt_*`.

### 3.3 Binding `ui_id` in Qt Code

1. **Widget binding:** Every interactive widget or container attached to a `ui_id` sets both its Qt `objectName` (existing convention) and:
   - Calls `widget.setProperty("ui_id", ui_id)` (or via `bind_ui_id(widget, ui_id)` helper), AND
   - Registers with `AgentUiHighlighter.register(..., element_id=ui_id)` so AI agents can highlight the control visually without relying on translated text.
2. **Translate call:** Always pass `ui_id` as the 3rd `disambiguation` argument:
   ```python
   self.load_raw_btn.setText(tr_ui("RawTargetPanel", "raw_target.load_raw_btn", "Load"))
   self.load_raw_btn.setToolTip(tr_ui("RawTargetPanel", "raw_target.load_raw_btn.tooltip", "Load calibrated or raw target image"))
   ```
3. **Never translate `UserRole` / `itemData` values:**
   - Internal option codes (`"CIE_1931_2"`, `"D50"`, `"poly_3"`, `"icc_v4"`) stored via `combo.addItem(display_text, userData=internal_key)` or `Qt.ItemDataRole.UserRole` MUST stay untranslated ASCII identifiers.
   - Only `display_text` passed to `addItem` / `setItemText` is wrapped in `tr_ui(...)`. When translating an item label, suffix `.opt_<key>` (e.g., `raw_target.debayer_combo.opt_bilinear`).

---

## 4. MCP Capability Manifest `ui_catalog` Contract {#manifest_ui_catalog}

Metron CSK v2's `schemas/capability-manifest.schema.json` optionally includes:

1. **Per-tool linkage (`tools[*].ui_element_ids`):**
   - Array of local `ui_id` strings controlled or highlighted when executing/explaining that MCP tool (populated from `TOOL_TO_UI_TARGET` and panel bindings).
2. **Application UI catalog (`ui_catalog`):**
   ```json
   {
     "default_lang": "en",
     "supported_langs": ["en", "es"],
     "elements": [
       {
         "ui_id": "raw_target.load_raw_btn",
         "context": "RawTargetPanel",
         "stage_key": "raw_target",
         "kind": "action_button",
         "label_en": "Load",
         "translations": {
           "es": "Cargar"
         },
         "mcp_tools": ["load_stage_01_image"],
         "help_anchor": "raw_target_load"
       }
     ]
   }
   ```
- **`capability_digest` invariance:** `compute_capability_digest(tools)` hashes only tool behavioral contracts (`tool_name`, `read_only`, `autonomy`, `idempotent`, `input_schema`, `output_schema`, `reads_writes`, `outputs`, `errors`), so adding translations or UI metadata does NOT create false-positive breaking API diffs while keeping UI metadata validated in the same manifest file.

---

## 5. Playbooks, Metron CSK v2 & Help Manual Rules {#playbooks_and_metron}

1. **Playbooks & Documentation (K3/K4):**
   - Never hardcode raw Spanish menu paths or button labels as sole identifiers.
   - Always cite canonical `ui_id` (e.g. `` `raw_target.load_raw_btn` ``) alongside canonical English label or Metron renderable reference, plus the corresponding MCP capability tool name in `## MCP Automation {#mcp_automation}` where applicable.
   - Example table in playbooks:
     | `ui_id` | Canonical label (`en`) | Spanish (`es`) | MCP Tool / Arg |
     | --- | --- | --- | --- |
     | `raw_target.load_raw_btn` | Load | Cargar | `load_stage_01_image(file_path=...)` |
2. **Automated Agent Guidance:**
   - Agents call `highlight_ui_elements(ui_ids=[...])` or MCP tools using `ui_id` / `tool_name`.
   - When presenting instructions to the user in Spanish or English, Metron / the agent resolves the label from `ui_catalog` matching the user's active language, eliminating GUI/manual translation drift.

---

## 6. Cross-App Implementation Checklist & CI Gates {#checklist}

To adopt this standard in any repository (`camera_calibration`, `imageqa_evo`, `raw_machine`, …):

1. Create `<package>/i18n/` with `tr_ui()`, `TranslationManager` (`QTranslator` + `QSettings`), `bind_ui_id()`, and `.ts` XML sync/check utilities.
2. Add CLI `--lang en|es` and GUI **View -> Language** menu switching (`QEvent.LanguageChange`).
3. Replace all user-visible GUI strings with `tr_ui(context, ui_id, en_text)` and move existing Spanish labels into `resources/i18n/<app_id>_es.ts`.
4. Compile `.qm` with `pyside6-lrelease`.
5. Bind `ui_id` on widgets & `AgentUiHighlighter` / MCP `TOOL_TO_UI_TARGET`.
6. Export `ui_catalog` and `ui_element_ids` in `<app> mcp manifest`.
7. Add `pytest` gates asserting:
   - Zero duplicate `ui_id`s across `context`s.
   - 100% translation completeness for every declared supported language (e.g. `es`) in `.ts` and `.qm`.
   - Live `QTranslator` reload changes visible labels between `en` and `es` without errors.
   - `ui_catalog` matches `TOOL_TO_UI_TARGET` and validates against Metron `capability-manifest.schema.json`.
