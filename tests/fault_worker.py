"""Disposable subprocess used by test_process_faults; never opens sockets."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-lab'))
from counter_store import CounterStore

database, phase, request_id = sys.argv[1:]
store = CounterStore(Path(database))
def crash():
    os._exit(73)
store.increment(request_id, 'a', before_commit=crash if phase == 'before' else None,
                after_commit=crash if phase == 'after' else None)
raise SystemExit('Fault point was not reached')
