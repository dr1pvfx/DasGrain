"""Benchmark Analyze and verify the backend and all three curves each time."""

import os
import runpy
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import nuke


def measure(cases, missing):
    execute = nuke.execute
    native = "BDEGrainAnalyze3_" + nuke.NUKE_VERSION_STRING.replace(".", "_")
    readers = []

    def track(reader, *args, **kwargs):
        if not isinstance(reader, str) and reader.Class() == native:
            readers.append(reader.name())
        return execute(reader, *args, **kwargs)

    expected = {}
    for trial in range(3):
        order = list(cases.items())
        if trial % 2:
            order.reverse()
        for (engine, mode), (group, initial, times) in order:
            readers.clear()
            env = {"BDE_DASGRAIN_NATIVE_DIR": missing} if engine == "Python" else {}
            with patch.dict(os.environ, env), patch.object(nuke, "execute", track):
                group.node("Sampler1")["lut"].fromScript(initial[0])
                nuke.clearRAMCache()
                start = time.perf_counter()
                group["analyze"].execute()
                elapsed = time.perf_counter() - start
            result = v["luts"](group)
            assert len(readers) == int(engine == "Native"), (engine, mode, readers)
            assert all(
                a != b and b.count(" x") >= 20 for a, b in zip(initial, result)
            ), result
            assert all(line.count(" x") >= 5 for line in result[0].splitlines()), result
            assert expected.setdefault(mode, result) == result, (mode, engine)
            times.append(elapsed)
            print("MEASURE", trial, engine, mode, round(elapsed, 4), flush=True)
    for (engine, mode), (_, _, times) in cases.items():
        print(
            "MEDIAN",
            nuke.NUKE_VERSION_STRING,
            engine,
            mode,
            round(statistics.median(times), 4),
            flush=True,
        )


def main():
    root = nuke.root()
    if root.name() != "Root" or root.modified() or nuke.allNodes(group=root):
        raise RuntimeError("Run in a fresh Nuke terminal session.")
    root["format"].setValue(nuke.addFormat("1920 1080 1 GrainBench"))
    root["last_frame"].setValue(10)
    nuke.frame(2)
    src = nuke.nodes.Expression(
        inputs=[nuke.nodes.Constant(first=1, last=10)],
        expr0="(x+0.5)/width",
        expr1="(y+0.25)/height",
        expr2="(x+y+.5)/(width+height)",
        expr3="1",
    )
    plate = nuke.nodes.Expression(inputs=[src])
    for i, c in enumerate("rgb"):
        plate["expr" + str(i)].setValue(f"{c}+0.01*(random(x+{i},y+frame)-.5)")
    cases = {}
    for mode in ("Original", "Quick", "Balanced", "Detailed"):
        for engine in ("v1.8",) if mode == "Original" else ("Python", "Native"):
            group = v["setup"](
                v["OLD" if mode == "Original" else "NEW"], [src, plate, src]
            )
            group["number_of_frames"].setValue(10)
            group["sample_count"].setValue(20)
            if mode != "Original":
                group["analysis_method"].setValue(mode)
            cases[engine, mode] = group, v["luts"](group), []
    with tempfile.TemporaryDirectory(prefix="no-native-") as missing:
        measure(cases, missing)


if __name__ == "__main__":
    v = runpy.run_path(str(Path(__file__).with_name("verify.py")))
    main()
