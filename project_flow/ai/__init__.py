"""Sprint 08 / ETAP C: AI provider layer (provider-neutral contract, adapters, endpoint policy, orchestration).

The model is never a source of truth: it receives a bounded, authorised selection of records and may only propose
answer text that the deterministic validator (`copilot.validate`) accepts. External providers are off by default.
"""
