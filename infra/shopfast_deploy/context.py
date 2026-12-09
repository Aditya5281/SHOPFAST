"""Shared state passed to every deployment stage."""
from dataclasses import dataclass, field

from .arm import Arm
from .config import Config


@dataclass
class Context:
    cfg: Config
    arm: Arm
    out: dict = field(default_factory=dict)  # values produced by one stage and consumed by another (ids, urls...)
