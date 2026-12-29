"""Full regrain benchmark in a fresh Nuke session, with no disk renders."""

import os
import statistics
import time
from pathlib import Path

import nuke


def benchmark(folder, log):
    def record(*args):
        print(*args, file=log, flush=True)

    root = nuke.root()
    if (
        root.name() != "Root"
        or root.modified()
        or nuke.thisGroup() != root
        or any(n.Class() != "Viewer" for n in nuke.allNodes(group=root))
    ):
        raise RuntimeError(
            "Use a fresh Nuke instance with an empty, unmodified script."
        )
    width = int(os.environ.get("DASGRAIN_WIDTH", "1920"))
    height = width * 9 // 16
    root["format"].setValue(nuke.addFormat(f"{width} {height} 1 GrainBench{width}"))
    nuke.frame(1)
    original = folder / "NukeSurvivalToolkit/gizmos/NST_DasGrain.gizmo"
    modified = folder / "BDE_DasGrain.nk"
    clean = nuke.nodes.Constant()
    clean["color"].setValue([0.3, 0.18, 0.08, 1.0])
    plate = nuke.nodes.Expression(inputs=[clean])
    for i, c in enumerate("rgb"):
        plate["expr" + str(i)].setValue(f"{c} + 0.03 * (random(x+{i},y) - 0.5)")
    curves = "\n".join(
        f"{c} {{curve x0 0.004 x1 0.019}}" for c in ("red", "green", "blue")
    )
    cases = {}
    for gpu in [True, False] if nuke.GUI else [False]:
        for key, path, mode, blend in (
            ("original-0", original, None, 0),
            ("fast-0", modified, 1, 0),
            ("patch-0", modified, 0, 0),
            ("original-2", original, None, 2),
            ("patch-2", modified, 0, 2),
        ):
            for n in nuke.selectedNodes():
                n.setSelected(False)
            group = nuke.nodePaste(str(path))
            for i, image in enumerate((clean, plate, clean)):
                group.setInput(i, image)
            group.node("Sampler1")["lut"].fromScript(curves)
            group["sample_frame"].setValue(1)
            group["scatter"].setValue(True)
            group["useGPUIfAvailable"].setValue(gpu)
            group["edge_blend_size"].setValue(blend)
            if mode is not None:
                group["scatter_mode"].setValue(mode)
            kernel = group.node("VoronoiScatter").node(
                "PatchScatter" if mode == 0 else "VoroNoise"
            )
            if gpu and kernel["gpuName"].value() == "Not available":
                raise RuntimeError("GPU unavailable")
            sink = nuke.nodes.CurveTool(inputs=[group], avgframes=0, channels="rgba")
            sink["ROI"].setValue([0, 0, width, height])
            cases[(key, gpu)] = (sink, kernel, [])
    record(
        nuke.NUKE_VERSION_STRING,
        f"{width}x{height}, 40px cells, blend 0 or 2, distortion off",
    )
    for run in range(4):
        order = list(cases.items())
        if run % 2:
            order.reverse()
        for (key, gpu), (sink, kernel, timings) in order:
            # Warm JIT once. Clear Nuke's image cache to prevent sharing
            # identical branches across cases. Use new seeds on every run.
            nuke.clearRAMCache()
            start = time.perf_counter()
            nuke.execute(sink, 1 + run, 1 + run)
            elapsed = (time.perf_counter() - start) * 1000
            if run:
                timings.append(elapsed)
            rgba = [sink["intensitydata"].valueAt(1 + run, i) for i in range(4)]
            if sink.treeHasError() or abs(rgba[0] - 0.3) > 0.02 or rgba[3] < 0.99:
                raise RuntimeError(f"Invalid render in {key}, {gpu}, {rgba}")
            record(
                run,
                key,
                kernel["gpuName"].value() if gpu else "CPU",
                round(elapsed, 2),
                rgba,
            )
    for (key, gpu), (_, _, timings) in cases.items():
        record(
            "median ms/frame",
            key,
            "GPU" if gpu else "CPU",
            round(statistics.median(timings), 2),
        )


if __name__ == "__main__":
    with open(os.environ["DASGRAIN_BENCH_LOG"], "x") as output:
        benchmark(Path(__file__).resolve().parents[1], output)
