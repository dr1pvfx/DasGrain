"""Exercise sampled analysis through real float EXR readers in a fresh Nuke."""

import re
import runpy
import tempfile
from pathlib import Path

import nuke


def main():
    if nuke.root().modified() or nuke.root().name() != "Root" or nuke.allNodes():
        raise RuntimeError("Run in a fresh Nuke terminal session.")
    v = runpy.run_path(str(Path(__file__).with_name("verify.py")))
    nuke.root()["format"].setValue(nuke.addFormat("512 288 1.5 ReadTest"))
    nuke.root()["first_frame"].setValue(1001)
    nuke.root()["last_frame"].setValue(1004)
    nuke.frame(1002)
    base = nuke.nodes.Constant(first=1001, last=1004)
    clean = nuke.nodes.Expression(
        inputs=[base],
        expr0="x/width",
        expr1="y/height",
        expr2="(frame-1000)/10",
        expr3="1",
    )
    noisy = nuke.nodes.Expression(inputs=[clean])
    for i, c in enumerate("rgb"):
        noisy["expr" + str(i)].setValue(
            f"{c}+.01*(frame-1000)*(random(x+{i},y+frame)-.5)"
        )
    with tempfile.TemporaryDirectory(prefix="dasgrain-read-test-") as tmp:
        folder = Path(tmp)

        def sequence(name, image):
            filename = str(folder / (name + ".%04d.exr"))
            write = nuke.nodes.Write(
                inputs=[image],
                file=filename,
                file_type="exr",
                channels="rgba",
                datatype="32 bit float",
                raw=True,
            )
            nuke.execute(write, 1001, 1004)
            nuke.delete(write)
            return nuke.nodes.Read(
                file=filename,
                first=1001,
                last=1004,
                origfirst=1001,
                origlast=1004,
                raw=True,
            )

        reference = sequence("clean", clean)
        plate = sequence("plate", noisy)
        g = v["setup"](v["NEW"], [reference, plate, reference])
        g["number_of_frames"].setValue(4)
        g["sample_count"].setValue(20)
        g["scatter"].setValue(True)
        g["sample_frame"].setValue(1003)
        v["invoke"](g)
        saved = v["luts"](g)
        blue = saved[0].splitlines()[2]
        points = re.findall(r"x([-+.0-9eE]+) ([-+.0-9eE]+)", blue)
        assert len(points) == 4, blue
        for i, (x, y) in enumerate(points, 1):
            assert (
                abs(float(x) - i / 10) < 1e-5 and abs(float(y) - i * 0.0025) < 0.0004
            ), blue
        for frame in (1001, 1003, 1004):
            v["pixels"](folder, g, "reading", frame)
            v["invoke"](g)
            assert v["luts"](g) == saved
        # A second Group on a cropped branch can leave a blue-only channel
        # request on the shared inputs. Recheck all RGB amplitudes afterward.
        cropped = []
        for source in (plate, reference):
            crop = nuke.nodes.Crop(inputs=[source], reformat=False)
            crop["box"].setValue([28, 30, 470, 240])
            cropped.append(crop)
        g.setInput(1, cropped[0])
        g.setInput(2, cropped[1])
        v["invoke"](g)
        expected = v["luts"](g)
        other = v["setup"](v["NEW"], [reference, *cropped])
        other["analysis_method"].setValue("Classic")
        other["number_of_frames"].setValue(4)
        other["sample_count"].setValue(5)
        v["invoke"](other)
        v["invoke"](g)
        assert v["luts"](g) == expected
        assert nuke.frame() == 1002
        print(
            "PASS EXR readback, pixel aspect 1.5, 1001–1004, calibrated amplitudes and repeat after scatter",
            flush=True,
        )


if __name__ == "__main__":
    main()
