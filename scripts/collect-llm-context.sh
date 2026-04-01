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

# 1. Active Plans (not in done)
mapfile -t active_plans < <(find plans -name '*.md' -type f -not -path "*/done/*" 2>/dev/null | sort || true)
compile_files "01_plans_active.md" "${active_plans[@]}"

# 2. Done Plans
mapfile -t done_plans < <(find plans -name '*.md' -type f -path "*/done/*" 2>/dev/null | sort || true)
compile_files "02_plans_done.md" "${done_plans[@]}"

# 3. Website Docs
mapfile -t website_docs < <(find docs/website/src/content/docs -name '*.md' -type f 2>/dev/null | sort || true)
compile_files "03_website_docs.md" "${website_docs[@]}"

# 4. Rules & Skills
mapfile -t rules_skills < <(find rules .agent/skills -name '*.md' -type f 2>/dev/null | sort || true)
compile_files "04_rules_and_skills.md" "${rules_skills[@]}"

# 5. Fulldoc + README + AGENTS.md
fulldoc_files=()
[[ -f "docs/contextunity-fulldoc.md" ]] && fulldoc_files+=("docs/contextunity-fulldoc.md")
[[ -f "README.md" ]] && fulldoc_files+=("README.md")
[[ -f "AGENTS.md" ]] && fulldoc_files+=("AGENTS.md")

mapfile -t service_agents < <(find services -maxdepth 2 -name 'AGENTS.md' -type f 2>/dev/null | sort || true)
for sa in "${service_agents[@]}"; do
    if [[ -n "$sa" ]]; then
        fulldoc_files+=("$sa")
    fi
done

compile_files "05_fulldoc_and_agents.md" "${fulldoc_files[@]}"

echo "✓ Context successfully assembled in ${OUTPUT_DIR}/"
