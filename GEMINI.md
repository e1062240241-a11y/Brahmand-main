# Brahmand — Gemini & Gravitas Workspace Rules

When executing coding tasks in this repository, follow the **Gravitas** workflow in `.agents/skills/gravitas/SKILL.md` alongside project architecture notes in `AGENTS.md`.

## Gravitas Non-Negotiable Invariants
1. **Ground before mutating** — read target files, tests, and call sites before editing.
2. **Stay in declared scope** — keep edits strictly within the task scope; do not make unrelated refactors.
3. **Completion needs fresh evidence** — run the relevant project checks after the final edit and cite the observed output.
4. **Never exact-retry a failure** — change diagnosis, context, or strategy before retrying a failed command or approach.
5. **Satisfy all requirements** — verify every requested behavior before reporting done.
6. **State uncertainty honestly** — mark anything unverified explicitly instead of claiming a pass.

## Planning Depth
Use `gravitas decide --signals '{...}'` (or equivalent risk assessment) to scale effort:
- `direct`: localized, trivial change
- `compact`: multi-file or dependent changes
- `deep`: security, migrations, schema/deployment, or broad blast radius

## Brahmand Project Verification
- **Frontend (Expo / React Native / TypeScript):**
  `cd frontend && npx tsc --noEmit`
- **Backend (FastAPI / Python 3.14 `.venv`):**
  `cd backend && .venv/bin/python -m py_compile <changed_files>` and relevant `pytest` / endpoint checks

## Skills Installed
- `.agents/skills/gravitas/SKILL.md` — core Gravitas reliability workflow
- `.agents/skills/gravitas-highstakes/SKILL.md` — high-risk / production changes
- `.agents/skills/gravitas-python/SKILL.md` — Python / FastAPI checks
- `.agents/skills/gravitas-typescript/SKILL.md` — TypeScript / React Native checks
