#!/bin/bash
# ContextUnity Tmux Workspace Generator

echo "Checking tmux sessions..."

# CU-DEV: Tabs for contextunity/services/* -> cd into each and run "mise run <service>"
if ! tmux has-session -t CU-DEV 2>/dev/null; then
    echo "Creating CU-DEV session..."
    DEV_DIR="$HOME/Projects/contextunity/services"
    if [ -d "$DEV_DIR" ]; then
        cd "$DEV_DIR" || exit 1
        first=true
        for dir in */ ; do
            [ -d "$dir" ] || continue
            dir=${dir%/}
            if [ "$first" = true ]; then
                tmux new-session -d -s CU-DEV -n "$dir" -c "$PWD/$dir"
                first=false
            else
                tmux new-window -t CU-DEV -n "$dir" -c "$PWD/$dir"
            fi

            # Check if dev task exists for this directory, else fallback to dir name
            if (cd "$dir" && mise tasks | grep -q "^dev "); then
                tmux send-keys -t CU-DEV:"$dir" "mise run dev" C-m
            elif (cd "$dir" && mise tasks | grep -q "^$dir "); then
                tmux send-keys -t CU-DEV:"$dir" "mise run $dir" C-m
            else
                echo "No dev or specific mise task '$dir' found for $dir"
            fi
        done
    else
        echo "Directory $DEV_DIR not found!"
    fi
else
    echo "Session CU-DEV already exists."
fi

echo "=========================================="
echo "Tmux workspaces are ready!"
echo "Use 'tmux attach -t CU-DEV' to connect to services."
