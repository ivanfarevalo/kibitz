"""Pure core: matching, normalisation and filtering logic.

Rule: nothing in this package imports FastAPI, httpx, sqlite3, onnxruntime or any other I/O
library. It is checked with pyright strict and is the most heavily unit-tested code.
"""
