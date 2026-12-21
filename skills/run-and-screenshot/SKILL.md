---
name: run-and-screenshot
description: "Run a shell command or wrapper script and capture its terminal output as a PNG screenshot/image. Use for command/test output screenshots (终端输出截图, 命令结果截图); supports timeout, env, filters, redaction, width, and output paths."
argument-hint: "[options] -- <command> [args...]"
compatibility: Requires bash on Linux/macOS (Windows is not supported). --timeout requires GNU timeout or macOS gtimeout. PNG rendering requires node and sharp.
---

# Run and Screenshot

`scripts/run-and-screenshot.sh` runs a command, captures stdout/stderr with a shell `set -x` trace, writes logs/transcript, and renders the transcript to a PNG screenshot.

Requires `bash` on Linux/macOS; Windows is not supported. `--timeout` requires GNU `timeout` or macOS `gtimeout` (coreutils). PNG rendering requires `node` and `sharp` (checked before the command runs); pass `--no-image` for logs only.

## Usage

The script lives at `scripts/run-and-screenshot.sh` inside this skill's directory (the install location varies by harness). Replace `<skill-dir>` with the actual skill directory path:

```bash
SKILL_SCRIPT="<skill-dir>/scripts/run-and-screenshot.sh"

# Simple one-line command
"$SKILL_SCRIPT" \
  --out-dir ./proof \
  --name test_proof \
  --width 180 \
  --env APP_ENV=staging \
  --cwd /path/to/project \
  -- \
  python3 -m pytest tests/

# Small shell pipeline/compound command (pass exactly one quoted command string)
"$SKILL_SCRIPT" --shell --out-dir ./proof --name build -- \
  'make -j8 && echo "Result: PASS"'
```

The command runs under `set -x`, so the exact expanded command line appears automatically in the transcript and screenshot. Keep shell redirections/pipes inside `--shell -- '<command string>'`.

## Prefer a wrapper script for complex commands

When execution requires multiple steps, many environment variables, working-directory changes, cleanup/traps, conditional logic, or complex quoting, **prefer encapsulating the logic in a small script and passing that script to the skill** instead of assembling a long command line or giant `--shell` string.

```bash
cat > ./verify.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
export SERVICE_MODE=staging
export CONFIG_FILE=./config/ci.toml
./scripts/prepare.sh
./scripts/run-tests.sh --all
echo "Result: PASS"
EOF
chmod +x ./verify.sh

"$SKILL_SCRIPT" \
  --out-dir ./proof \
  --name verification \
  -- ./verify.sh
```

Why:

- The wrapper script owns environment setup, steps, quoting, working directory, cleanup, and exit-code semantics.
- The skill command stays short, readable, and reproducible; the top-level invocation is still recorded by `set -x`.
- Add `set -x` (or invoke `bash -x ./verify.sh`) inside the wrapper if you also want every internal command shown in the screenshot.
- Use `--env` / `--env-file` only for a few simple overrides.

## Options

| Option | Default | Description |
|---|---|---|
| `--width <n>` | `180` | Line wrap width used when rendering the PNG |
| `--font-size <n>` | `15` | PNG monospace font size |
| `--line-height <n>` | `font-size + 6` | PNG line height |
| `--out-dir <dir>` | `$PWD/.cmd-screenshot` | Directory for logs and screenshot |
| `--name <name>` | `terminal_proof` | Output file prefix |
| `--cwd <dir>` | current directory | Working directory for the command |
| `--timeout <duration>` | unset | Run command under GNU `timeout` / macOS `gtimeout` (e.g. `30s`, `5m`, `1h`; validated before execution) |
| `--env <KEY=VALUE>` | inherited env | Set an environment variable (repeatable) |
| `--env-file <file>` | none | Read `KEY=VALUE` lines from a file (repeatable); values are literal — no shell quote parsing or inline comments (leading `export ` is stripped) |
| `--meta <KEY=VALUE>` | none | Add metadata lines to the transcript header (repeatable) |
| `--title <text>` | `Command execution proof` | Header/screenshot title |
| `--filter-exclude <ERE>` | none | Hide matching lines from the displayed transcript only (repeatable) |
| `--filter-include <ERE>` | none | Keep only matching lines in the displayed transcript only (repeatable) |
| `--redact <ERE>` | none | Replace matches with `<redacted>` in transcript, raw log, and PNG (repeatable) |
| `--shell` | off | Execute the command after `--` as a single `bash -x -c` command string (exactly one argument; for complex flows prefer a wrapper script) |
| `--no-image` | off | Write logs/transcript only, skip PNG rendering |
| `-h`, `--help` | — | Show help |

## Outputs

With default `--name terminal_proof` and default `--out-dir`:

- `.cmd-screenshot/terminal_proof.png` — terminal-style screenshot proof
- `.cmd-screenshot/terminal_proof.log` — clean transcript with header, command trace, output, exit code, and `Result: PASS|FAIL`
- `.cmd-screenshot/terminal_proof.raw.log` — raw stdout/stderr including ANSI/CR/progress output

The script exits with the executed command's exit code after rendering succeeds. Parameter/dependency errors exit `2` before the command runs; a PNG render failure exits `3` and reports the command's own exit code in the error message. It prints the output file paths.

## Behavior notes

- ANSI escape sequences and carriage-return overwrites are normalized in the rendered image; progress-bar output keeps the final segment.
- Screenshot rendering replaces non-ASCII characters with `?` to keep monospace layout deterministic.
- `--filter-exclude` / `--filter-include` only affect the displayed transcript/PNG; `*.raw.log` retains the full output (after `--redact` if provided).
- `--redact` is applied to `*.raw.log` as well as the transcript/PNG; no unredacted copy is kept.
- All `--filter-*` and `--redact` regular expressions are validated before the command starts; an invalid pattern fails without executing the command.
- `--meta` values are not automatically masked by the sensitive-key rule; pass `--redact` if metadata contains sensitive values.
- Environment variables whose names match `TOKEN`, `SECRET`, `PASSWORD`, `PASSWD`, `API_KEY`, `ACCESS_KEY`, or `PRIVATE_KEY` are shown as `<redacted>` in the transcript header.
- Requires `bash` on Linux/macOS; Windows is not supported. `--timeout` requires GNU `timeout` or macOS `gtimeout`. PNG rendering requires `node` and `sharp` (`SHARP_ENTRY` / `NODE_PATH` can override module lookup); dependencies are checked before the command runs. Use `--no-image` if only logs are needed.
- For CI/test-framework output, avoid filtering out the framework's final summary; the script always retains raw output in `*.raw.log`.
