#!/bin/bash
# Schema Isolation Migration Script
#
# Migrates from separate Brain/Commerce databases to unified PostgreSQL
# with schema isolation.
#
# Prerequisites:
#   - PostgreSQL 15+ with pgvector extension
#   - Backup of both databases
#
# Usage:
#   ./migrate_to_unified_db.sh [--dry-run] [--backup]
#
# Schemas:
#   - public: Shared extensions (vector, ltree)
#   - commerce: Django/Oscar tables
#   - brain: Knowledge graph, embeddings, taxonomy

set -e

# Configuration
UNIFIED_DB="${UNIFIED_DB:-contextunity}"
UNIFIED_HOST="${DB_HOST:-localhost}"
UNIFIED_PORT="${DB_PORT:-5432}"

COMMERCE_USER="${COMMERCE_USER:-commerce}"
BRAIN_USER="${BRAIN_USER:-brain}"
ADMIN_USER="${ADMIN_USER:-postgres}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() { echo -e "${GREEN}[INFO]${NC} $1"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Parse arguments
DRY_RUN=false
BACKUP=false
for arg in "$@"; do
    case $arg in
        --dry-run)
            DRY_RUN=true
            log_warn "DRY RUN - no changes will be made"
            ;;
        --backup)
            BACKUP=true
            ;;
    esac
done

# SQL commands
create_unified_db() {
    cat << 'EOF'
-- Create unified database (run as superuser)
CREATE DATABASE contextunity;

\c contextunity

-- Create schemas
CREATE SCHEMA IF NOT EXISTS commerce;
CREATE SCHEMA IF NOT EXISTS brain;

-- Enable shared extensions in public schema
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS ltree;

-- Create users if not exist
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'commerce') THEN
        CREATE ROLE commerce WITH LOGIN PASSWORD 'commerce_dev';
    END IF;
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'brain') THEN
        CREATE ROLE brain WITH LOGIN PASSWORD 'brain_dev';
    END IF;
END
$$;

-- Grant schema permissions
GRANT USAGE ON SCHEMA commerce TO commerce;
GRANT CREATE ON SCHEMA commerce TO commerce;
GRANT ALL ON ALL TABLES IN SCHEMA commerce TO commerce;
GRANT ALL ON ALL SEQUENCES IN SCHEMA commerce TO commerce;
ALTER DEFAULT PRIVILEGES IN SCHEMA commerce GRANT ALL ON TABLES TO commerce;
ALTER DEFAULT PRIVILEGES IN SCHEMA commerce GRANT ALL ON SEQUENCES TO commerce;

GRANT USAGE ON SCHEMA brain TO brain;
GRANT CREATE ON SCHEMA brain TO brain;
GRANT ALL ON ALL TABLES IN SCHEMA brain TO brain;
GRANT ALL ON ALL SEQUENCES IN SCHEMA brain TO brain;
ALTER DEFAULT PRIVILEGES IN SCHEMA brain GRANT ALL ON TABLES TO brain;
ALTER DEFAULT PRIVILEGES IN SCHEMA brain GRANT ALL ON SEQUENCES TO brain;

-- Cross-schema read access for integration
GRANT USAGE ON SCHEMA brain TO commerce;
GRANT SELECT ON ALL TABLES IN SCHEMA brain TO commerce;

GRANT USAGE ON SCHEMA commerce TO brain;
GRANT SELECT ON ALL TABLES IN SCHEMA commerce TO brain;

-- Public schema for shared extensions
GRANT USAGE ON SCHEMA public TO commerce;
GRANT USAGE ON SCHEMA public TO brain;

-- Set default search paths
ALTER ROLE commerce SET search_path TO commerce, public;
ALTER ROLE brain SET search_path TO brain, public;

\echo 'Unified database setup complete!'
EOF
}

# Display SQL
log_info "Generated SQL for unified database:"
echo "-----------------------------------"
create_unified_db
echo "-----------------------------------"

if [ "$DRY_RUN" = true ]; then
    log_info "DRY RUN complete. To execute, run without --dry-run"
    exit 0
fi

# Backup if requested
if [ "$BACKUP" = true ]; then
    log_info "Creating backups..."
    TIMESTAMP=$(date +%Y%m%d_%H%M%S)
    
    if psql -h "$UNIFIED_HOST" -p "$UNIFIED_PORT" -U "$ADMIN_USER" -lqt | grep -qw "commerce"; then
        pg_dump -h "$UNIFIED_HOST" -p "$UNIFIED_PORT" -U "$ADMIN_USER" commerce > "backup_commerce_${TIMESTAMP}.sql"
        log_info "Commerce backup: backup_commerce_${TIMESTAMP}.sql"
    fi
    
    if psql -h "$UNIFIED_HOST" -p "5433" -U "$ADMIN_USER" -lqt | grep -qw "brain"; then
        pg_dump -h "$UNIFIED_HOST" -p "5433" -U "$ADMIN_USER" brain > "backup_brain_${TIMESTAMP}.sql"
        log_info "Brain backup: backup_brain_${TIMESTAMP}.sql"
    fi
fi

# Execute SQL
log_info "Creating unified database..."
create_unified_db | psql -h "$UNIFIED_HOST" -p "$UNIFIED_PORT" -U "$ADMIN_USER" postgres

log_info "Migration complete!"
log_info ""
log_info "Next steps:"
log_info "1. Update Django settings to use: postgresql://commerce:commerce_dev@localhost:5432/contextunity"
log_info "   Add to OPTIONS: '-c search_path=commerce,public'"
log_info "2. Update Brain to use: postgresql://brain:brain_dev@localhost:5432/contextunity"
log_info "3. Run Django migrations: python manage.py migrate"
log_info "4. Run Brain migrations: alembic upgrade head"
