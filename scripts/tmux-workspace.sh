#!/bin/bash
# ContextUnity Tmux Workspace Generator

echo "Checking tmux sessions..."

# 1. CU-PROJECTS
# Tabs by number of folders in Projects/cu-projects
if ! tmux has-session -t CU-PROJECTS 2>/dev/null; then
    echo "Creating CU-PROJECTS session..."
    PROJ_DIR="$HOME/Projects/cu-projects"
    if [ -d "$PROJ_DIR" ]; then
        cd "$PROJ_DIR" || exit 1
        first=true
        for dir in */ ; do
            [ -d "$dir" ] || continue
            dir=${dir%/}
            if [ "$first" = true ]; then
                tmux new-session -d -s CU-PROJECTS -n "$dir" -c "$PWD/$dir"
                first=false
            else
                tmux new-window -t CU-PROJECTS -n "$dir" -c "$PWD/$dir"
            fi
        done
    else
        echo "Directory $PROJ_DIR not found!"
    fi
else
    echo "Session CU-PROJECTS already exists."
fi

# 2. CU-DEV
# Tabs for contextunity/services/* -> cd into each and run "mise run <service>"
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

# 3. CU-STAGE
# Tabs for cu-* hosts from ssh config and ssh into them
if ! tmux has-session -t CU-STAGE 2>/dev/null; then
    echo "Creating CU-STAGE session..."
    # Extract cu-* hosts from ssh config (excluding wildcards like cu-*)
    HOSTS=$(grep -h -i '^\s*Host cu-' ~/.ssh/config.d/* ~/.ssh/config 2>/dev/null | awk '{print $2}' | grep -v '\*' | sort -u)
    
    first=true
    for host in $HOSTS; do
        if [ -z "$host" ]; then
            continue
        fi
        
        if [ "$first" = true ]; then
            tmux new-session -d -s CU-STAGE -n "$host"
            first=false
        else
            tmux new-window -t CU-STAGE -n "$host"
        fi
        # SSH into the host
        tmux send-keys -t CU-STAGE:"$host" "ssh $host" C-m
    done
    if [ "$first" = true ]; then
        echo "No cu-* SSH hosts found in config."
    fi
else
    echo "Session CU-STAGE already exists."
fi

echo "=========================================="
echo "Tmux workspaces are ready!"
echo "Use 'tmux attach -t CU-PROJECTS' to connect to projects."
echo "Use 'tmux attach -t CU-DEV' to connect to services."
echo "Use 'tmux attach -t CU-STAGE' to connect to infrastructure."
