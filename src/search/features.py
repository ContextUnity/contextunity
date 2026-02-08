"""
Search feature flags for PostgreSQL FTS.

These functions are used by Oscar to check search backend capabilities.
Since we use PostgreSQL FTS, we return False for Solr/Elasticsearch.
"""


def is_solr_supported():
    """We don't use Solr."""
    return False


def is_elasticsearch_supported():
    """We don't use Elasticsearch."""
    return False


def is_postgres_supported():
    """We use PostgreSQL FTS."""
    return True
