"""Technical adapters implementing ``shared.ports`` protocols.

Architecture rule:
- Adapters implement ``shared.ports`` and may use ``shared.contracts``,
  ``shared.infra``, and third-party libraries.
- ``shared.core`` MUST NOT import from ``shared.adapters``.
"""
