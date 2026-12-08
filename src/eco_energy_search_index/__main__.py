"""Run a synthetic meter-reading ledger example."""

import gc
import os
from tempfile import mkstemp

from . import EcoEnergySearchIndexStore


def main() -> None:
    descriptor, database = mkstemp(suffix=".sqlite")
    os.close(descriptor)
    try:
        store = EcoEnergySearchIndexStore(database)
        record = store.append({"kind": "meter-reading", "status": "active"})
        print(record)
        print(f"verified={store.verify()}")
    finally:
        gc.collect()
        if os.path.exists(database):
            os.unlink(database)


if __name__ == "__main__":
    main()
