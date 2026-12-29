"""Run in Nuke terminal mode after editing a Blink kernel."""

import hashlib
import json
from pathlib import Path

import nuke


def describe(name, output, required):
    here = Path(__file__).resolve().parent
    source = (here / (name + ".blink")).read_text(encoding="utf-8")
    kernel = nuke.nodes.BlinkScript()
    try:
        kernel["kernelSource"].fromScript(source)
        kernel["recompile"].execute()
        description = kernel["KernelDescription"].toScript()
        if not description or name + "_" + required not in kernel.knobs():
            raise RuntimeError(f"{name} failed to compile")
        (here / output).write_text(
            json.dumps(
                {
                    "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
                    "description": description,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    finally:
        nuke.delete(kernel)


describe("VoroNoise", "kernel.json", "Fast")
describe("PatchScatter", "patch.json", "patternSeed")
