import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from app.observability.metrics import SIMULATION_EVENTS


class CpuSimulationController:
    """Single-process guard for bounded local CPU demonstrations.

    Multiple service replicas require a distributed lock, which is deliberately
    outside the scope of this local-only simulator.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "active": False,
            "simulation_type": None,
            "started_at": None,
            "expected_end_at": None,
            "status": "inactive",
        }

    def start(self, duration_seconds: int, intensity_percent: int) -> dict[str, Any] | None:
        started_at = datetime.now(UTC)
        expected_end_at = started_at + timedelta(seconds=duration_seconds)
        with self._lock:
            if self._state["active"]:
                return None
            self._state = {
                "active": True,
                "simulation_type": "cpu",
                "started_at": started_at,
                "expected_end_at": expected_end_at,
                "status": "running",
            }
            result = dict(self._state)

        self._launch(duration_seconds, intensity_percent)
        return result

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def reset(self) -> None:
        """Restore inactive state; used by deterministic unit-test fixtures."""
        with self._lock:
            self._state = {
                "active": False,
                "simulation_type": None,
                "started_at": None,
                "expected_end_at": None,
                "status": "inactive",
            }

    def _launch(self, duration_seconds: int, intensity_percent: int) -> None:
        worker = threading.Thread(
            target=self._execute,
            args=(duration_seconds, intensity_percent),
            name="bounded-cpu-simulation",
            daemon=True,
        )
        worker.start()

    def _execute(self, duration_seconds: int, intensity_percent: int) -> None:
        final_status = "completed"
        try:
            self._run_load(duration_seconds, intensity_percent)
            SIMULATION_EVENTS.labels(simulation_type="cpu", result="completed").inc()
        except Exception:
            final_status = "failed"
            SIMULATION_EVENTS.labels(simulation_type="cpu", result="failed").inc()
        finally:
            with self._lock:
                self._state["active"] = False
                self._state["status"] = final_status

    @staticmethod
    def _run_load(duration_seconds: int, intensity_percent: int) -> None:
        end_at = time.perf_counter() + duration_seconds
        interval_seconds = 0.1
        busy_seconds = interval_seconds * intensity_percent / 100
        while time.perf_counter() < end_at:
            cycle_started = time.perf_counter()
            while (
                time.perf_counter() - cycle_started < busy_seconds
                and time.perf_counter() < end_at
            ):
                pass
            remaining = interval_seconds - (time.perf_counter() - cycle_started)
            if remaining > 0:
                time.sleep(min(remaining, max(0, end_at - time.perf_counter())))


cpu_controller = CpuSimulationController()
