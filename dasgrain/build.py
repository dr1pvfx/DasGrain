"""Generate a portable Group from the pinned upstream graph. Run with Python 3."""

import argparse
import base64
import hashlib
import json
import textwrap
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "NukeSurvivalToolkit/gizmos/NST_DasGrain.gizmo"
EXPECTED = "2e4e1eba6a41dee0e3d1dc9c3cf3f26a340669b9319655479448291e6fb3323b"
OUTPUT = HERE.parent / "BDE_DasGrain.nk"
DROPIN = HERE / "dropin/NST_DasGrain.gizmo"


def quote(source):
    escapes = {"\n": r"\n", "\t": r"\t"}
    return (
        '"'
        + "".join(escapes.get(c, "\\" + c if c in '\\"[{}$' else c) for c in source)
        + '"'
    )


def portable_loader():
    # Build only the two explicitly qualified hosts. Keep binaries and the
    # resulting single-file distribution out of the source checkout's history.
    libraries = {}
    for version in ("15.0v1", "17.1v2"):
        name = "BDEGrainAnalyze3_" + version.replace(".", "_") + ".dylib"
        binary = (HERE / "native/bin" / name).read_bytes()
        libraries[version] = (
            len(binary),
            hashlib.sha256(binary).hexdigest(),
            base64.b64encode(zlib.compress(binary, 9)).decode("ascii"),
        )
    code = (HERE / "native/portable.py").read_text(encoding="utf-8")
    marker = "{}  # BUILD_LIBRARIES"
    if code.count(marker) != 1:
        raise ValueError("Missing portable library marker")
    return code.replace(marker, repr(libraries))


def button(name, *, portable=False):
    code = (HERE / (name + ".py")).read_text(encoding="utf-8")
    if name == "analyze":
        code = code.replace(
            "from response import fit, positions",
            (HERE / "response.py").read_text(encoding="utf-8"),
        )
        if portable:
            code = code.replace("def native_factory():", "def installed_factory():")
            code += "\n\n" + portable_loader()
    # Nuke runs button scripts and nested callbacks in a shared namespace.
    wrapped = f"def _bde_{name}(node):\n" + textwrap.indent(code, "    ")
    wrapped += f"    {name}(node)\n_bde_{name}(nuke.thisNode())\n"
    compile(wrapped, name, "exec")
    return quote(wrapped)


def guard_colorspaces(graph):
    # Match the studio template. During Group teardown Nuke can delete
    # OCIOColorSpace1 before the expressions linked to its knobs.
    for field in ("in_colorspace", "out_colorspace"):
        target = "OCIOColorSpace1." + field
        direct = "{{" + target + "}}"
        guarded = '{{"\\[exists ' + target + "]?" + target + ':0"}}'
        if graph.count(direct) + graph.count(guarded) != 3:
            raise ValueError("Unrecognized OCIO links")
        graph = graph.replace(direct, guarded)
    return graph


def build(*, keep_name=False, portable=False):
    graph = ORIGINAL.read_text(encoding="utf-8")
    if hashlib.sha256(graph.encode()).hexdigest() != EXPECTED:
        raise ValueError(
            "Upstream changed. Review the graph and retest before rebasing."
        )

    def change(old, new):
        nonlocal graph
        if graph.count(old) != 1:
            raise ValueError(f"Expected one occurrence of {old[:80]}")
        graph = graph.replace(old, new)

    def line(prefix):
        (match,) = (s for s in graph.splitlines() if s.startswith(prefix))
        return match

    if not keep_name:
        change(" name DasGrain\n", " name BDE_DasGrain\n")
    title = "BDE DasGrain</font> 3.0" + (" Portable" if portable else "")
    change("DasGrain</font> v1.8", title)
    change("Last change: 2021-03-07", "Based on DasGrain v1.8 (2021-03-07)")
    license_text = (HERE.parent / "LICENSE").read_text(encoding="utf-8")
    info = line(" addUserKnob {26 thanks ")
    change(
        info,
        info
        + '\n addUserKnob {26 bde_license l "" +STARTLINE T '
        + quote(license_text)
        + "}",
    )
    change(
        "Leave this at 1", "Nonpositive settings bypass compensation. Leave this at 1"
    )
    change(
        "this is where the magic happens",
        "Use the installed analyzer or ask before loading the bundled Mac library. Choose No for Python."
        if portable
        else "Use the native analyzer when installed. Other hosts fall back to Python. Cancel keeps the previous curves.",
    )
    for name in ("analyze", "troubleshoot"):
        old = line(" addUserKnob {22 " + name + " ")
        change(
            old,
            old.partition(' T "')[0]
            + " T "
            + button(name, portable=portable)
            + " +STARTLINE}",
        )

    anchor = line(" addUserKnob {3 number_of_frames ")
    change(
        anchor,
        ' addUserKnob {4 analysis_method l method t "Balanced, Quick and Detailed fit robust RGB curves from stratified pixel samples. Classic scans whole frames for each brightness bin." M {Balanced Quick Detailed Classic}}\n'
        + anchor,
    )
    anchor = line(" addUserKnob {4 analysis_method ")
    change(
        anchor,
        anchor
        + '\n addUserKnob {4 curve_shape l "response" t "Rising pools dips caused by noise. Measured keeps them, including highlight roll-off. Applies to sampled methods." M {Rising Measured}}',
    )
    anchor = " Sampler {\n  inputs 0"
    change(anchor, (HERE / "probes.nk").read_text(encoding="utf-8") + anchor)
    change(
        line(" addUserKnob {3 sample_count "),
        ' addUserKnob {3 sample_count l "brightness bins" t "Maximum points per RGB curve. Sparse bins are merged. Classic uses the original exposure bins."}',
    )
    change(
        line(" addUserKnob {6 scatter "),
        ' addUserKnob {6 scatter l activate t "Resample normalized grain inside the sample box on the held frame." +STARTLINE}',
    )
    change(
        line(" addUserKnob {6 overlay "),
        ' addUserKnob {6 overlay l "overlay cell pattern" t "Show the patch boundaries. Turn off before rendering." +STARTLINE}',
    )
    change(
        line(" addUserKnob {7 cell_size "),
        ' addUserKnob {7 cell_size l "cell size" t "Larger cells preserve low frequencies. Patch blend fits the sample box automatically." R 1 200}',
    )
    change(
        line(" addUserKnob {26 concealer_help "),
        ' addUserKnob {26 concealer_help l " " T "Inspect seams in grain QC. Try 1 or 2 pixels of overlap."}',
    )
    change(
        "sloooow - keep this below 3 if possible", "Voronoi cost rises quickly above 1"
    )
    change(
        line(" addUserKnob {26 dont_despair "),
        ' addUserKnob {26 dont_despair l "" +STARTLINE T "For issues with this fork, record the Nuke version, settings and input formats."}',
    )
    # Nuke 17 validates duplicate Groups before their inputs are connected.
    for name in ("Copy2", "Copy4"):
        anchor = "  name " + name + "\n"
        change(anchor, anchor + '  disable {{"!\\[exists parent.input2.name]"}}\n')
    # Normalizing an empty/zero curve previously produced Inf or NaN.
    for c in "rgb":
        change(
            f"B{c} * (target / A{c})", f"abs(A{c}) > 1e-10 ? B{c} * (target / A{c}) : 0"
        )
    change(
        "1 / parent.luminance - 1",
        "parent.luminance > 0 ? 1 / parent.luminance - 1 : 0",
    )
    change(
        "width / parent.cell_size",
        "parent.cell_size >= 1 ? width / parent.cell_size : 0",
    )
    # Edge blend is a (size + 1)^2 supersample. Bound the operator itself
    # as well as surfacing invalid requests through the output Assert.
    change(
        "edge_blend_size {{parent.edge_blend_size}}",
        'edge_blend_size {{"clamp(parent.edge_blend_size, 0, 15)"}}',
    )
    change("size {{parent.parent.edge_blend_size}}", "size {{parent.edge_blend_size}}")
    change(
        "This is a bit hacky and slow.",
        "Use 0–15. Patch blend uses up to four taps. Voronoi uses temporal samples.",
    )
    edge = line(" addUserKnob {3 edge_blend_size ")
    change(edge, edge + "\n edge_blend_size 2")
    old_test = (
        "Expression3.maxx > Expression3.minx && Expression3.maxy > Expression3.miny"
    )
    change(
        old_test,
        "parent.cell_size >= 1 && parent.parent.edge_blend_size >= 0 && "
        "parent.parent.edge_blend_size <= 15 && (parent.parent.scatter_mode == 0 ? "
        "SourceArea.box.r - SourceArea.box.x >= 8 && "
        "SourceArea.box.t - SourceArea.box.y >= 8 : " + old_test + ")",
    )
    change(
        "increase sample box size or decrease cell size",
        "Use cells of at least 1 px, edge blend 0–15 and a box inside the image. Patch blend needs 8 by 8 px. Voronoi needs room for cells and margins.",
    )
    for coord, channel in zip("xy", "rg"):
        wrap = f"({channel} + (max{coord} - min{coord}) - min{coord}) % (max{coord} - min{coord}) + min{coord}"
        change(wrap, f"max{coord} > min{coord} ? {wrap} : 0")
    # Button and knob callbacks share the Script Editor namespace in Nuke.
    # In particular the upstream callbacks overwrite variables named n and k.
    change(
        line(" onCreate "),
        " onCreate " + quote("nuke.thisNode()['box'].setFlag(nuke.NO_ANIMATION)"),
    )
    change(
        line(" knobChanged "),
        " knobChanged "
        + quote(
            "def _bde_grain_changed(node, knob):\n"
            "    if knob.name() == 'box':\n"
            "        node['sample_frame'].setValue(nuke.frame())\n"
            "    elif knob.name() == 'scatter':\n"
            "        node['divider04'].setVisible(not knob.value())\n"
            "        node['divider05'].setVisible(knob.value())\n"
            "_bde_grain_changed(nuke.thisNode(), nuke.thisKnob())"
        ),
    )
    change(
        line("  onCreate "),
        "  onCreate " + quote("nuke.thisNode()['sampler'].setEnabled(False)"),
    )
    change(
        line("  knobChanged "),
        "  knobChanged "
        + quote(
            "def _bde_grain_sync(group, knob):\n"
            "    if knob.name() == 'lut':\n"
            "        for name in ('ColorLookup1', 'ColorLookup2'):\n"
            "            group.node(name)['lut'].fromScript(knob.toScript())\n"
            "_bde_grain_sync(nuke.thisParent(), nuke.thisKnob())"
        ),
    )
    source = (HERE / "VoroNoise.blink").read_text(encoding="utf-8")
    change(line("   kernelSource "), "   kernelSource " + quote(source))
    # The fast path emits the displacement directly. The old Merge and
    # Expression become B-input passthroughs. Keep both paths' wrapping,
    # filtering, mask, frame hold and temporal operations identical.
    gpu = line(" addUserKnob {41 useGPUIfAvailable ")
    change(
        gpu,
        gpu
        + '\n addUserKnob {4 scatter_mode l pattern t "Patch blend keeps RGB samples together, rotates seams and blends overlapping cells. Fast Voronoi uses fewer candidates. Classic retains the original pattern." M {"Patch blend" "Fast Voronoi" "Classic Voronoi"}}',
    )
    for name in ("Merge2", "Expression3"):
        anchor = "   name " + name + "\n"
        change(anchor, anchor + '   disable {{"parent.parent.scatter_mode == 1"}}\n')
    # Pixel-space sampling limits match Expression3's margins. Do not link
    # back to that downstream node for its width or distortion expressions.
    region = []
    for side in "xyrt":
        sign, rounding = ("+", "ceil") if side in "xy" else ("-", "floor")
        scale = " * pixel_aspect" if side in "yt" else ""
        expr = (
            f"parent.box.{side} {sign} (parent.cell_size / 2 + "
            f"{rounding}(parent.edge_blend_size / 2) + parent.amplitude{scale} / 2 + .5)"
        )
        region.append('{"' + expr + '"}')
    anchor = line("   VoroNoise_height ")
    change(
        anchor,
        anchor
        + '\n   VoroNoise_Fast {{"parent.parent.scatter_mode == 1"}}'
        + "\n   VoroNoise_region {"
        + " ".join(region)
        + "}"
        + "\n"
        + r'   VoroNoise_viewOffset {{"parent.parent.stereo == 1 ? \[lsearch \[value root.views] \[view]] : 0"}}',
    )
    spec = json.loads((HERE / "kernel.json").read_text(encoding="utf-8"))
    if hashlib.sha256(source.encode()).hexdigest() != spec["source_sha256"]:
        raise ValueError("Recompile the kernel with describe.py in Nuke")
    change(
        line("   KernelDescription "),
        "   KernelDescription " + quote(spec["description"]),
    )
    patch = (HERE / "PatchScatter.blink").read_text(encoding="utf-8")
    spec = json.loads((HERE / "patch.json").read_text(encoding="utf-8"))
    if hashlib.sha256(patch.encode()).hexdigest() != spec["source_sha256"]:
        raise ValueError("Recompile PatchScatter with describe.py in Nuke")
    template = (HERE / "patch.nk").read_text(encoding="utf-8")
    branch = template.replace("@DESCRIPTION@", quote(spec["description"])).replace(
        "@SOURCE@", quote(patch)
    )
    anchor = "  STMap {\n   inputs 2"
    change(anchor, "set DGheld [stack 0]\n" + anchor)
    change("  Assert {\n", branch + "  Assert {\n")
    # Mix independent normalized sources with unit power over a soft mask.
    anchor = line(" addUserKnob {41 invert_mask_1 ")
    change(
        anchor,
        anchor
        + '\n addUserKnob {4 mask_mix l "mask blend" t "Equal power preserves the strength of independent zero-mean grain. Use Linear for correlated sources or a shared color offset. Classic uses the original gain approximation." M {"Equal power" Linear Classic}}',
    )
    change(
        " end_group\n Multiply {", " end_group\nset DGscatter [stack 0]\n Multiply {"
    )
    anchor = " Dot {\n  name Dot11\n"
    change(anchor, (HERE / "mask.nk").read_text(encoding="utf-8") + anchor)
    return guard_colorspaces(graph)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--portable",
        action="store_true",
        help="Bundle both Mac libraries in a separate Group",
    )
    args = parser.parse_args()
    outputs = (
        [(OUTPUT.with_name("BDE_DasGrain_portable.nk"), build(portable=True))]
        if args.portable
        else [(OUTPUT, build()), (DROPIN, build(keep_name=True))]
    )
    for path, result in outputs:
        if args.check:
            if result.encode() != path.read_bytes():
                raise SystemExit(f"{path.name} needs rebuilding")
        else:
            path.write_bytes(result.encode())
