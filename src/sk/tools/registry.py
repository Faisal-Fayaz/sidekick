"""Tools submodule: tool schemas, approval set, dispatcher. (split from sk/tools.py, pure move)."""

from __future__ import annotations

from .git import (
    tool_git_branch,
    tool_git_commit,
    tool_git_diff,
    tool_git_push,
    tool_git_status,
)
from .read import tool_exec, tool_list_dir, tool_read_file, tool_sysinfo
from .repo_map import DEFAULT_REPO_MAP_TOKENS, tool_repo_map
from .result import ToolOutput, tool_succeeded
from .search import tool_glob_files, tool_search_code
from .shell import tool_shell, tool_shell_session
from .web import tool_read_url, tool_web_search
from .write import (
    WRITE_TOOLS,
    tool_delete_file,
    tool_edit_file,
    tool_generate_image,
    tool_make_dir,
    tool_write_file,
)

# everything requiring user approval (writes + general shell + delete)
# The git writes are in here too: a commit and a push change the repository
# and the remote, so they ask like any other write (#454).
APPROVAL_TOOLS = WRITE_TOOLS | {
    "shell",
    "shell_session",
    "delete_file",
    "git_commit",
    "git_push",
}

# Why predefined tools instead of bash-only: the defaults here serve weak,
# bash-poor local models (llama3.2:3b needs the text-JSON fallback already).
# Fan et al., arXiv:2609.20804 §3.2 finds predefined tools raise success for
# such models (+15.0pp SWE-Bench at 30B; without them 66% of shell-centric
# trajectories die on out-of-interface emissions), while bash-only helps only
# models with native shell fluency — and their Limitations note the
# intervention is bundled, so "fewer tools = cheaper" does not transfer as a
# general claim. Do not collapse this registry into shell without evidence
# about the specific models it must serve.

# hard mode gates (prompt text alone does not stop disobedient models):
# plan mode blocks file writes (shell exploration stays approval-gated);
# read-only mode blocks every approval-gated tool.
# exec is approval-free but must still die in these modes: after python3's
# removal it is read-only, yet inventory commands have no place in a mode
# that promises zero side effects.
PLAN_DENIED_TOOLS = set(WRITE_TOOLS) | {"delete_file", "exec", "git_commit", "git_push"}
READONLY_DENIED_TOOLS = set(APPROVAL_TOOLS) | {"exec"}

TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "sysinfo",
            "description": "Get REAL hardware + Ollama models (CPU, RAM, GPU, disk, installed models). MUST call this first for any 'my device / my machine / what LLM can I run' question. Never guess specs.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_status",
            "description": "Git working tree status (one line per change). Use instead of running `git status` in the shell.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Repository path, default '.'"}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_diff",
            "description": "Git diff: the working tree by default, the index with staged=true, or against a ref. Use instead of running `git diff` in the shell.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Repository path, default '.'"},
                    "staged": {
                        "type": "boolean",
                        "description": "Diff the index instead of the working tree",
                    },
                    "ref": {
                        "type": "string",
                        "description": "Compare against this ref (e.g. main)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_branch",
            "description": "List the local branches, with the current one marked.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Repository path, default '.'"}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_commit",
            "description": "Commit staged changes (needs approval). With `paths`, those files are staged first; without, only what is already staged is committed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "Commit message"},
                    "path": {"type": "string", "description": "Repository path, default '.'"},
                    "paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Files to stage and commit",
                    },
                },
                "required": ["message"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "git_push",
            "description": "Push a branch to a remote (needs approval). Refuses protected branches like main.",
            "parameters": {
                "type": "object",
                "properties": {
                    "remote": {"type": "string", "description": "Remote name, default 'origin'"},
                    "branch": {
                        "type": "string",
                        "description": "Branch to push, default the current one",
                    },
                    "path": {"type": "string", "description": "Repository path, default '.'"},
                    "set_upstream": {
                        "type": "boolean",
                        "description": "Set the upstream while pushing",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List files in a directory. Use for exploring the filesystem.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path, default '.'"}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a small text file. Use start_line/end_line for an exact 1-based numbered slice (e.g. 40-80); with no range, returns from the beginning up to max_chars.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path to read"},
                    "start_line": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "First line to return, 1-based. Defaults to 1 when end_line is set.",
                    },
                    "end_line": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Last line to return, inclusive. Defaults to EOF when start_line is set.",
                    },
                    "max_chars": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Maximum characters of file content returned (default 8000). Range reads keep whole numbered lines.",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_code",
            "description": "Search text files for a regex without approval. Returns file:line snippets. Uses rg when installed, then grep, then a Python walker. Respects .gitignore; skips hidden paths, symlinks, binaries, and sensitive roots. Results are capped.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "description": "Regex to search for, e.g. 'def tool_read_file'",
                    },
                    "path": {
                        "type": "string",
                        "description": "File or directory to search, default '.'",
                    },
                    "glob": {
                        "type": "string",
                        "description": "Optional glob filter, e.g. '*.py' or '!tests/**'",
                    },
                    "max_results": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                        "description": "Maximum matches to return (default 50, hard cap 200)",
                    },
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "glob_files",
            "description": "List files matching a glob without approval. Sorted and capped. Respects .gitignore; skips hidden paths, symlinks, and sensitive roots.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "description": "Glob to match, e.g. '**/*.py' or 'src/**'",
                    },
                    "path": {
                        "type": "string",
                        "description": "Directory or file to search, default '.'",
                    },
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "repo_map",
            "description": "Outline a repo without approval: directory tree, languages, file sizes, and top-level symbols. Python uses ast; other source languages use conservative regexes. Deterministic, capped by max_tokens, and reports truncation. Respects .gitignore, hidden paths, symlinks, and sensitive roots.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory or file to map, default '.'",
                    },
                    "max_tokens": {
                        "type": "integer",
                        "minimum": 100,
                        "maximum": 8000,
                        "description": "Approximate output token budget (default 1500, hard cap 8000)",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "exec",
            "description": "Run a READ-ONLY shell command (ls, df, du, git status/log, pwd, etc). No pipes/redirects, no interpreters (no python3). Sensitive paths (~/.ssh, ~/.gnupg, history.db) are blocked. No approval needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string", "description": "Command, e.g. 'df -h' or 'ls -la'"}
                },
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "shell",
            "description": "Run ANY shell command (pipes, installs, git push, scripts...). REQUIRES user approval. Destructive patterns (rm -rf /, mkfs, dd to disks) are refused outright.",
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string", "description": "Full bash command"},
                    "timeout": {"type": "integer", "description": "Seconds, default 30, max 120"},
                },
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "shell_session",
            "description": "Run a command in a persistent bash session where cwd/env survive across calls (kills the 'cd did not stick' class). Approval-gated like shell. `exit` as cmd closes the session.",
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string", "description": "Full bash command"},
                    "session": {
                        "type": "string",
                        "description": "Session name (default 'default'); separate names isolate state",
                    },
                    "timeout": {"type": "integer", "description": "Seconds, default 30, max 120"},
                },
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file or EMPTY dir under HOME/tmp. REQUIRES user approval. Non-empty dirs refused.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create/overwrite a text file (under HOME or /tmp only, max 100KB). REQUIRES user approval. Use for scripts, notes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path, e.g. ~/notes/todo.md or /tmp/test.py",
                    },
                    "content": {"type": "string", "description": "Full file content"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Exact-string edit of a text file (old_string must be unique). REQUIRES user approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_string": {"type": "string"},
                    "new_string": {"type": "string"},
                },
                "required": ["path", "old_string", "new_string"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "make_dir",
            "description": "Create a directory (like mkdir -p, HOME or /tmp only). REQUIRES user approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory to create, e.g. ~/notes"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": "Generate an image from a text prompt via the provider images endpoint (saved under HOME or /tmp). REQUIRES user approval. Fails clearly where unsupported.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Output file path, e.g. ~/pics/panda.png",
                    },
                    "prompt": {"type": "string", "description": "Image description"},
                    "size": {
                        "type": "string",
                        "description": "One of 256x256, 512x512, 1024x1024, 1024x1792, 1792x1024 (default 1024x1024)",
                    },
                    "model": {
                        "type": "string",
                        "description": "Image model id override (else the provider default)",
                    },
                },
                "required": ["path", "prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": "Save a short fact for future sessions (e.g. 'prefers qwen3:4b for speed'). No approval needed.",
            "parameters": {
                "type": "object",
                "properties": {"content": {"type": "string", "description": "Fact, max 500 chars"}},
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": "Search saved memories by keywords. Use when user asks 'what do you remember / my prefs'.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Search terms"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "todo_add",
            "description": "Add a todo (e.g. 'clean disk'). No approval needed.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "todo_list",
            "description": "List open todos. Use when user asks 'my todos / what next'.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "todo_done",
            "description": "Mark a todo done by id.",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "integer", "description": "Todo id"}},
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_url",
            "description": "Fetch a public http/https URL and return title + text (for docs, GitHub, articles). No localhost/private IPs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "https://..."},
                    "max_chars": {"type": "integer", "description": "Max chars, default 6000"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web (DuckDuckGo, no key). Use FIRST for 'search the internet / latest / most used right now' questions, then read_url the best hits.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search terms"},
                    "count": {"type": "integer", "description": "Results, default 5, max 8"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "skill",
            "description": "Load full instructions of one skill pack by name (see SKILL INDEX in prompt, e.g. 'brainstorming'). Use when the task matches a skill's description.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Skill name from the index"}
                },
                "required": ["name"],
            },
        },
    },
]


def missing_message(name: str, missing: list[str]) -> str:
    """Refusal text for calls missing required params. Pure function.

    Content-bearing tools (write_file, edit_file) get a decomposition steer:
    truncated generations must split (skeleton first, edit_file appends)
    instead of retrying an identical oversized call. Never raises.
    """
    try:
        base = (
            f"Error: '{name}' missing required params ({', '.join(missing)}). "
            f"Re-emit the call with them filled in."
        )
        if name in ("write_file", "edit_file"):
            base += (
                " If the content is large, split it: write a small skeleton "
                "file first, then append sections with edit_file calls."
            )
        return base
    except Exception:
        return f"Error: '{name}' missing required params."


def dispatch_tool(name: str, args: dict) -> str:
    """Run one tool call, behind the sandbox.

    The sandbox check lives here, in the dispatcher, so a tool added later
    cannot forget it: permission decides *whether* a call is allowed, the
    sandbox decides *what* it can reach (#329). A denied call never reaches
    the tool; an advisory-mode violation runs the tool and says so.
    """
    from ..sandbox import check_tool, get_policy, note_for

    try:
        policy, _roots = get_policy()
    except Exception:
        policy = None
    try:
        denial = check_tool(name, args, policy=policy)
    except Exception:
        denial = None
    if denial and policy is not None and policy.enforcing:
        return ToolOutput(denial, ok=False)
    result = _dispatch_builtin(name, args)
    try:
        note = note_for(policy, denial) if policy is not None else ""
    except Exception:
        note = ""
    if note:
        return ToolOutput(f"{result}\n{note}" if result else note, ok=tool_succeeded(result))
    return result


def _dispatch_builtin(name: str, args: dict) -> str:
    missing = missing_required(name, args)
    if missing:
        return missing_message(name, missing)
    if name == "sysinfo":
        return tool_sysinfo()
    if name == "list_dir":
        return tool_list_dir(str(args.get("path", ".")))
    if name == "read_file":
        return tool_read_file(
            str(args.get("path", "")),
            start_line=args.get("start_line"),
            end_line=args.get("end_line"),
            max_chars=args.get("max_chars", 8000),
        )
    if name == "search_code":
        return tool_search_code(
            str(args.get("pattern", "")),
            path=str(args.get("path", ".")),
            glob=args.get("glob"),
            max_results=args.get("max_results", 50),
        )
    if name == "glob_files":
        return tool_glob_files(
            str(args.get("pattern", "")),
            path=str(args.get("path", ".")),
        )
    if name == "repo_map":
        return tool_repo_map(
            str(args.get("path", ".")),
            args.get("max_tokens", DEFAULT_REPO_MAP_TOKENS),
        )
    if name == "git_status":
        return tool_git_status(str(args.get("path", ".") or "."))
    if name == "git_diff":
        return tool_git_diff(
            str(args.get("path", "") or ""),
            staged=bool(args.get("staged", False)),
            ref=str(args.get("ref", "") or ""),
        )
    if name == "git_branch":
        return tool_git_branch(str(args.get("path", "") or ""))
    if name == "git_commit":
        return tool_git_commit(
            str(args.get("message", "") or ""),
            path=str(args.get("path", "") or ""),
            paths=args.get("paths") or [],
        )
    if name == "git_push":
        return tool_git_push(
            str(args.get("remote", "origin") or "origin"),
            branch=str(args.get("branch", "") or ""),
            path=str(args.get("path", "") or ""),
            set_upstream=bool(args.get("set_upstream", False)),
        )
    if name == "exec":
        return tool_exec(str(args.get("cmd", "")))
    if name == "shell":
        try:
            timeout = int(args.get("timeout", 30) or 30)
        except Exception:
            timeout = 30
        return tool_shell(str(args.get("cmd", "")), timeout, str(args.get("cwd", "") or ""))
    if name == "shell_session":
        try:
            timeout = int(args.get("timeout", 30) or 30)
        except Exception:
            timeout = 30
        return tool_shell_session(
            str(args.get("cmd", "")), str(args.get("session", "") or "default"), timeout
        )
    if name == "delete_file":
        return tool_delete_file(str(args.get("path", "")))
    if name == "write_file":
        return tool_write_file(str(args.get("path", "")), str(args.get("content", "")))
    if name == "edit_file":
        return tool_edit_file(
            str(args.get("path", "")),
            str(args.get("old_string", "")),
            str(args.get("new_string", "")),
        )
    if name == "make_dir":
        return tool_make_dir(str(args.get("path", "")))
    if name == "generate_image":
        return tool_generate_image(
            str(args.get("path", "")),
            str(args.get("prompt", "")),
            str(args.get("size", "") or ""),
            str(args.get("model", "") or ""),
        )
    if name == "remember":
        from sk.store import save_memory

        return save_memory(str(args.get("content", ""))[:2000])
    if name == "recall":
        from sk.store import recall_memories

        hits = recall_memories(str(args.get("query", "")), limit=5)
        return "\n".join(f"- {h}" for h in hits) if hits else "(no memories yet)"
    if name == "todo_add":
        from sk.store import add_todo

        return add_todo(str(args.get("text", ""))[:500])
    if name == "todo_list":
        from sk.store import list_todos

        rows = list_todos(open_only=True)
        return "\n".join(f"#{i}: {t}" for i, t, _ in rows) if rows else "(no open todos)"
    if name == "todo_done":
        from sk.store import complete_todo

        try:
            tid = int(args.get("id", 0))
        except Exception:
            return "Error: id must be int."
        return complete_todo(tid)
    if name == "read_url":
        try:
            max_chars = int(args.get("max_chars", 6000) or 6000)
        except Exception:
            return "Error: max_chars must be int."
        return tool_read_url(str(args.get("url", "")), max_chars)
    if name == "web_search":
        try:
            count = int(args.get("count", 5) or 5)
        except Exception:
            return "Error: count must be int."
        return tool_web_search(str(args.get("query", "")), count)
    if name == "skill":
        from sk.skills import show_skill

        return show_skill(str(args.get("name", "")))
    if name.startswith("mcp__"):
        from sk.mcp_client import dispatch_mcp_tool

        return dispatch_mcp_tool(name, args)
    plugin = _dispatch_plugin(name, args)
    if plugin is not None:
        return plugin
    return f"Error: unknown tool '{name}'"


def missing_required(name: str, args: dict) -> list[str]:
    """Required params absent from this call. Pure function, never raises.

    Compares against the tool's own TOOLS_SCHEMA entry, so the gate can only
    ever be as strict as what we advertise to the model. Absent, None, or
    blank-string values count as missing; unknown tools return [] (the
    unknown-tool error below owns that case).
    """
    try:
        from typing import Any

        target: Any = None
        for e in TOOLS_SCHEMA:
            if isinstance(e, dict):
                fn = e.get("function", {})
                if isinstance(fn, dict) and fn.get("name") == name:
                    target = fn
                    break
        if not isinstance(target, dict):
            return []
        required = target.get("parameters", {}).get("required", []) or []
        data = args if isinstance(args, dict) else {}
        missing = []
        for key in required:
            val = data.get(key)
            if val is None or (isinstance(val, str) and not val.strip()):
                missing.append(str(key))
        return missing
    except Exception:
        return []


def _dispatch_plugin(name: str, args: dict) -> str | None:
    """Plugin fallback for dispatch_tool. None when not a plugin. Never raises."""
    try:
        from sk.plugins import dispatch_plugin

        return dispatch_plugin(name, args)
    except Exception:
        return None


def _schema_name(entry: dict) -> str:
    """Sort key for tool schema entries. Never raises."""
    try:
        fn = entry.get("function", {}) if isinstance(entry, dict) else {}
        return str(fn.get("name", "")) if isinstance(fn, dict) else ""
    except Exception:
        return ""


def tools_schema() -> list[dict]:
    """Builtin schema + loaded plugin tools + live MCP server tools. Never raises.

    Cache-discipline contract (refs #276): prompt caches key on exact
    prefixes, so every request assembles in one canonical order —
    system message → tool schemas → project/repo context → history →
    fresh user/tool output — and the schema list itself is deterministic:
    builtins first (stable declaration order), extras name-sorted. Plugin
    load order and MCP server flaps must never reorder the schema, or
    every turn pays a full cache miss.
    """
    try:
        from sk.plugins import schema_extra

        out = list(TOOLS_SCHEMA) + sorted(schema_extra(), key=_schema_name)
    except Exception:
        out = list(TOOLS_SCHEMA)
    try:
        from sk.mcp_client import mcp_schema_extra

        out = out + sorted(mcp_schema_extra(), key=_schema_name)
    except Exception:
        pass
    return out


def approval_tools() -> set[str]:
    """Approval set incl. ask-plugins and live MCP server tools. Never raises."""
    try:
        from sk.plugins import approval_names

        out = set(APPROVAL_TOOLS) | approval_names()
    except Exception:
        out = set(APPROVAL_TOOLS)
    try:
        from sk.mcp_client import mcp_tool_names

        out = out | mcp_tool_names()
    except Exception:
        pass
    return out
