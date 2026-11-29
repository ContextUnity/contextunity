# Router transformers

Router transformers are Router-local adapters only. They must not import Brain
ingestion domains or execute ingestion stages. ContextBase owns document
loading, parsing, normalization, and publication orchestration. Brain owns the
canonical source lifecycle and persistence; Router reaches it through the
admitted SDK and platform-tool boundaries.
