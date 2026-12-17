"""Anomaly Detection agent package (Owner: Member 5).

Contract: expose `async def run(state: ClaimState) -> dict`.
"""

from app.agents.anomaly_detection.agent import run
from app.agents.anomaly_detection.rules import AnomalyDetectionConfig

__all__ = ["AnomalyDetectionConfig", "run"]
