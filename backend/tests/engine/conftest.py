"""Lets the v0 tests run unchanged against the moved package."""

import sys

import app.analysis.engine as engine
from app.analysis.engine import schema, synthetic

sys.modules["frontier_engine"] = engine
sys.modules["frontier_engine.schema"] = schema
sys.modules["frontier_engine.synthetic"] = synthetic
