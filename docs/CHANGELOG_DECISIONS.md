# JARVIS 2.0 — Decision Log

Format: `ID — date — decision — status — source`. Add new decisions at the bottom; never rewrite old entries (supersede them instead).

| ID | Date | Decision | Status | Source |
|----|------|----------|--------|--------|
| D-00 | 2026-11-30 | MASTER_BLUEPRINT.md is the highest-authority document; detailed docs implement it | Accepted | Owner |
| D-01 | 2026-11-30 | Shared Execution Core is built at the start of Phase 4. Every execution-dependent agent and module (Windows, File, Research, Browser, Business reports, Task Engine, Automation) uses it. Separate execution engines are forbidden | Accepted | Owner (R1) |
| D-02 | 2026-11-30 | L3 is an autonomy mode, not a risk level. Action risk level, permission and autonomy mode are separate concepts. L4 always pauses and requires the owner's explicit approval in every mode, including L3, and this cannot be configured away | Accepted | Owner (R2) |
| CG-1 | 2026-11-30 | Client personal data compliance gate. No assumptions approved. Real client passports, biometric and sensitive personal data must not be processed. Synthetic data only. Must be resolved before Phase 5 handles client documents | **OPEN** | Owner (R3) |
| D-03 | 2026-11-30 | R4–R8 from BLUEPRINT_ALIGNMENT accepted by default (employee analysis on work facts only; security audit in Phase 12; fallback policy defaults; separate browser profile; proactive brief without autonomous actions) | Accepted | Architect, owner did not object |
| D-04 | 2026-11-30 | Phase 0 = foundation only: no DB, auth, AI or product screens (PHASE_0_SPEC.md §4) | Accepted | Architect per Blueprint §15 |
| D-05 | 2026-12-02 | At the owner's explicit direction, Phase 0 includes a minimal SQLite bootstrap and minimal Tauri 2 shell. This supersedes D-04 only for the database bootstrap and desktop shell. No ORM/migrations, auth, AI, product screens, sidecar, tray, hotkeys or Windows automation are added to Phase 0 | Accepted | Owner |
| D-06 | 2026-12-05 | Phase 0 review fixes: backend uses its own virtual environment `backend/.venv` (created by `scripts/setup.ps1`); relative config/data paths resolve from the repository root; `log_level` is honoured; FastAPI lifespan replaces deprecated startup events; redaction covers card (Luhn), IBAN (mod-97), high-entropy strings and sensitive keys; GitHub Actions CI (backend Ubuntu+Windows, frontend, gitleaks) is the evidence source for P0-6 until the owner runs tests locally | Accepted | Review (Claude), owner request |
