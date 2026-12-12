from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    nodes: int = 1250
    failures: int = 75
    requests: int = 19900
    seed: int = 72
    link_delay: float = 0.01
    timeout: float = 2.0
    request_interval: float = 1.0
    churn_interval: int = 200
    repair_delay: float = 10.0
    refresh_interval: float = 200.0
    window: int = 500
    recovery_fraction: float = 0.95
    recovery_windows: int = 3
