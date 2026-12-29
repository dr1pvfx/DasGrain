"""Run three fresh processes with the same test directory, no installed plugin."""

import os
import runpy
from pathlib import Path
from unittest.mock import patch

import nuke

HERE = Path(__file__).resolve().parent
v = runpy.run_path(str(HERE.parent / "verify.py"))
GROUP = HERE.parent.parent / "BDE_DasGrain_portable.nk"
CLASS = "BDEGrainAnalyze3_" + nuke.NUKE_VERSION_STRING.replace(".", "_")


def setup():
    nuke.root()["format"].setValue(nuke.addFormat("256 160 1 Portable"))
    nuke.root()["last_frame"].setValue(3)
    nuke.frame(2)
    clean = v["image"]("clean", ["x/width", "y/height", ".7", "1"])
    plate = nuke.nodes.Expression(inputs=[clean])
    for i, c in enumerate("rgb"):
        plate["expr" + str(i)].setValue(f"{c}+.01*(random(x+{i},y+frame)-.5)")
    return v["setup"](GROUP, [clean, plate, clean])


def reset(group):
    group.node("Sampler1")["lut"].fromScript(
        "\n".join(f"{c} {{curve x0 0.125}}" for c in ("red", "green", "blue"))
    )


def main(folder):
    if nuke.root().modified() or nuke.root().name() != "Root" or nuke.allNodes():
        raise RuntimeError("Run only in a fresh terminal session.")
    if (
        "BDE_DASGRAIN_NATIVE_DIR" in os.environ
        or (
            Path.home()
            / "Library/Application Support/BDE/DasGrain/3"
            / (CLASS + ".dylib")
        ).exists()
    ):
        raise RuntimeError("Use an isolated HOME with no installed library.")
    assert CLASS not in nuke.plugins(nuke.REGISTERED)
    stage = len(list(folder.glob("*.nk")))
    assert stage in (0, 1, 2)
    folder.mkdir(exist_ok=True)
    loaded, executed = [], []
    load, execute = nuke.load, nuke.execute

    def track_load(path, *args, **kwargs):
        if CLASS in str(path):
            path = Path(path)
            assert path.is_file() and path.parent.stat().st_mode & 0o077 == 0
            assert path.read_bytes() == (HERE / "bin" / path.name).read_bytes()
            loaded.append(path)
            if stage == 2:
                raise RuntimeError("Simulated unavailable library")
            path = str(path)
        return load(path, *args, **kwargs)

    def track_execute(node, *args, **kwargs):
        if node.Class() == CLASS:
            executed.append(node.name())
        return execute(node, *args, **kwargs)

    with (
        patch.object(nuke, "ask", return_value=stage != 0) as ask,
        patch.object(nuke, "load", track_load),
        patch.object(nuke, "execute", track_execute),
    ):
        if stage == 0:
            group = setup()
            (folder / "name").write_text(group.name())
            # Unattended Analyze should stay on Python without consent.
            v["invoke"](group)
            v["pixels"](folder, group, "baseline", 2)
        else:
            nuke.scriptOpen(str(folder / f"{stage}.nk"))
            group = nuke.toNode((folder / "name").read_text())
            v["same"](
                folder / "baseline.exr", v["pixels"](folder, group, f"render{stage}", 2)
            )
        assert not loaded and not executed and not ask.called
        expected = v["luts"](group)
        with patch.object(nuke, "GUI", True):
            for _ in range(3):
                reset(group)
                assert v["luts"](group) != expected
                group["analyze"].execute()
                assert v["luts"](group) == expected
                assert not any(n.Class() == CLASS for n in group.nodes())
            if stage == 1:
                # A session override can opt back out even after registration.
                with patch.dict(
                    os.environ, BDE_DASGRAIN_NATIVE_DIR=str(folder / "empty")
                ):
                    reset(group)
                    v["invoke"](group)
                    assert v["luts"](group) == expected
        assert ask.call_count == 1
        assert len(loaded) == int(stage > 0) and len(executed) == (
            3 if stage == 1 else 0
        )
        assert all(not path.parent.exists() for path in loaded)
        if stage < 2:
            nuke.scriptSaveAs(str(folder / f"{stage + 1}.nk"))
        print("PASS", ("decline", "native reuse", "load failure")[stage], flush=True)


if __name__ == "__main__":
    main(Path(os.environ["DASGRAIN_TEST_DIR"]))
