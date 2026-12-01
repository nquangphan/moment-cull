#!/usr/bin/env python3
"""Independent download process. Its only inputs are an app data directory and a model ID."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.model_store import ModelStore


def main():
    store = ModelStore(Path(sys.argv[1]))
    names = sys.argv[2:] or list(store.entries)
    for name in names:
        def progress(done, total):
            print(json.dumps(dict(model=name, stage="model", done=done, total=total)), flush=True)
        store.install(name, progress, lambda: None)


if __name__ == "__main__":
    main()
