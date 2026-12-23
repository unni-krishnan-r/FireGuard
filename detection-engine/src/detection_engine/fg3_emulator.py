"""Synthetic FG3 only, bound to the loopback emulator."""
from .fg3_receipts import ReceiptStore, ReceiptDelivery, ReceiptStatus
from .restart import RestartRuntime


class FG3EmulatorRuntime(RestartRuntime):
    """Use a new synthetic database. Generic export and status entry points stay closed."""
    _proof_store = ReceiptStore

    def __init__(self, cfg, keys):
        if (not cfg.binding or cfg.binding.environment != "synthetic" or cfg.binding.destination
                or not cfg.binding.source.synthetic or cfg.telemetry_every != 1):
            raise ValueError("synthetic full telemetry binding required")
        super().__init__(cfg, keys)

    def start_emulator(self, *, attempts, rate=3):
        self._ready()
        if self.delivery or self.publisher:
            raise ValueError("emulator already started")
        from .firestore_emulator import FirestoreEmulator, require_emulators
        require_emulators()
        binding = self.cfg.binding
        self.delivery = ReceiptDelivery(
            self.store, lambda: FirestoreEmulator(binding.source, binding=binding),
            budget=attempts, rate=rate)
        self.publisher = ReceiptStatus(self)
        return self.delivery, self.publisher
