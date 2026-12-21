#!/usr/bin/env bash
# Run a command and render its terminal output as a PNG proof image.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage:
  run-and-screenshot.sh [OPTIONS] -- <command> [args...]
  run-and-screenshot.sh --shell [OPTIONS] -- '<command string>'

Run a command, capture stdout/stderr with `set -x` command trace, write the
transcript and raw log, and render the transcript as a PNG screenshot.

Options:
  --width <n>              Line wrap width for the rendered screenshot (default: 180)
  --font-size <n>          Screenshot font size in pixels (default: 15)
  --line-height <n>        Screenshot line height in pixels (default: font-size + 6)
  --out-dir <dir>          Output directory (default: $PWD/.cmd-screenshot)
  --name <name>            Output file prefix (default: terminal_proof)
  --cwd <dir>              Working directory for the executed command (default: $PWD)
  --timeout <duration>     Run under GNU `timeout`/`gtimeout` (e.g. 30s, 5m)
  --env <KEY=VALUE>        Set an environment variable (repeatable)
  --env-file <file>        Load KEY=VALUE lines literally (repeatable; no quotes/comments)
  --meta <KEY=VALUE>       Add a metadata line to the transcript header (repeatable)
  --title <text>           Transcript/screenshot title (default: Command execution proof)
  --filter-exclude <ERE>   Drop matching lines from the displayed transcript (repeatable)
  --filter-include <ERE>   Keep only lines matching one of the patterns (repeatable)
  --redact <ERE>           Replace matches with <redacted> in logs/transcript (repeatable)
  --shell                  Treat the command after `--` as a bash command string
  --no-image               Write logs/transcript only; skip PNG rendering
  -h, --help               Show this help

Output files (default prefix terminal_proof):
  <out-dir>/<name>.png             Screenshot proof
  <out-dir>/<name>.log             Clean transcript with header and final result
  <out-dir>/<name>.raw.log         Raw command output including ANSI/CR/progress

Environment:
  SHARP_ENTRY              Module path/name for sharp (default: sharp)
  NODE_PATH                Node module search path (default: ~/.bun/install/global/node_modules)
EOF
}

WIDTH=180
FONT_SIZE=15
LINE_HEIGHT=""
OUT_DIR="$PWD/.cmd-screenshot"
NAME="terminal_proof"
TARGET_CWD="$PWD"
TIMEOUT=""
TIMEOUT_SET=0
TIMEOUT_CMD=""
SHELL_MODE=0
NO_IMAGE=0
TITLE="Command execution proof"

ENV_PAIRS=()
ENV_FILES=()
META_PAIRS=()
FILTER_EXCLUDES=()
FILTER_INCLUDES=()
REDACT_PATTERNS=()
CMD=()

die() {
  echo "ERROR: $*" >&2
  exit 2
}

validate_positive_int() {
  local name="$1" value="$2"
  if [[ ! "$value" =~ ^[0-9]+$ ]] || (( value < 1 )); then
    die "$name must be a positive integer: $value"
  fi
}

validate_regex() {
  local option="$1" pattern="$2" rc=0
  grep -E -- "$pattern" </dev/null >/dev/null 2>&1 || rc=$?
  if (( rc > 1 )); then
    die "invalid regular expression for $option: $pattern"
  fi
}

pick_sed_delimiter() {
  local pattern="$1" delimiter
  for delimiter in '|' '#' '@' '%' '!' '^' '~' ',' ':' ';' '=' '+'; do
    if [[ "$pattern" != *"$delimiter"* ]]; then
      printf '%s' "$delimiter"
      return 0
    fi
  done
  return 1
}

validate_redact_pattern() {
  local pattern="$1" delimiter
  validate_regex "--redact" "$pattern"
  if ! delimiter="$(pick_sed_delimiter "$pattern")"; then
    die "--redact pattern uses every supported delimiter: $pattern"
  fi
  sed -E "s${delimiter}${pattern}${delimiter}<redacted>${delimiter}g" /dev/null >/dev/null 2>&1 \
    || die "invalid --redact expression: $pattern"
}

setup_render_dependencies() {
  command -v node >/dev/null 2>&1 \
    || die "node is required for PNG rendering (or pass --no-image)"
  export SHARP_ENTRY="${SHARP_ENTRY:-sharp}"
  export NODE_PATH="${NODE_PATH:-$HOME/.bun/install/global/node_modules}"
  if ! node -e "require(process.env.SHARP_ENTRY)" >/dev/null 2>&1; then
    local global_npm_root
    global_npm_root="$(npm root -g 2>/dev/null || true)"
    if [[ -n "$global_npm_root" && -d "$global_npm_root/sharp" ]]; then
      export NODE_PATH="$NODE_PATH:$global_npm_root"
    fi
  fi
  if ! node -e "require(process.env.SHARP_ENTRY)" >/dev/null 2>&1; then
    die "sharp is not available; install sharp or set SHARP_ENTRY/NODE_PATH (or pass --no-image)"
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --width)
      [[ $# -ge 2 ]] || die "--width requires a value"
      WIDTH="$2"; shift 2 ;;
    --width=*)
      WIDTH="${1#*=}"; shift ;;
    --font-size)
      [[ $# -ge 2 ]] || die "--font-size requires a value"
      FONT_SIZE="$2"; shift 2 ;;
    --font-size=*)
      FONT_SIZE="${1#*=}"; shift ;;
    --line-height)
      [[ $# -ge 2 ]] || die "--line-height requires a value"
      LINE_HEIGHT="$2"; shift 2 ;;
    --line-height=*)
      LINE_HEIGHT="${1#*=}"; shift ;;
    --out-dir)
      [[ $# -ge 2 ]] || die "--out-dir requires a value"
      OUT_DIR="$2"; shift 2 ;;
    --out-dir=*)
      OUT_DIR="${1#*=}"; shift ;;
    --name)
      [[ $# -ge 2 ]] || die "--name requires a value"
      NAME="$2"; shift 2 ;;
    --name=*)
      NAME="${1#*=}"; shift ;;
    --cwd)
      [[ $# -ge 2 ]] || die "--cwd requires a value"
      TARGET_CWD="$2"; shift 2 ;;
    --cwd=*)
      TARGET_CWD="${1#*=}"; shift ;;
    --timeout)
      [[ $# -ge 2 ]] || die "--timeout requires a value"
      TIMEOUT="$2"; TIMEOUT_SET=1; shift 2 ;;
    --timeout=*)
      TIMEOUT="${1#*=}"; TIMEOUT_SET=1; shift ;;
    --env)
      [[ $# -ge 2 ]] || die "--env requires KEY=VALUE"
      ENV_PAIRS+=("$2"); shift 2 ;;
    --env=*)
      ENV_PAIRS+=("${1#*=}"); shift ;;
    --env-file)
      [[ $# -ge 2 ]] || die "--env-file requires a path"
      ENV_FILES+=("$2"); shift 2 ;;
    --env-file=*)
      ENV_FILES+=("${1#*=}"); shift ;;
    --meta)
      [[ $# -ge 2 ]] || die "--meta requires KEY=VALUE"
      META_PAIRS+=("$2"); shift 2 ;;
    --meta=*)
      META_PAIRS+=("${1#*=}"); shift ;;
    --title)
      [[ $# -ge 2 ]] || die "--title requires a value"
      TITLE="$2"; shift 2 ;;
    --title=*)
      TITLE="${1#*=}"; shift ;;
    --filter-exclude)
      [[ $# -ge 2 ]] || die "--filter-exclude requires a regular expression"
      FILTER_EXCLUDES+=("$2"); shift 2 ;;
    --filter-exclude=*)
      FILTER_EXCLUDES+=("${1#*=}"); shift ;;
    --filter-include)
      [[ $# -ge 2 ]] || die "--filter-include requires a regular expression"
      FILTER_INCLUDES+=("$2"); shift 2 ;;
    --filter-include=*)
      FILTER_INCLUDES+=("${1#*=}"); shift ;;
    --redact)
      [[ $# -ge 2 ]] || die "--redact requires a regular expression"
      REDACT_PATTERNS+=("$2"); shift 2 ;;
    --redact=*)
      REDACT_PATTERNS+=("${1#*=}"); shift ;;
    --shell)
      SHELL_MODE=1; shift ;;
    --no-image)
      NO_IMAGE=1; shift ;;
    -h|--help)
      usage; exit 0 ;;
    --)
      shift; break ;;
    -*)
      die "unknown option: $1 (use -- before command arguments)" ;;
    *)
      break ;;
  esac
done

while [[ $# -gt 0 ]]; do
  CMD+=("$1")
  shift
done
[[ ${#CMD[@]} -gt 0 ]] || die "no command specified (use -- <command> [args...])"
if [[ $SHELL_MODE -eq 1 ]]; then
  [[ ${#CMD[@]} -eq 1 ]] \
    || die "--shell expects exactly one command string after -- (quote the whole command)"
  CMD_STR="${CMD[0]}"
fi

validate_positive_int "--width" "$WIDTH"
validate_positive_int "--font-size" "$FONT_SIZE"
if [[ -n "$LINE_HEIGHT" ]]; then
  validate_positive_int "--line-height" "$LINE_HEIGHT"
else
  LINE_HEIGHT=$((FONT_SIZE + 6))
fi
[[ -n "$NAME" ]] || die "--name must not be empty"
[[ "$NAME" != */* ]] || die "--name must not contain /"
[[ -d "$TARGET_CWD" ]] || die "working directory not found: $TARGET_CWD"
TARGET_CWD="$(cd "$TARGET_CWD" && pwd)"

if [[ $TIMEOUT_SET -eq 1 ]]; then
  [[ -n "$TIMEOUT" ]] || die "--timeout must not be empty"
  [[ "$TIMEOUT" =~ ^[0-9]+([.][0-9]+)?[smhd]?$ ]] \
    || die "--timeout must be a duration like 30s, 5m, or 1h: $TIMEOUT"
  if command -v timeout >/dev/null 2>&1; then
    TIMEOUT_CMD="timeout"
  elif command -v gtimeout >/dev/null 2>&1; then
    TIMEOUT_CMD="gtimeout"
  else
    die "--timeout requires GNU timeout or macOS gtimeout (install coreutils)"
  fi
fi

# Parse --env-file inputs.
for env_file in ${ENV_FILES[@]+"${ENV_FILES[@]}"}; do
  [[ -f "$env_file" ]] || die "env file not found: $env_file"
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    if [[ -z "$line" || "$line" == \#* ]]; then
      continue
    fi
    line="${line#export }"
    ENV_PAIRS+=("$line")
  done < "$env_file"
done

# Validate environment variable names.
for pair in ${ENV_PAIRS[@]+"${ENV_PAIRS[@]}"}; do
  [[ "$pair" == *=* ]] || die "--env expects KEY=VALUE: $pair"
  key="${pair%%=*}"
  [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || die "invalid environment variable name: $key"
done

# Validate regex options and render dependencies before running the command.
for pat in ${FILTER_EXCLUDES[@]+"${FILTER_EXCLUDES[@]}"}; do
  validate_regex "--filter-exclude" "$pat"
done
for pat in ${FILTER_INCLUDES[@]+"${FILTER_INCLUDES[@]}"}; do
  validate_regex "--filter-include" "$pat"
done
for pat in ${REDACT_PATTERNS[@]+"${REDACT_PATTERNS[@]}"}; do
  validate_redact_pattern "$pat"
done
if [[ $NO_IMAGE -eq 0 ]]; then
  setup_render_dependencies
fi

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
RAW_LOG="$OUT_DIR/$NAME.raw.log"
TRANSCRIPT="$OUT_DIR/$NAME.log"
PNG="$OUT_DIR/$NAME.png"

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/run_and_screenshot.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

# Run the command and capture both stdout/stderr and set -x trace.
set +e
if [[ $SHELL_MODE -eq 1 ]]; then
  (
    cd "$TARGET_CWD"
    for pair in ${ENV_PAIRS[@]+"${ENV_PAIRS[@]}"}; do
      export "$pair"
    done
    if [[ $TIMEOUT_SET -eq 1 ]]; then
      "$TIMEOUT_CMD" "$TIMEOUT" bash -x -c "$CMD_STR"
    else
      bash -x -c "$CMD_STR"
    fi
  ) > "$RAW_LOG" 2>&1
  CMD_RC=$?
else
  (
    cd "$TARGET_CWD"
    for pair in ${ENV_PAIRS[@]+"${ENV_PAIRS[@]}"}; do
      export "$pair"
    done
    set -x
    if [[ $TIMEOUT_SET -eq 1 ]]; then
      "$TIMEOUT_CMD" "$TIMEOUT" "${CMD[@]}"
    else
      "${CMD[@]}"
    fi
  ) > "$RAW_LOG" 2>&1
  CMD_RC=$?
fi
set -e

apply_redactions() {
  local file="$1" pat delimiter tmp
  for pat in ${REDACT_PATTERNS[@]+"${REDACT_PATTERNS[@]}"}; do
    delimiter="$(pick_sed_delimiter "$pat")" \
      || die "cannot choose sed delimiter for --redact: $pat"
    tmp="$WORK_DIR/redact.$$.tmp"
    if sed -E "s${delimiter}${pat}${delimiter}<redacted>${delimiter}g" "$file" > "$tmp"; then
      mv "$tmp" "$file"
    else
      rm -f "$tmp"
      die "redact failed for --redact pattern: $pat"
    fi
  done
}

if [[ ${#REDACT_PATTERNS[@]} -gt 0 ]]; then
  apply_redactions "$RAW_LOG"
fi

# Build the displayed output: remove trace-control noise and apply line filters.
cp "$RAW_LOG" "$WORK_DIR/display.log"
grep -v -E '^\+ set (\+|-)?x$' "$WORK_DIR/display.log" > "$WORK_DIR/display.tmp" || true
mv "$WORK_DIR/display.tmp" "$WORK_DIR/display.log"
for pat in ${FILTER_EXCLUDES[@]+"${FILTER_EXCLUDES[@]}"}; do
  filter_rc=0
  grep -v -E -- "$pat" "$WORK_DIR/display.log" > "$WORK_DIR/display.tmp" || filter_rc=$?
  if (( filter_rc > 1 )); then
    rm -f "$WORK_DIR/display.tmp"
    die "--filter-exclude failed for pattern: $pat"
  fi
  mv "$WORK_DIR/display.tmp" "$WORK_DIR/display.log"
done
if [[ ${#FILTER_INCLUDES[@]} -gt 0 ]]; then
  include_re=""
  for pat in ${FILTER_INCLUDES[@]+"${FILTER_INCLUDES[@]}"}; do
    if [[ -z "$include_re" ]]; then
      include_re="$pat"
    else
      include_re="$include_re|$pat"
    fi
  done
  filter_rc=0
  grep -E -- "$include_re" "$WORK_DIR/display.log" > "$WORK_DIR/display.tmp" || filter_rc=$?
  if (( filter_rc > 1 )); then
    rm -f "$WORK_DIR/display.tmp"
    die "--filter-include failed for combined pattern: $include_re"
  fi
  mv "$WORK_DIR/display.tmp" "$WORK_DIR/display.log"
fi

GIT_LINE=""
if git -C "$TARGET_CWD" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git_branch="$(git -C "$TARGET_CWD" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  git_commit="$(git -C "$TARGET_CWD" rev-parse --short HEAD 2>/dev/null || true)"
  if [[ -n "$git_branch" || -n "$git_commit" ]]; then
    GIT_LINE="Git          : ${git_branch:-unknown} @ ${git_commit:-unknown}"
  fi
fi

is_secret_env_key() {
  local key="$1"
  [[ "$key" =~ (TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|ACCESS_KEY|PRIVATE_KEY) ]]
}

{
  echo "================================================================================"
  echo " $TITLE"
  echo "================================================================================"
  echo "Date (UTC)   : $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
  echo "Host         : $(uname -srm)"
  echo "CWD          : $TARGET_CWD"
  if [[ -n "$GIT_LINE" ]]; then
    echo "$GIT_LINE"
  fi
  if [[ ${#ENV_PAIRS[@]} -gt 0 ]]; then
    echo "Environment overrides:"
    for pair in ${ENV_PAIRS[@]+"${ENV_PAIRS[@]}"}; do
      key="${pair%%=*}"
      value="${pair#*=}"
      if is_secret_env_key "$key"; then
        value="<redacted>"
      fi
      echo "  $key=$value"
    done
  fi
  if [[ ${#META_PAIRS[@]} -gt 0 ]]; then
    echo "Metadata:"
    for pair in ${META_PAIRS[@]+"${META_PAIRS[@]}"}; do
      echo "  $pair"
    done
  fi
  echo
  echo "------------------------------ command output -------------------------------"
  cat "$WORK_DIR/display.log"
  echo "------------------------------ final conclusion -----------------------------"
  echo "Command exit code: $CMD_RC"
  echo "Result: $([[ $CMD_RC -eq 0 ]] && echo PASS || echo FAIL)"
} > "$TRANSCRIPT"

if [[ ${#REDACT_PATTERNS[@]} -gt 0 ]]; then
  apply_redactions "$TRANSCRIPT"
fi

cat "$TRANSCRIPT"
echo
echo "Raw log    : $RAW_LOG"
echo "Transcript : $TRANSCRIPT"

if [[ $NO_IMAGE -eq 1 ]]; then
  exit "$CMD_RC"
fi

cat > "$WORK_DIR/render_terminal.js" <<'JS'
const fs = require('fs');
const sharp = require(process.env.SHARP_ENTRY || 'sharp');

const inputPath = process.argv[2];
const outputPath = process.argv[3];
const widthMax = Number(process.env.RS_WIDTH || '180');
const fontSize = Number(process.env.RS_FONT_SIZE || '15');
const lineHeight = Number(process.env.RS_LINE_HEIGHT || String(fontSize + 6));
const padding = 26;

const raw = fs.readFileSync(inputPath, 'utf8');
const clean = raw
  .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, '')
  .replace(/\r\n/g, '\n')
  .split('\n')
  .map((line) => {
    const parts = line.split('\r').filter((part) => part.length > 0);
    return parts.length ? parts[parts.length - 1] : '';
  })
  .join('\n')
  .replace(/\t/g, '    ')
  .replace(/[^\x09\x0a\x20-\x7e]/g, '?');

const wrapped = [];
for (const line of clean.split('\n')) {
  if (line.length === 0) {
    wrapped.push('');
    continue;
  }
  for (let i = 0; i < line.length; i += widthMax) {
    wrapped.push(line.slice(i, i + widthMax));
  }
}

function esc(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;')
          .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');
}

const width = Math.ceil(padding * 2 + widthMax * fontSize * 0.602);
const height = padding * 2 + wrapped.length * lineHeight;
const rows = wrapped.map((line, idx) => {
  const isCmd = /^\++ /.test(line);
  const isPass = /\bResult:\s*PASS\b|\bFAIL:\s*0\b|\bexit code:\s*0\b|:\s*PASS$/i.test(line);
  const isHead = idx === 1 || /^===|^Result:|^----|^final conclusion/.test(line);
  const isWarn = /^Warning:|warning:/i.test(line);
  const isFail = /\bResult:\s*FAIL\b|\bFAIL:\s*[1-9]\d*\b|\bexit code:\s*[1-9]\d*\b/i.test(line);
  const color = isFail ? '#ff8a8a' : (isPass ? '#8dff9a' : (isHead ? '#8fd7ff' : (isCmd ? '#ffd580' : (isWarn ? '#ffe07a' : '#e8e8e8'))));
  const weight = (isPass || isHead) ? 'bold' : 'normal';
  const y = padding + idx * lineHeight + fontSize;
  return `<text x="${padding}" y="${y}" font-family="DejaVu Sans Mono, monospace" ` +
         `font-size="${fontSize}" font-weight="${weight}" fill="${color}" ` +
         `xml:space="preserve">${esc(line)}</text>`;
}).join('\n');

const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">
<rect width="100%" height="100%" fill="#121212"/>
${rows}
</svg>`;

sharp(Buffer.from(svg)).png().toFile(outputPath).then(() => {
  console.log('Screenshot : ' + outputPath);
}).catch((err) => {
  console.error('Failed to render PNG: ' + err.message);
  process.exit(1);
});
JS

set +e
RS_WIDTH="$WIDTH" RS_FONT_SIZE="$FONT_SIZE" RS_LINE_HEIGHT="$LINE_HEIGHT" \
  node "$WORK_DIR/render_terminal.js" "$TRANSCRIPT" "$PNG"
RENDER_RC=$?
set -e
if (( RENDER_RC != 0 )); then
  echo "ERROR: PNG rendering failed (exit $RENDER_RC); command exit code was $CMD_RC" >&2
  exit 3
fi

exit "$CMD_RC"
