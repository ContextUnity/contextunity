#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# collect-llm-context.sh
#
# Collect all .md files from the ContextUnity monorepo into a
# single flat directory using symlinks.  Each symlink name
# encodes the original relative path with "-" as separator:
#
#   services/contextrouter/README.md
#     → docs/contextunity-llm-context/services-contextrouter-README.md
#
# This makes the entire documentation surface available as a
# single directory for LLM tools (Gemini context caching,
# Claude project files, etc.) without duplication.
#
# Usage:
#   ./scripts/collect-llm-context.sh          # default: symlinks
#   ./scripts/collect-llm-context.sh --copy   # hard copies instead
#   ./scripts/collect-llm-context.sh --clean  # remove output dir
# ──────────────────────────────────────────────────────────────
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTPUT_DIR="${REPO_ROOT}/docs/contextunity-llm-context"

# Directories / patterns to exclude
EXCLUDES=(
    '.git'
    '.venv'
    'node_modules'
    '.gemini'
    'docs/contextunity-llm-context'   # self-reference
    '.pytest_cache'
    '__pycache__'
    'dist'
    'done'                            # completed plans
)

MODE="symlink"   # default

for arg in "$@"; do
    case "$arg" in
        --copy)  MODE="copy" ;;
        --clean) rm -rf "$OUTPUT_DIR" && echo "✓ Cleaned $OUTPUT_DIR" && exit 0 ;;
        --help|-h)
            echo "Usage: $0 [--copy|--clean|--help]"
            echo "  (default)  Create symlinks in docs/contextunity-llm-context/"
            echo "  --copy     Use hard copies instead of symlinks"
            echo "  --clean    Remove the output directory"
            exit 0
            ;;
        *) echo "Unknown option: $arg" && exit 1 ;;
    esac
done

# ── Build find excludes ──────────────────────────────────────
FIND_EXCLUDES=()
for ex in "${EXCLUDES[@]}"; do
    FIND_EXCLUDES+=(-not -path "*/${ex}/*")
done

# ── Clean target directory BEFORE find (prevents including old files) ──
echo "🧹 Cleaning output directory..."
rm -rf "$OUTPUT_DIR"
mkdir -p "$OUTPUT_DIR"


# ── Collect files ─────────────────────────────────────────────
cd "$REPO_ROOT"
mapfile -t files < <(find . -name '*.md' "${FIND_EXCLUDES[@]}" -type f | sort)

echo "📚 Collecting ${#files[@]} .md files → $OUTPUT_DIR"

created=0
for file in "${files[@]}"; do
    # Strip leading ./
    rel="${file#./}"

    # Encode path: services/contextrouter/README.md → services-contextrouter-README.md
    flat_name="${rel//\//-}"

    if [[ "$MODE" == "copy" ]]; then
        cp "$rel" "${OUTPUT_DIR}/${flat_name}"
    else
        # Create relative symlink from output dir to source file
        source_rel="$(realpath --relative-to="$OUTPUT_DIR" "$rel")"
        ln -sf "$source_rel" "${OUTPUT_DIR}/${flat_name}"
    fi
    created=$((created + 1))
done

echo "✓ ${created} files collected (mode: ${MODE})"
echo "  Output: docs/contextunity-llm-context/"

# ── Manifest (for quick reference) ───────────────────────────
manifest="${OUTPUT_DIR}/00-MANIFEST.txt"
{
    echo "# ContextUnity LLM Context Manifest"
    echo "# Generated: $(date -Iseconds)"
    echo "# Mode: ${MODE}"
    echo "# Files: ${created}"
    echo "#"
    echo "# Format: flat-name → original-path"
    echo ""
    for file in "${files[@]}"; do
        rel="${file#./}"
        flat="${rel//\//-}"
        echo "${flat} → ${rel}"
    done
} > "$manifest"

echo "  Manifest: docs/contextunity-llm-context/00-MANIFEST.txt"
