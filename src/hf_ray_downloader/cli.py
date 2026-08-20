from __future__ import annotations

import json
from pathlib import Path

import typer

from .config import load_config
from .manifest import build_manifest
from .orchestrator import load_manifest, run_download, save_manifest
from .worker import token_from_environment

app = typer.Typer(no_args_is_help=True, help="Distributed Hugging Face downloader on Ray")


@app.command("manifest")
def create_manifest(
    config_path: Path = typer.Option(..., "--config", exists=True, dir_okay=False),
    output: Path = typer.Option(Path("manifest.json"), "--output"),
) -> None:
    config = load_config(config_path)
    manifest = build_manifest(config, token_from_environment())
    save_manifest(manifest, output)
    typer.echo(
        json.dumps(
            {
                "manifest": str(output),
                "revision": manifest.resolved_revision,
                "files": len(manifest.entries),
                "bytes": manifest.total_bytes,
            },
            ensure_ascii=False,
        )
    )


@app.command("run")
def run(
    config_path: Path = typer.Option(..., "--config", exists=True, dir_okay=False),
    manifest_path: Path = typer.Option(..., "--manifest", exists=True, dir_okay=False),
) -> None:
    config = load_config(config_path)
    manifest = load_manifest(manifest_path)
    if manifest.repo_id != config.repo.repo_id:
        raise typer.BadParameter("manifest repo_id does not match config")
    if manifest.repo_type != config.repo.repo_type:
        raise typer.BadParameter("manifest repo_type does not match config")
    if manifest.requested_revision != config.repo.revision:
        raise typer.BadParameter(
            "manifest requested_revision does not match config; use the original config"
        )
    summary = run_download(config, manifest)
    typer.echo(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["failed"]:
        raise typer.Exit(code=2)


if __name__ == "__main__":
    app()
