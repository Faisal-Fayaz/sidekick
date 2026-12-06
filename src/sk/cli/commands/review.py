"""CLI command: sk review — evidence-backed review of a diff or PR."""

from __future__ import annotations

import json

import typer
from rich.markdown import Markdown

from sk.review.engine import ReviewError, ReviewOptions, review
from sk.review.pack import load_review_pack
from sk.review.schema import fail_on_threshold

from ..approvers import _make_approver
from ..base import _cfg, console

_FAIL_VALUES = ("blocker", "major", "minor", "nit", "never")


review_app = typer.Typer(help="Evidence-backed review and its local feedback")


@review_app.callback(invoke_without_command=True)
def review_cmd(
    ctx: typer.Context,
    base: str = typer.Option("", "--base", help="Review the branch against this base ref"),
    staged: bool = typer.Option(False, "--staged", help="Review staged changes only"),
    commit: str = typer.Option("", "--commit", help="Review one commit"),
    pr: int = typer.Option(0, "--pr", help="Review a pull request (GitHub or Bitbucket)"),
    path: str = typer.Option("", "--path", help="Limit the diff to a path"),
    intent: str = typer.Option(
        "", "--intent", help="State the change intent for the worth-it assessment"
    ),
    assess: bool = typer.Option(False, "--assess", help="Force the advisory worth-it assessment"),
    no_assess: bool = typer.Option(False, "--no-assess", help="Disable the worth-it assessment"),
    post: bool = typer.Option(
        False, "--post", help="Post the review to the PR (errors if unavailable)"
    ),
    no_post: bool = typer.Option(False, "--no-post", help="Never post to the PR"),
    as_json: bool = typer.Option(False, "--json", help="Emit the full report as JSON"),
    sarif: bool = typer.Option(False, "--sarif", help="Emit SARIF 2.1.0 for CI"),
    fail_on: str = typer.Option(
        "", "--fail-on", help="Exit 1 at or above: blocker|major|minor|nit|never (default: pack)"
    ),
    model: str = typer.Option("", "--model", help="Override the review model"),
    max_findings: int | None = typer.Option(None, "--max-findings", help="Cap the finding list"),
    context_lines: int | None = typer.Option(
        None, "--context-lines", help="Evidence context window"
    ),
    explain: bool = typer.Option(False, "--explain", help="Show the merged review pack and exit"),
    check_config: bool = typer.Option(
        False, "--check-config", help="Validate review-pack files and exit"
    ),
    trust_project_rules: bool = typer.Option(
        False,
        "--trust-project-rules",
        help="Load repo-supplied review rules and checks (untrusted by default)",
    ),
    verify: bool = typer.Option(
        False,
        "--verify",
        help="Run fast syntax + configured lint/typecheck checks for the reviewed files",
    ),
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Auto-approve verification commands (only with --verify)"
    ),
    allow: str = typer.Option(
        "", "--allow", help="Auto-approve verification list, e.g. --allow shell:ruff"
    ),
    deny: str = typer.Option("", "--deny", help="Never approve verification commands"),
    disable: list[str] = typer.Option([], "--disable", help="Disable a rule ID (repeatable)"),
    severity: list[str] = typer.Option(
        [], "--severity", help="Override a rule severity as RULE=LEVEL (repeatable)"
    ),
):
    """Review a diff with evidence-backed findings and an advisory worth-it check.

    Defaults to the working tree. Use `--base main` before a PR, `--staged`
    before committing, or `--pr N` to review and (when credentials exist)
    comment on the pull request. Review never edits source files.

    Policy comes from `~/.sidekick/review.toml` and, with
    `--trust-project-rules`, `<repo>/.sidekick/review.toml`. Use `--explain`
    to see the merged policy and `--check-config` to validate it.

    With `--verify`, fast syntax checks and configured lint/typecheck checks
    run for the reviewed files through the normal approval and audit path.
    """
    if ctx.invoked_subcommand is not None:
        return
    if sum(bool(x) for x in (base.strip(), commit.strip(), pr, staged)) > 1:
        console.print("[red]choose one target: --base, --commit, --pr, or --staged[/red]")
        raise typer.Exit(1)
    if assess and no_assess:
        console.print("[red]--assess and --no-assess are mutually exclusive[/red]")
        raise typer.Exit(1)
    if post and no_post:
        console.print("[red]--post and --no-post are mutually exclusive[/red]")
        raise typer.Exit(1)
    if post and not pr:
        console.print("[red]--post only applies to --pr reviews[/red]")
        raise typer.Exit(1)
    if as_json and sarif:
        console.print("[red]--json and --sarif are mutually exclusive[/red]")
        raise typer.Exit(1)
    fail = (fail_on or "").strip().lower()
    if fail and fail not in _FAIL_VALUES:
        console.print("[red]--fail-on must be blocker, major, minor, nit, or never[/red]")
        raise typer.Exit(1)
    if max_findings is not None and max_findings < 1:
        console.print("[red]--max-findings must be at least 1[/red]")
        raise typer.Exit(1)
    if context_lines is not None and context_lines < 0:
        console.print("[red]--context-lines must be zero or greater[/red]")
        raise typer.Exit(1)

    opts = ReviewOptions(
        max_findings=max_findings,
        context_lines=context_lines,
        fail_on=fail,
        assess="always" if assess else "never" if no_assess else "",
        intent=intent,
        model=model,
        post="always" if post else "never" if no_post else "auto",
        session="review",
        trust_project=trust_project_rules,
        verify=verify,
        disable_rules=tuple(disable or ()),
        severity_overrides=tuple(severity or ()),
    )

    if explain or check_config:
        pack = load_review_pack(
            cwd="",
            trust_project=trust_project_rules,
            overrides=opts.pack_overrides(),
        )
        if explain:
            typer.echo(pack.explain())
        if check_config:
            issues = pack.check()
            for level, message in issues:
                color = "red" if level == "error" else "yellow"
                console.print(f"[{color}]{level}[/{color}]: {message}")
            if not issues:
                console.print("[green]Review pack OK[/green]")
            elif not any(level == "error" for level, _ in issues):
                console.print("[green]Review pack OK (warnings only)[/green]")
            if any(level == "error" for level, _ in issues):
                raise typer.Exit(1)
        return

    cfg = _cfg()
    from sk.config import parse_allow_list

    approve = None
    if verify:
        approve = _make_approver(
            yes,
            cfg.approved_commands,
            parse_allow_list(allow),
            deny=parse_allow_list(deny),
        )
    try:
        report = review(
            cwd="",
            staged=staged,
            base=base,
            commit=commit,
            pr=pr,
            path=path,
            options=opts,
            cfg=cfg,
            approve=approve,
        )
    except ReviewError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)

    if as_json:
        typer.echo(report.to_json())
    elif sarif:
        typer.echo(json.dumps(report.to_sarif(), indent=2))
    else:
        console.print(Markdown(report.to_markdown()))
        if report.post_note:
            console.print(f"[yellow]{report.post_note}[/yellow]")

    if post and not report.posted_url:
        if not as_json and not sarif:
            console.print(f"[red]{report.post_note or 'review was not posted'}[/red]")
        raise typer.Exit(1)

    verification = report.verification or {}
    if verification.get("status") in ("fail", "unknown"):
        raise typer.Exit(1)

    if report.model_failed or fail_on_threshold(report.findings, fail or report.fail_on):
        raise typer.Exit(1)


@review_app.command("feedback")
def review_feedback(
    rule: str = typer.Option("", "--rule", help="Rule ID to record or forget"),
    file: str = typer.Option("", "--file", help="Scope the feedback to one file path"),
    accept: bool = typer.Option(False, "--accept", help="The finding was a true positive"),
    reject: bool = typer.Option(False, "--reject", help="The finding was a false positive"),
    list_rules: bool = typer.Option(False, "--list", help="Show learned rules"),
    forget: bool = typer.Option(False, "--forget", help="Remove feedback for this rule"),
):
    """Record or inspect local review feedback. Never edits a review pack."""
    from sk.review_feedback import forget as _forget
    from sk.review_feedback import record, summary

    if accept and reject:
        console.print("[red]--accept and --reject are mutually exclusive[/red]")
        raise typer.Exit(1)
    if forget:
        if not rule:
            console.print("[red]--forget needs --rule (or use --list to inspect)[/red]")
            raise typer.Exit(1)
        console.print(_forget(rule, file))
        return
    if list_rules or not (accept or reject):
        rows = summary()
        console.print("\n".join(rows) if rows else "[dim](no learned review feedback yet)[/dim]")
        console.print("[dim]Two accepts pin a rule; two rejects suppress it. Global only.[/dim]")
        return
    if not rule:
        console.print("[red]--rule is required with --accept/--reject[/red]")
        raise typer.Exit(1)
    verdict = "accept" if accept else "reject"
    console.print(record(rule, verdict, file))
