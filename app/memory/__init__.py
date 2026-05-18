"""
Mem0-inspired conversational memory implementation.

This package provides multiple classes for long‑term memory:

* ``QdrantMemoryManager`` – a low‑level wrapper around the Qdrant
  vector database.
* ``Mem0MemoryManager`` – a local emulation of mem0 using Qdrant (useful
  when the real mem0 package is unavailable).
* ``Mem0QdrantMemory`` – a high‑level wrapper around the official
  mem0 Python SDK configured to use Qdrant.  This class exposes
  methods like ``add``, ``search``, ``update`` and ``delete`` and is
  the recommended way to interact with mem0 when the package is installed.

These managers are intended for different scenarios; see the mem0
documentation for more on memory operations:contentReference[oaicite:8]{index=8}.
"""

 # noqa: F401
# from .mem0_memory_manager import Mem0MemoryManager  # noqa: F401
from .mem0_qdrant_memory import Mem0QdrantMemory  # noqa: F401
