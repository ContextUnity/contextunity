"""Fixed bounds for bounded Forge workspace operations."""

_MAX_AST_PATTERN_CHARS = 4096
_MAX_AST_PATHS = 16
_MAX_AST_RESULTS = 100
_MAX_AST_TIMEOUT_SECONDS = 30
_MAX_AST_INPUT_FILES = 4_096
_MAX_AST_FILE_BYTES = 8 * 1024 * 1024
_MAX_AST_INPUT_BYTES = 64 * 1024 * 1024
_AST_SUFFIXES = {
    "javascript": frozenset({".js", ".jsx"}),
    "python": frozenset({".py", ".pyi"}),
    "typescript": frozenset({".ts", ".tsx"}),
}
_MAX_OUTPUT_BYTES = 512 * 1024
_MAX_SNIPPET_CHARS = 4096
_MAX_SNIPPET_LINES = 8
_MAX_QUERY_DEPTH = 8
_MAX_QUERY_LIMIT = 100
_MAX_QUERY_SELECTOR_CHARS = 512
MAX_QUERY_DEPTH = _MAX_QUERY_DEPTH
MAX_QUERY_LIMIT = _MAX_QUERY_LIMIT
MAX_QUERY_SELECTOR_CHARS = _MAX_QUERY_SELECTOR_CHARS
_MAX_CHECKPOINT_EXPECTED_PATHS = 256
_MAX_CHECKPOINT_REPORTED_PATHS = 64
_MAX_CHECKPOINT_PATH_CHARS = 512
_MAX_CHECKPOINT_GIT_BYTES = 4 * 1024 * 1024
_MAX_CHECKPOINT_CONTENT_FILES = 4_096
_MAX_CHECKPOINT_FILE_BYTES = 4 * 1024 * 1024
_MAX_CHECKPOINT_CONTENT_BYTES = 16 * 1024 * 1024
_SOURCE_SUFFIXES = frozenset(
    {".js", ".jsx", ".proto", ".py", ".pyi", ".toml", ".ts", ".tsx", ".vue", ".yaml", ".yml"}
)
_AST_LANGUAGES = frozenset({"javascript", "python", "typescript"})
AST_SOURCE_ROOTS = frozenset({"packages", "services", "extensions"})
MAX_EVENT_WAIT_MS = 30_000
