"""Retired compiler trace-injection boundary.

Terminal execution evidence is finalized by the secured execution service after
the graph run completes.  The compiler deliberately exposes no ``_trace`` node
or platform-tool binding, so graph manifests cannot acquire a second Brain
trace writer.
"""
