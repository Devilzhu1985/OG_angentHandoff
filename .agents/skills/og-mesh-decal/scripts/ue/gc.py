"""[runs INSIDE Unreal] Free memory: full garbage collection (no asset changes). params: none."""
import json

import unreal


def run(result_file=None, **_):
    unreal.SystemLibrary.collect_garbage()
    unreal.SystemLibrary.collect_garbage()
    out = {"ok": True, "lines": ["gc done"]}
    json.dump(out, open(result_file, "w"))
    return out
