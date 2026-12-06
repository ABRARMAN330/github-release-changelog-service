# GitHub Release & Changelog Service

A FastAPI backend service that fetches recent commits from a public GitHub repository (or accepts a commit payload directly), groups Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, etc.), and outputs structured Markdown release notes.

## Features
- **GitHub Commit Ingestion:** Parses repository URLs or `owner/repo` slugs and fetches recent commits from the GitHub REST API.
- **Direct Commit Mode:** Accepts custom commit lists so you can generate changelogs offline or in tests.
- **Conventional Commit Grouping:** Organizes commits into sections like **Features**, **Bug Fixes**, **Documentation**, and **Maintenance**, preserving optional scopes like `feat(api):`.
- **Health & OpenAPI Docs:** Includes `/health` and automatic interactive Swagger docs at `/docs`.

## Run Locally
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
