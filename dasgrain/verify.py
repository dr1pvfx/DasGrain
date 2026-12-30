"""Integration checks. Run only in a new, empty licensed Nuke session."""

import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import nuke

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "NukeSurvivalToolkit/gizmos/NST_DasGrain.gizmo"
NEW = HERE.parent / "BDE_DasGrain.nk"


def image(name, expressions):
    base = nuke.nodes.Constant(first=1, last=3)
    result = nuke.nodes.Expression(name=name, inputs=[base])
    for i, expr in enumerate(expressions):
        result["expr" + str(i)].setValue(expr)
    return result


def setup(path, inputs):
    for selected in nuke.selectedNodes():
        selected.setSelected(False)
    group = nuke.nodePaste(str(path))
    for i, source in enumerate(inputs):
        group.setInput(i, source)
    group["box"].setValue([12, 10, 224, 142])
    group["sample_frame"].setValue(2)
    group["sample_count"].setValue(6)
    group["number_of_frames"].setValue(3)
    group["useGPUIfAvailable"].setValue(False)
    return group


def luts(group):
    return [
        group.node(name)["lut"].toScript()
        for name in ("Sampler1", "ColorLookup1", "ColorLookup2")
    ]


def clean_state(group):
    for name in ("TimeWarp1", "FrameBlend1"):
        assert group.node(name)["disable"].value()
    assert not group.node("TimeWarp1")["lookup"].isAnimated()
    assert group["analyze"].enabled()
    for name in ("CurveTool_Range", "CurveTool"):
        for key in (
            "minlumapixvalue",
            "maxlumapixvalue",
            "minlumapixdata",
            "maxlumapixdata",
            "intensitydata",
        ):
            assert not group.node(name)[key].isAnimated(), (name, key)


def invoke(group):
    # PyScript_Knob.execute catches callback exceptions in some builds. Use
    # the actual embedded script with its node bound so tests see exceptions.
    with patch.object(nuke, "thisNode", return_value=group):
        exec(group["analyze"].value(), {"nuke": nuke})  # noqa: S102 - local test artifact


def expect_failure(group, expected=ValueError):
    old = luts(group)
    try:
        invoke(group)
    except expected:
        pass
    else:
        raise AssertionError("Invalid analysis unexpectedly succeeded")
    assert old == luts(group)
    clean_state(group)


def analysis_tests(ref, fork):
    fork["analysis_method"].setValue("Classic")
    fork["mask_mix"].setValue("Classic")
    for count, extra in [(0, "2"), (0, "1-3x2, 1,3"), (3, "")]:
        for g in (ref, fork):
            g["number_of_frames"].setValue(count)
            g["additional_frames"].setValue(extra.replace(" ", ""))
            g["analyze"].execute()
        assert luts(ref) == luts(fork), (count, extra, luts(ref), luts(fork))
        assert all(" x" in v for v in luts(fork))
        clean_state(fork)

    saved = luts(fork)
    fork["sample_count"].setValue(5)
    native = nuke.execute
    calls = []

    def interrupted(*args, **kwargs):
        calls.append(args[0].name())
        if len(calls) == 9:
            raise RuntimeError("Simulated upstream read failure")
        return native(*args, **kwargs)

    with patch.object(nuke, "execute", interrupted):
        expect_failure(fork, RuntimeError)
    assert len(calls) == 9
    with patch.object(nuke, "ProgressTask") as progress:
        progress.return_value.isCancelled.side_effect = [False] * 8 + [True]
        fork["analyze"].execute()
        assert progress.return_value.isCancelled.call_count == 9
    assert saved == luts(fork)
    clean_state(fork)
    fork["sample_count"].setValue(0)
    expect_failure(fork)
    fork["sample_count"].setValue(6)
    fork["number_of_frames"].setValue(0)
    for extra in ("", "99-200000000", "invalid"):
        fork["additional_frames"].setValue(extra)
        expect_failure(fork)
    fork["additional_frames"].setValue("")
    fork["number_of_frames"].setValue(3)
    plate = fork.input(1)
    fork.setInput(1, None)
    expect_failure(fork)
    fork.setInput(1, nuke.nodes.Constant(first=100, last=102))
    expect_failure(fork)
    fork.setInput(1, fork.input(2))
    expect_failure(fork)
    fork.setInput(1, plate)
    with patch.object(nuke, "message") as report:
        fork["troubleshoot"].execute()
        report.assert_called_once()
    fork.node("Sampler1")["lut"].fromScript(
        "\n".join(f"{c} {{curve x0 0.125}}" for c in ("red", "green", "blue"))
    )
    assert all(current != old for current, old in zip(luts(fork), saved))
    fork["analyze"].execute()
    assert luts(fork) == saved
    clean_state(fork)
    print(
        "PASS analysis, retry, failure, cancellation, invalid inputs, Troubleshoot",
        flush=True,
    )


def pixels(folder, group, label, frame):
    filename = folder / (label + ".exr")
    write = nuke.nodes.Write(
        inputs=[group],
        file=str(filename),
        file_type="exr",
        channels="rgba",
        datatype="32 bit float",
        raw=True,
    )
    try:
        nuke.execute(write, frame, frame)
        assert not write.treeHasError(), (label, frame)
    finally:
        nuke.delete(write)
    stats = oiio("--stats", filename)
    for name in ("NanCount", "InfCount"):
        values = re.search(name + r": ([0-9 ]+)", stats)
        assert values and not any(map(int, values[1].split())), (label, stats)
    return filename


def oiio(*args):
    tool = os.environ.get("OIIOTOOL") or shutil.which("oiiotool")
    if not tool:
        raise RuntimeError("Install OpenImageIO or set OIIOTOOL before running.")
    run = subprocess.run(
        [tool, "--threads", "2", *map(str, args)],
        text=True,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if run.returncode:
        raise AssertionError(run.stdout)
    return run.stdout


def same(a, b):
    oiio("--fail", "0", "--warn", "0", a, b, "--diff")


def sampled_analysis():
    base = nuke.nodes.Constant(first=0, last=9)
    clean = nuke.nodes.Expression(
        inputs=[base],
        expr0="(x+.5)/width",
        expr1="(y+.5)/height",
        expr2=".5+frame/100",
        expr3="x>=width/2",
    )
    plate = nuke.nodes.Expression(inputs=[clean])
    for i, c in enumerate("rgb"):
        plate["expr" + str(i)].setValue(
            f"{c}+(frame==7?.04:.01)*(random(x+{i},y+frame)-.5)"
        )
    separate_mask = nuke.nodes.Expression(inputs=[base], expr3="x<width/2")
    g = setup(NEW, [clean, plate, clean, separate_mask])
    g["number_of_frames"].setValue(10)
    g["sample_count"].setValue(20)
    assert g["analysis_method"].value() == "Balanced"
    assert g["scatter_mode"].value() == "Patch blend"

    def keys(index):
        text = luts(g)[0].splitlines()[index]
        return [float(v) for v in re.findall(r"x([-+.0-9eE]+)", text)]

    first = None
    for mode in ("Quick", "Balanced", "Quick"):
        g["analysis_method"].setValue(mode)
        invoke(g)
        blue = keys(2)
        assert abs(blue[0] - 0.5) < 1e-5 and abs(blue[-1] - 0.59) < 1e-5, blue
        if mode == "Quick":
            if first is not None:
                assert first == luts(g)
            first = luts(g)
        assert g.node("CleanProbe")["temp_expr0"].value() == "-99999"
        assert nuke.frame() == 2
    g["analysis_mask"].setValue("rgba.alpha")
    for inverted in (False, True):
        g["invert_1"].setValue(inverted)
        invoke(g)
        red = keys(0)
        assert min(red) > 0.5 if inverted else max(red) < 0.5, red
    saved = luts(g)
    with patch.object(nuke, "ProgressTask") as progress:
        progress.return_value.isCancelled.side_effect = [False, False, True]
        invoke(g)
        assert progress.return_value.isCancelled.call_count == 3
    assert luts(g) == saved and g.node("CleanProbe")["temp_expr0"].value() == "-99999"
    if nuke.NUKE_VERSION_MAJOR == 15:
        scratch = g.node("ProbeRequest")["intensitydata"]
        initial = scratch.toScript()
        with patch.object(nuke, "execute", side_effect=RuntimeError("Read failure")):
            expect_failure(g, RuntimeError)
        assert scratch.toScript() == initial and not scratch.isAnimated()
    # Exercise the embedded Python path even with an installed reader.
    if not nuke.GUI:
        with (
            tempfile.TemporaryDirectory() as missing,
            patch.dict(os.environ, BDE_DASGRAIN_NATIVE_DIR=missing),
        ):
            # A missing source frame must not be mistaken for an empty mask.
            with tempfile.TemporaryDirectory() as work:
                path = str(Path(work) / "plate.%04d.exr")
                writer = nuke.nodes.Write(
                    inputs=[plate],
                    file=path,
                    file_type="exr",
                    raw=True,
                    datatype="32 bit float",
                )
                nuke.execute(writer, 1, 2)
                nuke.execute(writer, 4, 4)
                nuke.delete(writer)
                read = nuke.nodes.Read(
                    file=path, first=1, last=4, origfirst=1, origlast=4, raw=True
                )
                g.setInput(1, read)
                g["number_of_frames"].setValue(0)
                g["additional_frames"].setValue("1-4")
                expect_failure(g, RuntimeError)
                assert nuke.frame() == 2
                g["additional_frames"].setValue("1,2,4")
                invoke(g)
                assert luts(g) != saved
                g.setInput(1, plate)
                nuke.delete(read)
            print("PASS missing masked frame rejected and retry")
    g.setInput(3, None)
    expect_failure(g)
    g["analysis_mask"].setValue("none")
    g["number_of_frames"].setValue(0)
    for frame in (0, 7, 0):
        g["additional_frames"].setValue(str(frame))
        invoke(g)
        assert abs(keys(2)[0] - (0.5 + frame / 100)) < 1e-5, keys(2)
        level = float(luts(g)[0].splitlines()[2].rstrip("}").split()[-1])
        assert abs(level - (0.01 if frame == 7 else 0.0025)) < 0.00025, (frame, level)
    g.setInput(1, clean)
    expect_failure(g)
    nuke.delete(g)
    print(
        "PASS stratified analysis, first frame 0, held values, repeated fits, masks, cancel, empty residual",
        flush=True,
    )


def read_pixels(path):
    return [
        tuple(map(float, line.split(": ", 1)[1].split()))
        for line in oiio("--dumpdata", path).splitlines()
        if "Pixel (" in line
    ]


def mask_test(folder):
    clean = image("CleanMaskTest", [".1", ".1", ".1", "1"])
    plate = image("PlateMaskTest", [".11", ".1", ".1", "1"])
    external = image("SourceMaskTest", ["0", ".01", "0", "1"])
    mask = image("SoftMask", ["(x+.5)/width", "0", "0", ".3"])
    g = setup(NEW, [clean, plate, clean, mask, external])
    g.node("Sampler1")["lut"].fromScript(
        "\n".join(f"{c} {{curve x0 0.01 x1 0.01}}" for c in ("red", "green", "blue"))
    )
    g["external_grain"].setValue(True)
    g["output"].setValue(3)
    g["replace_mask"].setValue("rgba.red")
    for inverted in (False, True):
        g["invert_mask_1"].setValue(inverted)
        values = read_pixels(pixels(folder, g, "mix", 1))
        assert len(values) == 256 * 160
        for index, (r, green, b, a) in enumerate(values):
            t = (index % 256 + 0.5) / 256
            if inverted:
                t = 1 - t
            # Orthogonal unit signals isolate the actual two mask coefficients.
            assert (
                abs(math.hypot(r, green) - 0.01) < 1e-6
                and abs(green / (r + green) - t) < 1e-5
            ), (t, values[0], values[127], values[255])
    # Correlated inputs must preserve a constant shared offset in Linear.
    g["mask_mix"].setValue("Linear")
    external["expr0"].setValue(".01")
    external["expr1"].setValue("0")
    same_offset = read_pixels(pixels(folder, g, "linear", 1))
    assert len(same_offset) == 256 * 160
    assert all(
        abs(r - 0.01) < 1e-6 and abs(green) < 1e-6 for r, green, b, a in same_offset
    )
    nuke.delete(g)
    print(
        "PASS linear offset and variance through a 256-step red-channel replacement mask and inverse",
        flush=True,
    )


def patch_tests(folder, fork):
    import statistics

    fork["scatter_mode"].setValue("Patch blend")
    scatter = fork.node("VoronoiScatter")
    kernel = scatter.node("PatchScatter")
    # Use a smaller box than Classic permits and a non-square source region.
    fork["box"].setValue([90, 50, 146, 101])
    fork["sample_frame"].setValue(2)
    fork["cell_size"].setValue(128)
    for blend, amp in ((0, 0), (2, 0), (5, 9)):
        fork["edge_blend_size"].setValue(blend)
        fork["amplitude"].setValue(amp)
        probe = read_pixels(pixels(folder, fork, "patch_probe", 3))
        assert len(probe) == 256 * 160
        assert all(abs(r) < 1e-6 and abs(g - 1) < 1e-5 for r, g, b, a in probe), (
            blend,
            min(probe),
            max(probe),
        )
    source = fork.input(4)
    cropped = nuke.nodes.Crop(inputs=[source], reformat=False)
    cropped["box"].setValue([1, 1, 50, 45])
    fork.setInput(4, cropped)
    assert not scatter.node("error")["expression"].value(), scatter.node("SourceArea")[
        "box"
    ].value()
    fork.setInput(4, source)
    nuke.delete(cropped)
    fork["box"].setValue([0, 0, 6, 6])
    assert not scatter.node("error")["expression"].value()
    fork["box"].setValue([12, 10, 224, 142])
    fork["sample_frame"].setValue(2)
    fork["cell_size"].setValue(40)
    fork["amplitude"].setValue(0)
    fork["edge_blend_size"].setValue(2)
    external = image(
        "Correlated",
        [".003+0.01*(random(x,y+frame)-.5)"] * 2
        + ["0.01*(random(x,y+frame+1000)-.5)", "1"],
    )
    fork.setInput(4, external)
    cpu = pixels(folder, fork, "patch", 1)
    values = read_pixels(cpu)
    nuke.clearRAMCache()
    same(cpu, pixels(folder, fork, "patch_again", 1))
    fork["overlay"].setValue(True)
    marked = read_pixels(pixels(folder, fork, "seam", 1))
    fork["overlay"].setValue(False)
    assert len(values) == len(marked) == 256 * 160
    assert all(abs(r - g) < 1e-6 for r, g, b, a in values)
    seam, interior = [], []
    for pix, mark in zip(values, marked):
        (seam if mark[0] - pix[0] > 0.04 else interior).append(pix[0])
    assert 0.1 < len(seam) / len(values) < 0.3
    assert abs(statistics.mean(seam) - statistics.mean(interior)) < 0.00012
    ratio = statistics.pstdev(seam) / statistics.pstdev(interior)
    assert 0.95 < ratio < 1.05, ratio
    assert 0.0028 < statistics.pstdev(interior) < 0.003
    other = read_pixels(pixels(folder, fork, "patch_other", 2))
    corr = statistics.correlation([p[0] for p in values], [p[0] for p in other])
    assert abs(corr) < 0.08, corr
    print(
        "PASS Patch blend, box, hold, RGB, seam/interior std ratio",
        round(ratio, 5),
        "frame correlation",
        round(corr, 5),
        flush=True,
    )
    if nuke.GUI:
        for amp in (0, 5):
            fork["amplitude"].setValue(amp)
            fork["useGPUIfAvailable"].setValue(False)
            cpu = pixels(folder, fork, "cpu_patch", 2)
            fork["useGPUIfAvailable"].setValue(True)
            assert (
                kernel["useGPUIfAvailable"].value()
                and kernel["gpuName"].value() != "Not available"
            )
            nuke.clearRAMCache()
            gpu = pixels(folder, fork, "gpu_patch", 2)
            diff = oiio(cpu, gpu, "--sub", "--abs", "--printstats")
            print("PATCH GPU", kernel["gpuName"].value(), amp, diff[:285], flush=True)
            oiio("--fail", "0.00001", "--warn", "0.00001", cpu, gpu, "--diff")
    fork["useGPUIfAvailable"].setValue(False)


def render_tests(folder, ref, fork):
    # Preserve the comp, plate, denoise, mask and external grain input order.
    expected = [fork.input(i).name() for i in range(5)]
    path = folder / "roundtrip.nk"
    names = ref.name(), fork.name()
    saved = luts(fork)
    fork["scatter_mode"].setValue(1)
    nuke.scriptSaveAs(str(path))
    nuke.scriptClear()
    nuke.scriptOpen(str(path))
    ref, fork = map(nuke.toNode, names)
    assert luts(fork) == saved
    assert [fork.input(i).name() for i in range(5)] == expected
    assert fork["scatter_mode"].value() == "Fast Voronoi"
    fork["scatter_mode"].setValue(2)
    clean_state(fork)
    with patch.object(nuke, "message") as report:
        fork["troubleshoot"].execute()
        report.assert_called_once()
    fork.node("Sampler1")["lut"].fromScript(
        "\n".join(f"{c} {{curve x0 0.125}}" for c in ("red", "green", "blue"))
    )
    assert all(current != old for current, old in zip(luts(fork), saved))
    fork["analyze"].execute()
    assert luts(fork) == saved
    for g in (ref, fork):
        for name in ("OCIOColorSpace1", "OCIOColorSpace2", "OCIOColorSpace3"):
            linked = g.node(name)
            assert linked["in_colorspace"].value() == g["project_colorspace"].value()
            assert linked["out_colorspace"].value() == g["camera_colorspace"].value()
        assert g["sample_frame"].value() == 2
        assert g.format().width() == 256 and g.format().height() == 160
        assert g.channels() == ref.channels()
    print("PASS saved Group, five ports, LUT, frame hold and callbacks", flush=True)
    cases = [
        # output, scatter, edge, distortion, external, replacement mask
        (0, False, 0, 0, False, False),
        (1, False, 0, 0, False, False),
        (2, False, 0, 0, False, False),
        (3, False, 0, 0, False, False),
        (0, True, 0, 0, False, False),
        (0, True, 1, 2, False, True),
        (4, True, 1, 0, False, False),
        (0, False, 0, 0, True, True),
    ]
    for index, (mode, scatter, blend, amp, ext, mask) in enumerate(cases):
        for g in (ref, fork):
            g["output"].setValue(mode)
            g["scatter"].setValue(scatter)
            g["edge_blend_size"].setValue(blend)
            g["amplitude"].setValue(amp)
            g["external_grain"].setValue(ext)
            g["replace_mask"].setValue("rgba.alpha" if mask else "none")
        for gpu in [False, True] if nuke.GUI and scatter else [False]:
            for g in (ref, fork):
                g["useGPUIfAvailable"].setValue(gpu)
                if gpu:
                    assert (
                        g.node("VoronoiScatter").node("VoroNoise")["gpuName"].value()
                        != "Not available"
                    )
            for frame in (1, 2, 3):
                nuke.clearRAMCache()
                a = pixels(folder, ref, f"old{index}_{frame}_{gpu}", frame)
                nuke.clearRAMCache()
                b = pixels(folder, fork, f"new{index}_{frame}_{gpu}", frame)
                same(a, b)
    print(
        "PASS 24 CPU comparisons to upstream",
        "and 9 with GPU enabled" if nuke.GUI else "",
        flush=True,
    )
    fork["scatter"].setValue(True)
    fork["external_grain"].setValue(False)
    fork["replace_mask"].setValue("none")
    fork["scatter_mode"].setValue(1)
    for amp, blend in [(0, 0), (3, 1)]:
        fork["amplitude"].setValue(amp)
        fork["edge_blend_size"].setValue(blend)
        for frame in (1, 2, 3):
            fork["useGPUIfAvailable"].setValue(False)
            cpu = pixels(folder, fork, f"fast{amp}_{frame}", frame)
            if amp == 0:
                reference = folder / f"new4_{frame}_False.exr"
                diff = oiio(reference, cpu, "--sub", "--abs", "--printstats")
                maxima = re.search(r"Stats Max: ([0-9. ]+)", diff)
                assert maxima and all(
                    float(v) > 0.001 for v in maxima[1].split()[:3]
                ), diff
            stats = oiio("--stats", cpu)
            sigma = re.search(r"StdDev: ([0-9. ]+)", stats)
            assert sigma and all(0 < float(v) < 0.1 for v in sigma[1].split()[:3]), (
                stats
            )
            nuke.clearRAMCache()
            same(cpu, pixels(folder, fork, "repeat", frame))
            if nuke.GUI:
                fork["useGPUIfAvailable"].setValue(True)
                device = (
                    fork.node("VoronoiScatter").node("VoroNoise")["gpuName"].value()
                )
                assert device != "Not available"
                nuke.clearRAMCache()
                same(cpu, pixels(folder, fork, "gpu", frame))
    print(
        "PASS fast repeatability", "and GPU match" if nuke.GUI else "on CPU", flush=True
    )
    # Red is a sentinel outside a small box. Green verifies the correct
    # input and hold frame actually made it through the replacement path.
    fork["useGPUIfAvailable"].setValue(False)
    fork["amplitude"].setValue(0)
    fork["box"].setValue([90, 50, 146, 101])
    fork["sample_frame"].setValue(2)
    fork["external_grain"].setValue(True)
    fork.setInput(
        4, image("Probe", ["x<90 || y<50 || x>=146 || y>=101", "frame==2", "0", "1"])
    )
    fork.node("Sampler1")["lut"].fromScript(
        "\n".join(f"{c} {{curve x0 0.01 x1 0.01}}" for c in ("red", "green", "blue"))
    )
    fork["output"].setValue(3)
    for blend in (0, 1, 3):
        fork["edge_blend_size"].setValue(blend)
        stats = oiio("--stats", pixels(folder, fork, "probe", 3))
        maxima = re.search(r"Stats Max: ([0-9. ]+)", stats)
        assert maxima and list(map(float, maxima[1].split()))[:2] == [0, 1], stats
    fork["edge_blend_size"].setValue(100000)
    scatter = fork.node("VoronoiScatter")
    assert scatter.node("TimeBlur1")["divisions"].value() <= 256
    assert not scatter.node("error")["expression"].value()
    fork["edge_blend_size"].setValue(0)
    fork["cell_size"].setValue(0)
    assert not scatter.node("error")["expression"].value()
    assert scatter.node("VoroNoise")["VoroNoise_Frequency"].value() == 0
    fork["cell_size"].setValue(40)
    print("PASS sample box, held frame, invalid scatter guards", flush=True)
    patch_tests(folder, fork)
    fork["scatter"].setValue(False)
    fork["external_grain"].setValue(False)
    fork["luminance"].setValue(0)
    fork.node("Sampler1")["lut"].fromScript(
        "\n".join(f"{c} {{curve x0 0}}" for c in ("red", "green", "blue"))
    )
    fork["output"].setValue(2)
    pixels(folder, fork, "zero", 2)
    assert math.isfinite(fork.node("Multiply6")["value"].value()[0])
    print("PASS finite zero luminance and zero response", flush=True)


def dropin_test(folder):
    # Load through the same command that the toolkit menu runs. The saved
    # script must embed both the untouched original and the fork independently.
    nuke.pluginAddPath(str(HERE / "dropin"))
    old = setup(OLD, [])
    for selected in nuke.selectedNodes():
        selected.setSelected(False)
    new = nuke.createNode("NST_DasGrain", inpanel=False)
    assert old.Class() == new.Class() == "Group"
    assert "analysis_method" not in old.knobs()
    assert new["analysis_method"].value() == "Balanced"
    assert new["scatter_mode"].value() == "Patch blend"
    assert new["edge_blend_size"].value() == 2
    new["curve_shape"].setValue("Measured")
    clean = image(
        "CleanRoundTrip", ["(x+.5)/width", "(y+.5)/height", ".1+frame/100", "1"]
    )
    plate = nuke.nodes.Expression(inputs=[clean])
    for i, c in enumerate("rgb"):
        plate["expr" + str(i)].setValue(f"{c}+.01*(random(x+{i},y+frame)-.5)")
    for i, src in enumerate([clean, plate, clean]):
        new.setInput(i, src)
    new["scatter"].setValue(True)
    new["box"].setValue([12, 10, 224, 142])
    new["sample_frame"].setValue(2)
    new["useGPUIfAvailable"].setValue(False)
    invoke(new)
    saved = luts(new)
    before = pixels(folder, new, "dropin_before", 1)
    names = old.name(), new.name()
    path = folder / "dropin.nk"
    nuke.scriptSaveAs(str(path))
    nuke.scriptClear()
    nuke.scriptOpen(str(path))
    old, new = map(nuke.toNode, names)
    assert "analysis_method" not in old.knobs()
    assert new["curve_shape"].value() == "Measured"
    assert luts(new) == saved
    same(before, pixels(folder, new, "dropin_after", 1))
    invoke(new)
    assert luts(new) == saved
    print(
        "PASS toolkit command, saved original and fork, reanalysis and exact render after reopen",
        flush=True,
    )


def main():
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
    print("Testing", nuke.NUKE_VERSION_STRING, flush=True)
    nuke.root()["format"].setValue(nuke.addFormat("256 160 1 GrainTest"))
    nuke.root()["first_frame"].setValue(1)
    nuke.root()["last_frame"].setValue(3)
    nuke.frame(2)
    sampled_analysis()
    clean = image(
        "Clean",
        ["(x+0.5)/width", "(y+0.5)/height", "0.1+0.5*(x+y)/(width+height)", "1"],
    )
    plate = nuke.nodes.Expression(inputs=[clean], name="Plate")
    for i, c in enumerate("rgb"):
        plate["expr" + str(i)].setValue(
            f"{c}+({c}+0.1)*(random(x+frame*11,y+{i})-0.5)*0.1"
        )
    comp = image("Comp", ["0.4", "0.3", "0.15", "0.6"])
    mask = image("Mask", ["0", "0", "0", "x>120"])
    grain = image("External", ["0.001", "-0.012", "0.005", "1"])
    inputs = [comp, plate, clean, mask, grain]
    ref, fork = setup(OLD, inputs), setup(NEW, inputs)
    analysis_tests(ref, fork)
    with tempfile.TemporaryDirectory(prefix="dasgrain-test-") as tmp:
        render_tests(Path(tmp), ref, fork)
        mask_test(Path(tmp))
        nuke.root().setModified(False)
        nuke.scriptClear()
        nuke.root()["format"].setValue(nuke.addFormat("256 160 1 GrainTest"))
        nuke.frame(2)
        dropin_test(Path(tmp))
        nuke.root().setModified(False)
        nuke.scriptClear()


if __name__ == "__main__":
    main()
