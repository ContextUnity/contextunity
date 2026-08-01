# Router transformers

Router transformers are Router-local adapters only. They must not import Brain
ingestion domains or execute ingestion stages. Brain owns ingestion and its
private storage lifecycle; Router reaches it solely through the admitted SDK
and platform-tool boundaries.
