"""Run in fresh Nuke processes to compare engines and prove farm portability."""

import os
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch

import nuke

HERE = Path(__file__).resolve().parent
v = runpy.run_path(str(HERE.parent / "verify.py"))
CLASS = "BDEGrainAnalyze3_" + nuke.NUKE_VERSION_STRING.replace(".", "_")


def children(group):
    return sorted((n.name(), n.Class(), n.isSelected()) for n in group.nodes())


def native_test(folder):
    root = nuke.root()
    root["format"].setValue(nuke.addFormat("384 216 1.5 NativeGrain"))
    root["first_frame"].setValue(-3)
    root["last_frame"].setValue(8)
    nuke.frame(2)
    base = nuke.nodes.Constant(first=-3, last=8)
    clean = nuke.nodes.Expression(
        inputs=[base],
        expr0="x/width-.03",
        expr1="3*y/height",
        expr2=".5+frame/100",
        expr3="1",
    )
    noisy = nuke.nodes.Expression(inputs=[clean])
    for i, c in enumerate("rgb"):
        noisy["expr" + str(i)].setValue(
            f"{c}+.01*(12+frame)*(random(x+{i},y+frame)-.5)"
        )
    mask = nuke.nodes.Expression(inputs=[base], expr0="(x+.5)/width", expr3="x<width/2")
    group = v["setup"](v["NEW"], [clean, noisy, clean, mask])
    group["number_of_frames"].setValue(0)
    group["sample_count"].setValue(20)
    group["additional_frames"].setValue("-3,0,1,4,7")
    group.node("CleanProbe").setSelected(True)
    original = children(group)
    undo_before = nuke.Undo.disabled()
    calls = []
    execute = nuke.execute

    def track(reader, *args, **kwargs):
        if reader.Class() == CLASS:
            calls.append(reader.name())
        return execute(reader, *args, **kwargs)

    def clean_up_check():
        assert nuke.Undo.disabled() == undo_before and group["analyze"].enabled()
        assert children(group) == original
        assert nuke.frame() == 2

    with tempfile.TemporaryDirectory() as missing, patch.object(nuke, "execute", track):
        for method, shape, channel, invert in [
            ("Quick", "Rising", "none", False),
            ("Balanced", "Measured", "rgba.red", False),
            ("Balanced", "Rising", "rgba.alpha", True),
            ("Detailed", "Measured", "rgba.red", True),
        ]:
            group["analysis_method"].setValue(method)
            group["curve_shape"].setValue(shape)
            group["analysis_mask"].setValue(channel)
            group["invert_1"].setValue(invert)
            calls.clear()
            with patch.dict(os.environ, BDE_DASGRAIN_NATIVE_DIR=missing):
                v["invoke"](group)
                assert not calls
                expected = v["luts"](group)
            group.node("Sampler1")["lut"].fromScript(
                "\n".join(f"{c} {{curve x0 0.125}}" for c in ("red", "green", "blue"))
            )
            assert expected != v["luts"](group)
            group["analyze"].execute()
            assert len(calls) == 1, calls
            actual = v["luts"](group)
            assert actual == expected, (
                method,
                shape,
                channel,
                actual[0][:130],
                expected[0][:130],
            )
            clean_up_check()
            print("MATCH", method, shape, channel, invert, flush=True)
        group["analysis_method"].setValue("Quick")
        group["analysis_mask"].setValue("none")
        group["additional_frames"].setValue("1-4")
        calls.clear()
        v["invoke"](group)
        saved = v["luts"](group)
        for _ in range(24):
            v["invoke"](group)
            assert v["luts"](group) == saved
            clean_up_check()
        assert len(calls) == 25

    def interrupted(reader, *args, **kwargs):
        assert reader.Class() == CLASS
        raise RuntimeError("Simulated interruption")

    with patch.object(nuke, "execute", interrupted):
        v["expect_failure"](group, RuntimeError)
    clean_up_check()

    def partial(reader, *args, **kwargs):
        assert reader.Class() == CLASS
        return execute(reader, 1, 1)

    with patch.object(nuke, "execute", partial):
        v["expect_failure"](group, RuntimeError)
    clean_up_check()
    with patch.object(nuke, "ProgressTask") as progress:
        progress.return_value.isCancelled.side_effect = [False, False, True]
        group["sample_count"].setValue(1)
        v["invoke"](group)
        assert v["luts"](group) == saved
    clean_up_check()
    group.setInput(1, clean)
    v["expect_failure"](group)
    group.setInput(1, noisy)
    clean_up_check()
    if not nuke.GUI:
        # A real Read error after two good frames must discard partial data.
        for frame in (1, 2, 4):
            v["pixels"](folder, noisy, f"hole.{frame:04d}", frame)
        read = nuke.nodes.Read(
            file=str(folder / "hole.%04d.exr"),
            first=1,
            last=4,
            origfirst=1,
            origlast=4,
            raw=True,
        )
        group.setInput(1, read)
        v["expect_failure"](group, RuntimeError)
        clean_up_check()
        group.setInput(1, noisy)
        nuke.delete(read)
        v["invoke"](group)
        assert v["luts"](group) != saved
        clean_up_check()
        print("PASS missing frame rejection and retry", flush=True)
    group["sample_count"].setValue(20)
    group["scatter"].setValue(True)
    group["sample_frame"].setValue(3)
    group["analysis_method"].setValue("Balanced")
    calls.clear()
    with patch.object(nuke, "execute", track):
        v["invoke"](group)
    assert len(calls) == 1
    clean_up_check()
    v["pixels"](folder, group, "with_reader", 4)
    (folder / "name").write_text(group.name())
    nuke.scriptSaveAs(str(folder / "saved.nk"))
    print(
        "PASS native dispatch, 25 repeats, cancellation, partial run and cleanup",
        flush=True,
    )


def reopen(folder):
    # A fresh process with no reader must open and render the tested Group.
    native_load = nuke.load

    def monitor(path, *args, **kwargs):
        if "BDEGrainAnalyze" in str(path):
            raise AssertionError("Unexpected native dependency")
        return native_load(path, *args, **kwargs)

    with patch.object(nuke, "load", monitor):
        nuke.scriptOpen(str(folder / "saved.nk"))
        group = nuke.toNode((folder / "name").read_text())
        assert not any(n.Class() == CLASS for n in group.nodes())
        v["same"](
            folder / "with_reader.exr", v["pixels"](folder, group, "no_reader", 4)
        )
        saved = v["luts"](group)
        group.node("Sampler1")["lut"].fromScript(
            "\n".join(f"{c} {{curve x0 0.125}}" for c in ("red", "green", "blue"))
        )
        v["invoke"](group)
        assert v["luts"](group) == saved
    print(
        "PASS fresh process, exact RGBA render and Python analysis without the binary",
        flush=True,
    )


if __name__ == "__main__":
    root = nuke.root()
    if (
        root.name() != "Root"
        or root.modified()
        or any(n.Class() != "Viewer" for n in nuke.allNodes())
    ):
        raise RuntimeError("Use a new empty Nuke process.")
    path = Path(os.environ["DASGRAIN_TEST_DIR"])
    if (path / "saved.nk").exists():
        reopen(path)
    else:
        path.mkdir(parents=True, exist_ok=False)
        native_test(path)
