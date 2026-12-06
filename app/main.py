from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title="GitHub Release & Changelog Service",
    version="1.0.0",
    description="Fetches repository commits or accepts commit lists and generates grouped Markdown release notes.",
)

PREFIX_MAP: dict[str, str] = {
    "feat": "Features",
    "fix": "Bug Fixes",
    "docs": "Documentation",
    "refactor": "Refactoring",
    "perf": "Performance",
    "test": "Tests",
    "chore": "Maintenance",
}

CONVENTIONAL_RE = re.compile(
    r"^(?P<type>[a-zA-Z]+)(?:\((?P<scope>[^)]+)\))?!?:\s*(?P<desc>.+)$"
)


class CommitInput(BaseModel):
    message: str = Field(..., min_length=1, examples=["feat(api): add release notes endpoint"])
    sha: str | None = Field(default=None, examples=["a1b2c3d"])


class ReleaseRequest(BaseModel):
    repo_url: str | None = Field(
        default=None,
        examples=["https://github.com/tiangolo/fastapi"],
    )
    version: str = Field(default="Unreleased", examples=["v1.0.0"])
    limit: int = Field(default=30, ge=1, le=100)
    commits: list[CommitInput] | None = None


class ReleaseResponse(BaseModel):
    version: str
    generated_at: str
    total_commits: int
    grouped_counts: dict[str, int]
    markdown: str


def parse_repo_slug(repo_url: str) -> tuple[str, str]:
    cleaned = repo_url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4]

    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", cleaned):
        owner, repo = cleaned.split("/", 1)
        return owner, repo

    parsed = urlparse(cleaned)
    parts = [p for p in parsed.path.split("/") if p]
    if parsed.netloc.lower() in {"github.com", "www.github.com"} and len(parts) >= 2:
        return parts[0], parts[1]

    raise ValueError("Provide a valid GitHub repository URL or 'owner/repo' string.")


async def fetch_github_commits(owner: str, repo: str, limit: int) -> list[CommitInput]:
    url = f"https://api.github.com/repos/{owner}/{repo}/commits"
    params = {"per_page": limit}
    headers = {"Accept": "application/vnd.github+json"}

    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(url, params=params, headers=headers)

    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="GitHub repository not found or private.")
    if response.status_code == 403:
        raise HTTPException(
            status_code=429,
            detail="GitHub API rate limit reached. Try again later or pass commits directly.",
        )
    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"GitHub API error ({response.status_code}).",
        )

    payload: Any = response.json()
    items: list[CommitInput] = []
    for entry in payload:
        first_line = entry.get("commit", {}).get("message", "").splitlines()[0].strip()
        if first_line:
            sha_full = entry.get("sha", "")
            items.append(CommitInput(message=first_line, sha=sha_full[:7] if sha_full else None))
    return items


def categorize_commit(message: str) -> tuple[str, str]:
    first_line = message.strip().splitlines()[0]
    match = CONVENTIONAL_RE.match(first_line)
    if not match:
        return "Other Changes", first_line

    commit_type = match.group("type").lower()
    scope = match.group("scope")
    desc = match.group("desc").strip()
    section = PREFIX_MAP.get(commit_type, "Other Changes")

    formatted = f"**{scope}:** {desc}" if scope else desc
    return section, formatted


def build_markdown(version: str, commits: list[CommitInput]) -> tuple[str, dict[str, int]]:
    grouped: dict[str, list[str]] = {}
    counts: dict[str, int] = {}

    for item in commits:
        section, formatted_msg = categorize_commit(item.message)
        sha_suffix = f" (`{item.sha}`)" if item.sha else ""
        grouped.setdefault(section, []).append(f"- {formatted_msg}{sha_suffix}")
        counts[section] = counts.get(section, 0) + 1

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    lines = [f"## {version} ({date_str})", ""]

    preferred_order = [
        "Features",
        "Bug Fixes",
        "Performance",
        "Refactoring",
        "Documentation",
        "Tests",
        "Maintenance",
        "Other Changes",
    ]

    ordered_sections = [s for s in preferred_order if s in grouped] + [
        s for s in grouped if s not in preferred_order
    ]

    if not ordered_sections:
        lines.append("_No commits found to generate release notes._")
    else:
        for section in ordered_sections:
            lines.append(f"### {section}")
            lines.extend(grouped[section])
            lines.append("")

    return "\n".join(lines).strip() + "\n", counts


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/changelog/generate", response_model=ReleaseResponse)
async def generate_changelog(payload: ReleaseRequest) -> ReleaseResponse:
    if payload.commits:
        commits = payload.commits
    elif payload.repo_url:
        try:
            owner, repo = parse_repo_slug(payload.repo_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        commits = await fetch_github_commits(owner, repo, payload.limit)
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide either 'repo_url' or a non-empty 'commits' list.",
        )

    markdown, counts = build_markdown(payload.version, commits)
    return ReleaseResponse(
        version=payload.version,
        generated_at=datetime.now(timezone.utc).isoformat(),
        total_commits=len(commits),
        grouped_counts=counts,
        markdown=markdown,
    )
