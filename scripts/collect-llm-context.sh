#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# collect-llm-context.sh
#
# Assembles key ContextUnity documentation into 5 consolidated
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
            cat "$file" >> "$target_file"
        fi
    done
}

# 1. Documentation
mapfile -t docs_files < <(find docs -path docs/website -prune -o -path docs/contextunity-llm-context -prune -o -path docs/plans -prune -o -name '*.md' -type f -print | sort || true)
compile_files "01_docs.md" "${docs_files[@]}"

# 2. Website Docs
mapfile -t website_docs < <(find docs/website/src/content/docs -name '*.md' -type f 2>/dev/null | sort || true)
compile_files "02_website_docs.md" "${website_docs[@]}"

# 3. Rules, Skills, README, AGENTS
rules_skills_agents=()
[[ -f "README.md" ]] && rules_skills_agents+=("README.md")
[[ -f "AGENTS.md" ]] && rules_skills_agents+=("AGENTS.md")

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

# 4. Active Plans (not in done)
mapfile -t active_plans < <(find docs/plans -name '*.md' -type f -not -path "*/done/*" 2>/dev/null | sort || true)
compile_files "04_plans_active.md" "${active_plans[@]}"

# 5. Done Plans
mapfile -t done_plans < <(find docs/plans -name '*.md' -type f -path "*/done/*" 2>/dev/null | sort || true)
compile_files "05_plans_done.md" "${done_plans[@]}"

echo "✓ Context successfully assembled in ${OUTPUT_DIR}/"
