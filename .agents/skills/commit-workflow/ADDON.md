# ContextUnity Commit Add-On

Load after the global `commit-workflow` skill when the user has explicitly
approved staging or committing. Keep ContextUnity and Planner commits separate,
stage only declared paths, and inspect status, staged diff, and recent log before
each commit. Choose gates from [verification lanes](../../../docs/testing/verification-lanes.md).

For a behavior-preserving Python split, run:

```bash
python scripts/verify_split_parity.py --before HEAD --source path/to/large.py --target path/to/new_package
```

Do not amend history or push without explicit user approval.
