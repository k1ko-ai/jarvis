# JARVIS 2.0 — Personal AI Operating System

Local-first assistant for Windows, built around a Python/FastAPI backend, React/TypeScript UI, Tauri 2 desktop shell and SQLite. Current work is **Phase 0 — Foundation**. Product features are not implemented.

## Phase 0 status

The foundation is being prepared. Until the Python, Node.js and Rust toolchains are available and checks run successfully, runtime and test status must be reported as **NOT VERIFIED**.

## Requirements

- Python 3.12
- Node.js LTS and npm
- Rust toolchain and the Windows prerequisites listed in the Tauri 2 documentation

## Development

Backend:

```powershell
Copy-Item config/config.example.toml config/config.toml
cd backend
python -m pip install -e '.[dev]'
python -m app.main
```

Frontend:

```powershell
cd frontend
npm install
npm run dev
```

Desktop shell (with backend running; Tauri starts the Vite dev server):

```powershell
cd frontend
npm run tauri -- dev
```

Run available tests:

```powershell
cd backend
python -m pytest
cd ..\frontend
npm test
```

Backend health endpoint: `http://127.0.0.1:8000/api/v1/health`. Local database and logs are stored under `JARVIS_DATA_DIR` (default `.jarvis-data`, ignored by Git).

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
