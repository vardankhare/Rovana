# ROVANA — DAY 13, PHASE 7C-4: BASELINE ARTIFACT RISK RESOLUTION & FINAL PUSH SAFETY
**Date:** November 27, 2026  
**Branch:** `day6/phase1-baseline`  
**HEAD:** `0d75ab7` (`chore: establish Day 1-5 baseline checkpoint before Phase 1 upgrades`)  
**Remote Configured:** `<none>` (Read-only audit complete; zero commits, zero pushes, zero deletions, zero history rewrites, zero remote additions, zero workflow executions)  
**Live Database:** [backend/app/rovana.db](file:///c:/Avishkar%20Project/backend/app/rovana.db) untouched (`PRAGMA integrity_check = [('ok',)]`, `PRAGMA foreign_key_check = []`, `alembic_version = [('a1f3c5d7e901',)]`)

---

## 1. Investigation of Phase 7C-3 Exit Code `1`

- **Reconstructed Command (`Phase 7C-3`):**
  `git ls-files poster smart_phone_case screenshots; git status --short poster smart_phone_case screenshots; git check-ignore -v poster smart_phone_case screenshots`
- **Isolated Subcommand Exit Codes Measured Empirically:**
  - `git ls-files poster smart_phone_case screenshots | Measure-Object -Line`: **`64` tracked files**, `exit code = 0`.
  - `git status --short poster smart_phone_case screenshots`: clean output, `exit code = 0`.
  - `git check-ignore -v poster smart_phone_case screenshots`: empty output, **`exit code = 1`**.
- **Root Cause Determination:** Per Git's `git-check-ignore` specification, `git check-ignore` returns `0` **only** when one or more provided paths match an exclude/ignore rule, returns **`1`** when **none** of the specified paths are ignored, and returns `128` on syntax/fatal error.
- **Conclusion:** This exit code `1` is **expected Git behaviour** confirming an **actual repository hygiene condition**: all 64 files under `poster/`, `smart_phone_case/`, and `screenshots/` are **NOT** ignored by `.gitignore` — they are already committed and tracked inside baseline commit `0d75ab7`. (`screenshots/` is excluded from Docker contexts via `.dockerignore`, whereas `.gitignore` ignores none of `poster/`, `smart_phone_case/`, `screenshots/`, `*.docx`, or `*.pdf`.)

---

## 2. Category E Baseline Artifact Inventory & Risk Audit

All **71 Category E baseline-tracked files** (`~27,168.9 KB` / `~26.5 MB`) are already committed in `0d75ab7` (out of `163` total tracked files in `0d75ab7`):

| File / Directory Group | Count | Size | PII / Credentials / DB Assessment | Essential to Rovana App/CI? | Recommendation |
| :--- | :---: | :---: | :--- | :---: | :--- |
| `ROVANA PROJECT WORKBOOK.docx` | 1 | `1,540.5 KB` | No credentials or DB rows; **`docProps/core.xml` embeds personal author/modifier full name** + Windows/doc prose (`password` mentions SMTP docs). | No | **EXCLUDE FROM NEW CLEAN REPO** (strip/avoid public push) |
| `ROVANA PROJECT WORKBOOK.pdf` | 1 | `1,043.1 KB` | No credentials or DB rows; metadata shows `Author='python-docx'`, `Microsoft® Word 2024` (numeric regex hits were PDF object offsets). | No | **EXCLUDE FROM NEW CLEAN REPO** |
| `ROVANA_PROJECT_WORKBOOK.docx` & `.md` | 2 | `101.7 KB` | `Author='python-docx'`; generic documentation prose (`user@domain.com`, `SMTP_PASSWORD` mention); zero live secrets/DB data. | No | **EXCLUDE FROM NEW CLEAN REPO** |
| `capture_screenshots.py` | 1 | `1.8 KB` | Selenium helper saving screenshots to local path `c:/Avishkar Project/screenshots/`. No credentials or DB rows; superseded by Playwright `frontend/e2e/`. | No | **EXCLUDE FROM NEW CLEAN REPO** |
| `generate_docx.py` & `generate_docx_with_images.py` | 2 | `81.7 KB` | DOCX generator scripts referencing env-var identifier `SMTP_PASSWORD` in text output only. Zero live credentials/DB data. | No | **EXCLUDE FROM NEW CLEAN REPO** |
| `poster/` (`*.png`, `*.html`, `*.docx`, `*.pptx`, `*.py`) | 18 | `13,938.2 KB` | Competition posters (including earlier `REVONA_*` draft variants); base64 PNG strings inside HTML; `core.xml` = `'python-docx'`. Zero credentials/DB rows. | No | **EXCLUDE FROM NEW CLEAN REPO** (~13.6 MB binary bloat) |
| `screenshots/` (`*.png`) | 35 | `10,162.6 KB` | Early Day 1–5 UI & Leaflet tile PNG captures. Excluded in `.dockerignore`; not ignored in `.gitignore`. Zero credentials/DB records. | No | **EXCLUDE FROM NEW CLEAN REPO** (~9.9 MB binary bloat) |
| `smart_phone_case/` (`*.stl`, `*.scad`, `*.obj`, `*.mtl`, `.md`, `.html`, `.py`) | 11 | `299.3 KB` | **Completely unrelated hardware project** (*AeroShield Qi-PowerGuard Pro* camera shutter phone case); mentions `"cryptographic handshake token"` in hardware spec text and local `c:\Avishkar Project\smart_phone_case\` path. Zero Rovana credentials/DB rows. | **NO (Unrelated Project)** | **EXCLUDE FROM NEW CLEAN REPO** / **MANUAL REVIEW** |

---

## 3. Git History Exposure Assessment (`git log --all`)

- **Local History Scope:** Single baseline commit `0d75ab7` (`master` & `day6/phase1-baseline`), containing `163` distinct committed paths.
- **Sensitive Path Check Across Full History (`HISTORY_SENSITIVE_OR_DB_PATHS`):** Only `.env.example` (safe placeholder template). Zero `.env`, `rovana.db*`, `.sqlite*`, `backups/*`, `.pem`, `.key`, or private secret files have **ever** been committed in Git history.
- **Obsolete Artifacts Remaining in Historical Commit `0d75ab7`:**
  - Deleted in working tree (`D`) yet present inside `0d75ab7`: `frontend/src/components/Car3DViewer.tsx` and 7 `frontend/public/draco/*` files (including ~478 KB WASM decoders).
  - All `71` Category E files (`~26.5 MB` including `poster/`, `screenshots/`, `smart_phone_case/` unrelated CAD/hardware files, Windows local paths, and `ROVANA PROJECT WORKBOOK.docx` `core.xml` author metadata).
- **Private vs Public Exposure Conclusion:**
  - **Private Repository:** Existing history in `0d75ab7` contains zero live database files or API secrets and is safe for **private** repository pushing if archival continuity is desired.
  - **Public Repository:** Because `0d75ab7` contains personal DOCX metadata (`core.xml`), unrelated `smart_phone_case/` hardware assets, local filesystem paths, and ~27 MB of competition binary media/Draco WASM blobs, a **clean new repository** containing strictly curated code/CI/docs is substantially cleaner and safer for any public visibility.

---

## 4. GitHub Actions Supply-Chain Audit

Audited every external reference inside [ci-deployment-verification.yml](file:///c:/Avishkar%20Project/.github/workflows/ci-deployment-verification.yml):
- **GitHub Actions Used:**
  - `actions/checkout@v4` (official GitHub first-party action, major tag)
  - `actions/setup-python@v5` (official GitHub first-party action, major tag)
  - `actions/setup-node@v4` (official GitHub first-party action, major tag)
- **Container Base Images:** `postgres:16-alpine` (CI service & Compose), `nginx:1.27-alpine` (Compose), `python:3.14-slim` (`backend/Dockerfile`), `node:24-alpine` (`frontend/Dockerfile`).
- **Risk Evaluation:** Mutable major version tags (`@v4`, `@v5`) theoretically allow upstream tag replacement compared to full 40-char immutable commit SHAs. However, because all 3 actions are official GitHub-maintained `actions/*` repos, `permissions` is strictly `contents: read`, `${{ secrets.* }}` is unused, and Job 3 rejects external fork PRs (`fork == false`), residual supply-chain risk for an initial private CI run is **low**.
- **Classification of Recommended Hardening:**
  - Pinning `actions/*` to immutable 40-char commit SHAs + `persist-credentials: false` on `actions/checkout` + `if: failure()` Compose log capture are **optional post-activation/public-repo hardening improvements** (not mandatory blockers for initial private CI testing).

---

## 5. Final Repository Strategy Comparison & Recommendation

| Evaluation Dimension | Option A: Push Existing `day6/phase1-baseline` to **Private** GitHub Repo | Option B: Clean New Repository with Strictly Curated Files (Categories A–C) |
| :--- | :--- | :--- |
| **Security & PII Exposure** | Safe **only while strictly Private** (`0d75ab7` holds DOCX author metadata & local paths; zero DB/secrets). | **Best:** Zero DOCX personal metadata, zero local script paths, zero accidental hardware artifacts; safe for private or public use. |
| **Historical Artifact Bloat** | Carries ~26.5 MB Category E media + deleted Draco WASM blobs permanently inside `0d75ab7`. | Zero dead blobs; clean repository clone size and fast CI checkout. |
| **Ease of CI Activation** | Simplest (`git add` curated changes on existing branch + attach private origin + push). | Clean initialization (copy curated Categories A–C + `master`/`main` initial commit, no history rewrite on original local workspace needed). |
| **Preservation of Days 6–13 Work** | Preserves all Days 6–13 work + Day 1–5 baseline `0d75ab7`. | Preserves 100% of Days 6–13 source, tests, CI, deployment configs & reports without altering existing local workspace. |
| **Primary Risk** | Accidental repo visibility toggle to Public later would expose `0d75ab7` workbook metadata & unrelated hardware files. | Separates Day 1–5 pre-baseline commit `0d75ab7` from new repository history (harmless when old local workspace remains backed up). |

- **Explicit Recommendation:** Adopt **Option B (Clean Curated Repository)** whenever public sharing or long-term engineering cleanliness is intended; select **Option A** **strictly with Private repository visibility** only if preserving commit `0d75ab7` directly in GitHub history is explicitly required. Do not force-push or rewrite history recklessly without backing up first.

---

## 6. Local Read-Only Verification & Activation Blockers

- **Local Checks Executed in Phase 7C-4 (Read-Only):**
  - `git ls-files poster smart_phone_case screenshots`: `64` tracked paths (`exit 0`)
  - `git status --short poster smart_phone_case screenshots`: `exit 0`
  - `git check-ignore -v poster smart_phone_case screenshots`: `exit 1` (confirmed expected non-ignored status)
  - `git log --all --oneline`: single commit `0d75ab7`, `163` paths in history, `0` `.env`/`.db` files committed
  - Category E artifact scan across all `71` files (`~27,168.9 KB`): verified zero credentials or database dumps; confirmed `docProps/core.xml` author metadata in `ROVANA PROJECT WORKBOOK.docx` and unrelated hardware specification in `smart_phone_case/`
  - Live `backend/app/rovana.db`: untouched (`PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`, `alembic_version = a1f3c5d7e901`)
- **Explicit Activation Blockers Before Remote CI Run:**
  1. **Decision Required from User:** Choose **Option B (clean curated repository — recommended)** or **Option A (private repository only keeping `0d75ab7`)**.
  2. **Explicit Commit & Remote Authorization:** Create curated commit(s) (excluding `.env`, `rovana.db*`, `backups/`), configure a trusted GitHub remote, and push branch (`day6/phase1-baseline` or curated `main`) for first remote workflow verification.
