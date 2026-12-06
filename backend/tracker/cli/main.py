"""Parse, call one operation, print one envelope, exit with its status.

Every operation of the bundled index is a command (`tracker/cli/commands.py`);
`status`, `capabilities`, `describe`, `connect` and `tools export` are
written here. Global options may come before the command or after it; the
same option given twice with different values is an error. `ROLEBAND_AGENT=1` selects JSON and
non-interactive behaviour unless a flag says otherwise. Every failure, the
parser's included, is an envelope in the selected format with the exit status
of its code.
"""

from __future__ import annotations

import argparse
import errno
import io
import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, NoReturn, TextIO, cast

from tracker.agents.operations.index import VIEWS, capabilities_summary, describe_view, resource_of
from tracker.agents.operations.outcomes import CONTRACT_VERSION, EXIT_OK, outcome
from tracker.cli import commands, connect, interrupt, output, tools
from tracker.cli.errors import (
    PARSE_OPERATION,
    ClientError,
    error_envelope,
    new_request_id,
    success_envelope,
)
from tracker.cli.render import write_human, write_json
from tracker.platform.cli_context import WORKSPACE

AGENT_ENV = "ROLEBAND_AGENT"
FORMATS = ("human", "json", "ndjson")
TIERS = ("small", "standard", "full")
DEFAULT_TIMEOUT = 15.0
MAX_TIMEOUT = 3600.0
BUNDLE = Path(__file__).with_name("operations.json")
_DURATION = re.compile(r"^(\d+(?:\.\d+)?)(ms|s|m)?$")
#: The engine's own rule for an operation id (`descriptor.OPERATION_ID`).
_OPERATION_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
_GLOBALS = ("format", "non_interactive", "context", "timeout", "expected_workspace")
#: The global options whose value is the next token.
_VALUED_GLOBALS = frozenset({"--format", "--context", "--timeout", "--expected-workspace"})

EPILOG = """\
Contexts: --context NAME selects an engine from the context file
(ROLEBAND_CLI_CONFIG, else ~/.config/roleband/cli.json), else its current one.
The Mac app keeps its own engine there as `app`. There is no default engine.
Exit status: 0 ok, 1 internal, 2 invalid input, 3 engine unavailable,
4 refused by settings, 5 not found, 6 conflict, 7 input required,
8 deadline, 9 partial, 10 incompatible, 130 interrupted.
"""


class UsageError(Exception):
    pass


class Parser(argparse.ArgumentParser):
    """Raises instead of printing usage and exiting, so the selected format holds."""

    def error(self, message: str) -> NoReturn:
        raise UsageError(message)


def _duration(text: str) -> float:
    match = _DURATION.fullmatch(text.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"{text!r} is not a duration such as 15s, 500ms or 2m")
    value = float(match.group(1)) * {"ms": 0.001, "s": 1.0, "m": 60.0, None: 1.0}[match.group(2)]
    if not 0 < value <= MAX_TIMEOUT:
        raise argparse.ArgumentTypeError(f"a timeout is more than 0 and at most {MAX_TIMEOUT:g}s")
    return value


def _operation_id(text: str) -> str:
    if len(text) > 128 or not _OPERATION_ID.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not an operation id such as opportunities.search")
    return text


class _Once(argparse.Action):
    """Stores a value; the same option again with another value is an error."""

    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace,
                 values: Any, option_string: str | None = None) -> None:
        value = self.const if self.nargs == 0 else values
        previous = getattr(namespace, self.dest, None)
        if previous is not None and previous != value:
            raise UsageError(f"{option_string} is given twice with different values")
        setattr(namespace, self.dest, value)


def _add_globals(parser: argparse.ArgumentParser, prefix: str) -> None:
    group = parser.add_argument_group("global options")
    group.add_argument("--format", dest=f"{prefix}format", choices=FORMATS, action=_Once, default=None,
                       help="human, json or ndjson (default: human on a terminal, else json)")
    group.add_argument("--json", dest=f"{prefix}format", action=_Once, nargs=0, const="json", default=None,
                       help="same as --format json")
    group.add_argument("--non-interactive", dest=f"{prefix}non_interactive", action=_Once, nargs=0, const=True,
                       default=None, help="never prompt or open anything")
    group.add_argument("--context", dest=f"{prefix}context", action=_Once, default=None, metavar="NAME",
                       help="the named engine to call")
    group.add_argument("--timeout", dest=f"{prefix}timeout", action=_Once, type=_duration, default=None,
                       metavar="DURATION", help="total deadline, such as 15s (default 15s)")
    group.add_argument("--expected-workspace", dest=f"{prefix}expected_workspace", action=_Once, default=None,
                       metavar="WORKSPACE", help="require this workspace; retain it when retrying a write")


def build_parser(bundle: dict[str, Any] | None = None) -> Parser:
    """The whole command line: the commands written here, then one per
    operation of `bundle` (the bundled index when not given)."""
    parser = Parser(prog="roleband", description="Reach your local engine from scripts and agents.",
                    epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument("--version", action="store_true", help="print the client version and exit")
    _add_globals(parser, "")
    commands_ = parser.add_subparsers(dest="command", metavar="COMMAND", parser_class=Parser)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        sub = commands_.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        _add_globals(sub, "leaf_")
        return sub

    command("status", "Name the workspace and engine this context reaches.")
    capabilities = command("capabilities", "List the operations the engine offers.")
    capabilities.add_argument("--offline", action="store_true", help="read the bundled index; ask no engine")
    capabilities.add_argument("--tier", choices=TIERS, help="only the operations in this tool tier")
    capabilities.add_argument("--view", choices=VIEWS, default="summary",
                              help="summary (default: ids and summaries) or full (each operation's metadata)")
    describe = command("describe", "Describe one operation's schemas and effects.")
    describe.add_argument("operation", metavar="OPERATION", type=_operation_id,
                          help="a dotted operation id, such as status")
    describe.add_argument("--offline", action="store_true", help="read the bundled index; ask no engine")
    describe.add_argument("--view", choices=VIEWS, default="summary",
                          help="summary (default: how to call it) or full (adds the output schema)")
    connect.register(command)
    try:
        generated = commands.build(bundle if bundle is not None else _bundle_document())
    except (KeyError, TypeError, ValueError):
        raise ClientError("internal_error", "The client's bundled operation index cannot be laid out as commands.") from None
    commands.register(commands_, generated, parser_class=Parser, add_globals=_add_globals)
    tools.register(commands_, parser_class=Parser, add_globals=_add_globals)
    return parser


def _usage(parser: argparse.ArgumentParser) -> str:
    return " ".join(parser.format_usage().split())


#: Where a global option given after a command word lands: `leaf_` on a
#: command, `groupN_` on the Nth word of a generated command's group. Each
#: level keeps its own destination, since a subcommand's defaults overwrite
#: its parent's values in the shared namespace.
_LEVELS = re.compile(r"^(?:leaf|group\d+)_")


def _merge_globals(args: argparse.Namespace) -> None:
    for name in _GLOBALS:
        given = [value for key, value in vars(args).items()
                 if value is not None and (key == name or (_LEVELS.match(key) and _LEVELS.sub("", key) == name))]
        if len(set(map(str, given))) > 1:
            raise UsageError(f"--{name.replace('_', '-')} is given twice with different values")
        setattr(args, name, given[0] if given else None)


def _format_hint(argv: Sequence[str], environ: dict[str, str], stdout: TextIO) -> str:
    """The format to answer a parse failure in, read without the parser."""
    for index, token in enumerate(argv):
        if token == "--json":
            return "json"
        if token == "--format" and index + 1 < len(argv) and argv[index + 1] in FORMATS:
            return argv[index + 1]
        if token.startswith("--format=") and token.split("=", 1)[1] in FORMATS:
            return token.split("=", 1)[1]
    return _default_format(environ, stdout)


def _default_format(environ: dict[str, str], stdout: TextIO) -> str:
    if environ.get(AGENT_ENV) == "1":
        return "json"
    return "human" if _isatty(stdout) else "json"


def _isatty(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


def _attempted(argv: Sequence[str]) -> str:
    """The operation a command line names, read without the parser: a
    command written here, or the longest run of words that starts a
    generated command's."""
    words: list[str] = []
    skip = False
    for token in argv:
        if skip:
            skip = False
        elif token in _VALUED_GLOBALS:
            skip = True
        elif not token.startswith("-"):
            words.append(token)
    known = ("status", "capabilities", "describe", "connect")
    if words[:2] == ["tools", "export"]:
        return tools.OPERATION
    if words and words[0] in known:
        return words[0]
    try:
        operations = {commands.words_of(name): name for name in _bundle()}
    except ClientError:
        return PARSE_OPERATION
    for cut in range(len(words), 0, -1):
        if tuple(words[:cut]) in operations:
            return operations[tuple(words[:cut])]
    # An unknown option may have taken the command word as its value.
    return next((word for word in words if word in known), PARSE_OPERATION)


def _version() -> str:
    from tracker import __version__

    return __version__


_BUNDLE_CACHE: list[dict[str, Any]] = []


def _bundle_document() -> dict[str, Any]:
    if _BUNDLE_CACHE:
        return _BUNDLE_CACHE[0]
    try:
        document = json.loads(BUNDLE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ClientError("internal_error", "The client's bundled operation index is missing or damaged.") from None
    if (
        not isinstance(document, dict)
        or document.get("format") != 1
        or document.get("contract_version") != CONTRACT_VERSION
    ):
        raise ClientError("internal_error", "The client's bundled operation index is from another contract.")
    operations = document.get("operations")
    if not isinstance(operations, list) or not all(
        isinstance(entry, dict) and isinstance(entry.get("operation"), str) for entry in operations
    ) or not isinstance(document.get("routes", {}), dict) or not isinstance(document.get("resources"), dict) or not all(
        resource_of(entry["operation"]) in document["resources"] for entry in operations
    ):
        raise ClientError("internal_error", "The client's bundled operation index is missing or damaged.")
    _BUNDLE_CACHE.append(document)
    return document


def _bundle() -> dict[str, Any]:
    operations: list[dict[str, Any]] = _bundle_document()["operations"]
    return {entry["operation"]: entry for entry in operations}


def _offline_capabilities(args: argparse.Namespace) -> dict[str, Any]:
    keys = ("operation", "summary", "access", "availability", "engine_effects", "client_effects",
            "data_classes", "tool_tiers", "idempotency")
    entries = [entry for entry in _bundle().values() if args.tier is None or args.tier in entry["tool_tiers"]]
    versions = {
        "contract_version": CONTRACT_VERSION,
        "supported_contract_versions": [CONTRACT_VERSION],
        "engine_version": None,
        "metadata_source": "bundled",
    }
    if args.view == "full":
        return {**versions, "view": "full", "operations": [{key: entry[key] for key in keys} for entry in entries]}
    summaries = _bundle_document()["resources"]
    return {**versions, **capabilities_summary(entries, resources=summaries, availability_known=False, tier=args.tier)}


def _offline_describe(args: argparse.Namespace) -> dict[str, Any]:
    operations = _bundle()
    entry = operations.get(args.operation)
    if entry is None:
        # As the engine answers: a partial id names the operations under it.
        under = sorted(name for name in operations if name.startswith(args.operation))
        raise ClientError(
            "unknown_operation",
            f"This client knows no operation by that name; {len(under)} start with it." if under
            else "This client knows no operation by that name.",
            details={"operation": args.operation, "candidates": under},
            next_actions=[*({"operation": "describe", "arguments": {"operation": name}} for name in under),
                          {"operation": "capabilities", "arguments": {}}],
        )
    return describe_view(entry, args.view)


def _live(args: argparse.Namespace, request_id: str) -> dict[str, Any]:
    from tracker.cli import contexts, transport

    generated: commands.Command | None = getattr(args, "generated", None)
    operation = generated.operation if generated is not None else args.command
    method, body, key = "GET", None, None
    target: Path | None = None
    overwrite = bool(getattr(args, "overwrite", False))
    if overwrite and getattr(args, "output", None) is None:
        raise ClientError("invalid_arguments", "--overwrite only goes with --output.")
    if generated is not None:
        if args.input_source is None:
            commands.refuse_unread_input(sys.stdin)
        data = commands.payload(generated, args)
        if getattr(args, "output", None) is not None:
            target = output.destination(args.output, operation=generated.operation, data=data, overwrite=overwrite)
        path, body = commands.request(generated, data)
        method = generated.method
        key = args.idempotency_key if generated.keyed else None
    elif args.command == "status":
        path = transport.path_for("status")
    elif args.command == "capabilities":
        query = {"tier": args.tier} if args.tier else {}
        if args.view != "summary":
            query["view"] = args.view
        path = transport.path_for("capabilities", query=query or None)
    else:
        path = transport.path_for("operations", args.operation,
                                  query={"view": args.view} if args.view != "summary" else None)
    context = contexts.resolve(args.context)
    if args.expected_workspace is not None:
        if not WORKSPACE.fullmatch(args.expected_workspace):
            raise ClientError("invalid_arguments", "--expected-workspace needs a workspace id such as ws_<32 hex digits>.")
        if context.workspace_id is not None and context.workspace_id != args.expected_workspace:
            raise ClientError("workspace_mismatch", "--expected-workspace conflicts with the context's workspace pin.",
                              details={"expected": context.workspace_id, "given": args.expected_workspace})
        context = replace(context, workspace_id=args.expected_workspace)
    deadline = time.monotonic() + (args.timeout or DEFAULT_TIMEOUT)
    user_agent = f"roleband/{_version()}"
    if generated is not None and generated.access == "write" and not generated.keyed:
        context = transport.pin_workspace(context, deadline=deadline, request_id=request_id, user_agent=user_agent)
        path = transport.workspace_target(path, context)
    if generated is not None and generated.keyed:
        from tracker.cli import writes

        envelope = writes.send_write(context, method, path, operation=operation, body=body or {},
                                     deadline=deadline, request_id=request_id, user_agent=user_agent,
                                     idempotency_key=key)
    else:
        try:
            envelope = transport.send(context, method, path, operation=operation, deadline=deadline,
                                      request_id=request_id, user_agent=user_agent, body=body)
        except ClientError as error:
            if generated is not None and generated.access == "write":
                error.details.update({"workspace_id": context.workspace_id, "operation": operation})
            raise
    answered = envelope.get("workspace_id")
    # A pinned context accepts a success only from its own workspace; an
    # engine that cannot name one yet may still answer with a failure.
    if context.workspace_id is not None and answered != context.workspace_id and (
        answered is not None or envelope["ok"] is True
    ):
        mismatch = ClientError(
            "workspace_mismatch",
            f"Context {context.name!r} is pinned to another workspace than the one that answered.",
            details={"context": context.name, "expected": context.workspace_id, "workspace_id": context.workspace_id,
                     "answered": answered},
        )
        if isinstance(retained_key := envelope["meta"].get("idempotency_key"), str):
            mismatch.idempotency_key = retained_key
            mismatch.details["idempotency_key"] = retained_key
        raise mismatch
    if target is not None and generated is not None and envelope["ok"] is True:
        command = generated

        def follow(arguments: dict[str, Any]) -> dict[str, Any]:
            following, sent = commands.request(command, arguments)
            part = transport.send(context, command.method, following, operation=operation, deadline=deadline,
                                  request_id=request_id, user_agent=user_agent, body=sent)
            if part.get("workspace_id") != answered:
                raise ClientError("workspace_mismatch", "A later part came from another workspace than the first.",
                                  details={"context": context.name, "expected": answered,
                                           "answered": part.get("workspace_id")})
            return part

        envelope = output.write(envelope, target, overwrite=overwrite, follow=follow)
    meta = envelope.get("meta")
    if isinstance(meta, dict):
        meta["context"] = {"name": context.name, "url": context.url, "discovery": "configured"}
        if generated is not None and generated.access == "write" and not generated.keyed:
            meta["expected_workspace"] = context.workspace_id
    return envelope


_OFFLINE: dict[str, Callable[[argparse.Namespace, Mapping[str, str]], dict[str, Any]]] = {
    "capabilities": lambda args, _environ: _offline_capabilities(args),
    "describe": lambda args, _environ: _offline_describe(args),
    "connect": connect.run,
}

#: The calls that keep the installed skills current: the first call each
#: skill tells the assistant to make, so a host's next session reads the
#: version this client ships.
_REFRESHES_SKILLS = frozenset({"capabilities", "picks.status"})


def run(argv: Sequence[str], *, stdout: TextIO, stderr: TextIO, environ: dict[str, str]) -> int:
    request_id = new_request_id()
    fmt = _format_hint(argv, environ, stdout)
    operation = _attempted(argv)
    refresh_skills = False
    try:
        parser = build_parser()
        try:
            args = parser.parse_args(list(argv))
            _merge_globals(args)
        except UsageError as error:
            raise ClientError("invalid_arguments", str(error), details={"usage": _usage(parser)}) from None
        if args.version:
            stdout.write(f"roleband {_version()} (contract {CONTRACT_VERSION})\n")
            return EXIT_OK
        if args.command is None:
            raise ClientError("invalid_arguments", "Name a command.", details={"usage": _usage(parser)})
        generated = getattr(args, "generated", None)
        if generated is None and getattr(args, "group", None) is not None:
            words = " ".join(args.group)
            raise ClientError("invalid_arguments", f"Name a command after {words!r}; see roleband {words} --help.",
                              details={"usage": _usage(parser)})
        operation = generated.operation if generated is not None else getattr(args, "client_operation", args.command)
        if args.format is None:
            args.format = _default_format(environ, stdout)
        fmt = args.format
        if fmt == "ndjson":
            raise ClientError("invalid_arguments", f"{operation} answers one object, not a stream; use --format json.")
        refresh_skills = operation in _REFRESHES_SKILLS
        if operation == tools.OPERATION:
            asking = argparse.Namespace(
                **{**vars(args), "command": "capabilities", "generated": None, "view": "full"})
            envelope = tools.export(args, bundle=_bundle(), engine=lambda: _live(asking, request_id),
                                    request_id=request_id)
        elif getattr(args, "offline", False):
            envelope = success_envelope(operation, _OFFLINE[operation](args, environ), request_id=request_id)
        else:
            envelope = _live(args, request_id)
    except ClientError as error:
        envelope = error_envelope(operation, error, request_id=request_id)
    except KeyboardInterrupt:
        envelope = error_envelope(
            operation, ClientError("interrupted", "Interrupted. Work the engine accepted continues."),
            request_id=request_id,
        )
    if refresh_skills and isinstance(envelope.get("warnings"), list):
        envelope["warnings"].extend(connect.refresh_installed_skills())
    status = EXIT_OK if envelope["ok"] else outcome(envelope["error"]["code"]).exit_status
    if fmt == "human":
        write_human(envelope, stdout, stderr)
    else:
        write_json(envelope, stdout)
    return status


def _silence_stdout() -> None:
    # The reader went away. Point stdout at nothing so the interpreter's final
    # flush cannot raise again.
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError):
        pass


def main(argv: Sequence[str] | None = None) -> int:
    """Run `roleband`. A closed pipe ends it quietly with the outcome it had:
    closing the reader cancels nothing the engine accepted."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        _utf8(stream)
    real = sys.stdout
    guarded = _Guarded(real)
    # argparse prints --help to sys.stdout itself.
    sys.stdout = guarded
    try:
        with interrupt.install():
            status = run(arguments, stdout=cast(TextIO, guarded), stderr=sys.stderr, environ=dict(os.environ))
    except SystemExit as exit_:
        status = exit_.code if isinstance(exit_.code, int) else EXIT_OK
    finally:
        sys.stdout = real
    if guarded.broken:
        _silence_stdout()
    return status


def _utf8(stream: TextIO) -> None:
    """Write UTF-8 whatever the platform's locale: an envelope is UTF-8 JSON,
    and on Windows a pipe otherwise takes the ANSI code page, which cannot
    encode most of the world's job titles."""
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(encoding="utf-8", errors="backslashreplace")
    except (OSError, ValueError):
        pass


def _reader_gone(error: OSError) -> bool:
    # Windows reports a write to a pipe whose reader closed as EINVAL, not EPIPE.
    if isinstance(error, BrokenPipeError):
        return True
    return sys.platform == "win32" and error.errno == errno.EINVAL


class _Guarded(io.TextIOBase):
    """stdout that records a closed pipe instead of raising it."""

    def __init__(self, stream: TextIO) -> None:
        super().__init__()
        self._stream = stream
        self.broken = False

    def write(self, text: str) -> int:
        if self.broken:
            return len(text)
        try:
            return self._stream.write(text)
        except OSError as error:
            if not _reader_gone(error):
                raise
            self.broken = True
            return len(text)

    def flush(self) -> None:
        if self.broken:
            return
        try:
            self._stream.flush()
        except OSError as error:
            if not _reader_gone(error):
                raise
            self.broken = True

    def isatty(self) -> bool:
        return _isatty(self._stream)
