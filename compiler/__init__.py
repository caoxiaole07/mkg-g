"""Compile pipeline: OKF documents -> chunks -> local vector index."""

from compiler.pipeline import CompiledIndex, compile_vault

__all__ = ["CompiledIndex", "compile_vault"]
