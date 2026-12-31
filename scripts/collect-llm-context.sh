#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# collect-llm-context.sh
#
# Assembles active ContextUnity documentation into 3 consolidated
# markdown files for optimized LLM context injection.
# ──────────────────────────────────────────────────────────────
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTPUT_DIR="${REPO_ROOT}/docs/contextunity-llm-context"

echo "🧹 Cleaning output directory..."
rm -rf "$OUTPUT_DIR"
mkdir -p "$OUTPUT_DIR"

cd "$REPO_ROOT"

# Helper function to compile multiple files into one big file
compile_files() {
    local target_file="$OUTPUT_DIR/$1"
    shift
    local file_list=("$@")

    echo ">> Compiling ${#file_list[@]} files into $(basename "$target_file")..."

    > "$target_file"
    for file in "${file_list[@]}"; do
        if [[ -f "$file" ]]; then
            echo -e "\n\n# ==========================================================================" >> "$target_file"
            echo -e "# FILE: $file" >> "$target_file"
            echo -e "# ==========================================================================\n" >> "$target_file"
            sed 's/[[:blank:]]*$//' "$file" >> "$target_file"
        fi
    done
}

# 1. Documentation
mapfile -t docs_files < <(find docs -path docs/contextunity-llm-context -prune -o -path docs/audit -prune -o -path docs/handoff -prune -o -path docs/plans -prune -o -path docs/specs -prune -o -path docs/memories -prune -o -name '*.md' -type f -print | sort || true)
compile_files "01_docs.md" "${docs_files[@]}"

# 2. Website Docs
mapfile -t website_docs < <(find website/pages -name '*.md.in' -type f 2>/dev/null | sort || true)
compile_files "02_website_docs.md" "${website_docs[@]}"

# 3. Rules, Skills, README, AGENTS
rules_skills_agents=()
[[ -f "README.md" ]] && rules_skills_agents+=("README.md")
[[ -f "AGENTS.md" ]] && rules_skills_agents+=("AGENTS.md")
[[ -f "docs/specs/README.md" ]] && rules_skills_agents+=("docs/specs/README.md")
[[ -f "docs/specs/AGENTS.md" ]] && rules_skills_agents+=("docs/specs/AGENTS.md")
[[ -f "docs/specs/audit/README.md" ]] && rules_skills_agents+=("docs/specs/audit/README.md")

mapfile -t rules_skills < <(find rules .agents/skills -name '*.md' -type f 2>/dev/null | sort || true)
for rs in "${rules_skills[@]}"; do
    rules_skills_agents+=("$rs")
done

mapfile -t service_agents < <(find packages extensions services -maxdepth 2 -name 'AGENTS.md' -type f 2>/dev/null | sort || true)
for sa in "${service_agents[@]}"; do
    if [[ -n "$sa" ]]; then
        rules_skills_agents+=("$sa")
    fi
done

compile_files "03_rules_skills_agents.md" "${rules_skills_agents[@]}"

echo "✓ Context successfully assembled in ${OUTPUT_DIR}/"
