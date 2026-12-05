# JARVIS 2.0 — Personal AI Operating System

Local-first assistant for Windows, built around a Python/FastAPI backend, React/TypeScript UI, Tauri 2 desktop shell and SQLite. Current work is **Phase 0 — Foundation**. Product features are not implemented.

## Phase 0 status

The foundation is being prepared. Until the Python, Node.js and Rust toolchains are available and checks run successfully, runtime and test status must be reported as **NOT VERIFIED**.

## Requirements (Windows)

- Python **3.12** (python.org installer with "Add python.exe to PATH", or `winget install Python.Python.3.12`)
- Node.js **LTS** 22.12+ (`winget install OpenJS.NodeJS.LTS`)
- Git
- Rust toolchain + Tauri 2 prerequisites — only for the optional desktop shell

## Setup, run, test (PowerShell, from the repository root)

```powershell
Set-ExecutionPolicy -Scope Process Bypass   # once per terminal
.\scripts\setup.ps1   # creates backend\.venv, installs dependencies, creates config\config.toml
.\scripts\test.ps1    # backend pytest + frontend vitest + TypeScript check
.\scripts\dev.ps1     # starts backend (port 8000) and frontend (port 1420), opens the browser
```

- Backend health: `http://127.0.0.1:8000/api/v1/health`
- UI: `http://127.0.0.1:1420` — shows "Backend online"; stop the backend window and reload → "Backend unavailable".
- Desktop shell (optional, needs Rust): with the backend running, `cd frontend; npm run tauri -- dev`.
- Local database and logs: `JARVIS_DATA_DIR` (default `.jarvis-data` in the repository root, git-ignored). Relative paths are resolved from the repository root.

CI (`.github/workflows/ci.yml`) runs the backend tests on Ubuntu and Windows, the frontend tests and build, and a gitleaks secret scan on every push.

## Project documents

- [Document index](docs/README.md)
- [Master Blueprint](docs/MASTER_BLUEPRINT.md)
- [Master Architecture](docs/MASTER_ARCHITECTURE.md)
- [Phase 0 specification](docs/PHASE_0_SPEC.md)
- [Project structure](docs/PROJECT_STRUCTURE.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)
- [Decision log](docs/CHANGELOG_DECISIONS.md)

## Security and data

Do not add credentials to the repository. CG-1 is open: do not process real client passports, biometrics or sensitive client personal data. Use synthetic data only.
