from dataclasses import dataclass


@dataclass(slots=True)
class HealthState:
    started: bool = False
    draining: bool = False

    @property
    def ready(self) -> bool:
        return self.started and not self.draining

    def mark_started(self) -> None:
        self.started = True

    def begin_shutdown(self) -> None:
        self.draining = True
