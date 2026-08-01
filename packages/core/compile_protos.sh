#!/bin/bash
set -e

PROTO_DIR="protos"
OUT_DIR="src/contextunity/core"

# Compile all protos directly into the contextunity.core package root.
# No separate generated/ directory — all stubs live alongside the code.
# --mypy_out / --mypy_grpc_out (mypy-protobuf) emit typed *.pyi and
# *_pb2_grpc.pyi stubs so the gRPC service stub classes are fully typed.
uv run python -m grpc_tools.protoc \
    -Iprotos \
    --python_out=src/contextunity/core \
    --grpc_python_out=src/contextunity/core \
    --mypy_out=src/contextunity/core \
    --mypy_grpc_out=src/contextunity/core \
    protos/*.proto

# Fix imports: protoc and mypy-protobuf generate top-level sibling imports,
# but every generated module lives inside the contextunity.core package.
find $OUT_DIR -maxdepth 1 \( -name "*_pb2.py" -o -name "*_pb2_grpc.py" -o -name "*.pyi" \) | while read file; do
    sed -E -i 's/^import ([a-z_]+_pb2) as /from . import \1 as /' "$file"
done

echo "Protos compiled to $OUT_DIR"
echo "Stubs: brain, contextunit, router, worker, shield, admin"

echo "Formatting generated python files to comply with linters..."
uv run ruff check --fix "$OUT_DIR"/*_pb2*.py*
uv run ruff format "$OUT_DIR"/*_pb2*.py*
echo "Formatting complete!"
