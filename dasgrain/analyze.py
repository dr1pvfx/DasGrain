"""Embedded in the Analyze button. Only analysis can load the native reader."""

import math

import nuke
from response import fit, positions


def frames_for(node, first, last):
    if last < first:
        raise ValueError("Plate and degrained plate have no frames in common.")
    count = int(node["number_of_frames"].value())
    if not 0 <= count <= 4096:
        raise ValueError("Use 0–4096 automatic frames.")
    frames = set()
    if count:
        # Keep v1.8's cumulative rounding, including halfway cases.
        distance = (last - first) / count
        frame = first + distance / 2
        for _ in range(count):
            frames.add(round(frame))
            frame += distance

    for item in node["additional_frames"].value().split(","):
        if not item.strip():
            continue
        span = nuke.FrameRange(item.strip())
        step = abs(span.increment())
        if not step:
            raise ValueError("Frame step cannot be zero.")
        # Clip before expanding, preserving the stride of descending ranges too.
        start, end = sorted((span.first(), span.last()))
        start, end = max(first, start), min(last, end)
        start += (span.first() - start) % step
        extra = range(start, end + 1, step)
        if len(extra) > 4096:
            raise ValueError("Choose at most 4096 frames. Try a larger step.")
        frames.update(extra)
        if len(frames) > 4096:
            raise ValueError("Choose at most 4096 frames. Try a larger step.")
    if not frames:
        raise ValueError("Select frames inside the common plate range.")
    return sorted(frames)


def sample_range(tool, frames, channel, index):
    low, high = tool["minlumapixvalue"], tool["maxlumapixvalue"]
    tool["channels"].setValue(channel)
    for knob in (low, high):
        knob.clearAnimated()
        knob.setAnimated()
    nuke.execute(tool, nuke.FrameRanges(frames))
    bounds = []
    for knob, reduce in ((low, min), (high, max)):
        keys = knob.animation(index).keys()  # Nuke AnimationKeys, not a mapping
        values = [key.y for key in keys]
        if len(values) != len(frames) or not all(map(math.isfinite, values)):
            raise ValueError("No finite brightness range for " + channel)
        bounds.append(reduce(values))
    return bounds


def measure(node, frames, samples, task):
    warp, blend = node.node("TimeWarp1"), node.node("FrameBlend1")
    scan, average = node.node("CurveTool_Range"), node.node("CurveTool")
    keyer, copy = node.node("Expression2"), node.node("Copy2")
    intensity = average["intensitydata"]
    x, y, r, t = average["ROI"].value()
    area = (r - x) * (t - y)
    if area <= 0:
        raise ValueError("Empty analysis region.")
    # These are private working knobs. Do not retain frame curves, measured
    # extrema or intermediate keyer values in the artist's saved script.
    scratch = [
        warp["lookup"],
        blend["endframe"],
        copy["from0"],
        scan["channels"],
        scan["minlumapixvalue"],
        scan["maxlumapixvalue"],
        scan["minlumapixdata"],
        scan["maxlumapixdata"],
        keyer["temp_expr0"],
        keyer["temp_expr1"],
        intensity,
    ]
    saved = [(knob, knob.toScript()) for knob in scratch]
    curves = []
    try:
        # One frame needs neither temporal operator.
        warp["disable"].setValue(len(frames) == 1)
        blend["disable"].setValue(len(frames) == 1)
        if len(frames) > 1:
            warp["lookup"].clearAnimated()
            warp["lookup"].setAnimated()
            keys = [nuke.AnimationKey(i, frame) for i, frame in enumerate(frames)]
            warp["lookup"].animation(0).addKey(keys)
            blend["endframe"].setValue(len(frames) - 1)
        at = frames[0] if len(frames) == 1 else nuke.frame()
        for index, channel in enumerate(("red", "green", "blue")):
            if task.isCancelled():
                return None
            task.setMessage(channel + " range")
            copy["from0"].setValue("rgba." + channel)
            low, high = sample_range(scan, frames, channel, index)
            radius = (high - low) / samples / 2
            # A constant channel has only one distinct sample interval.
            bins = samples if high > low else 1
            points = {}
            for i in range(bins):
                if task.isCancelled():
                    return None
                task.setMessage(f"{channel}  {i + 1}/{bins}")
                task.setProgress(int(100 * (index + i / bins) / 3))
                centre = i / bins * (high - low) + low + radius
                keyer["temp_expr0"].setValue(str(centre - radius))
                keyer["temp_expr1"].setValue(str(centre + radius))
                intensity.clearAnimated()
                intensity.setAnimated()
                nuke.execute(average, at, at)
                grain, level, _, weight = intensity.value()
                if not all(map(math.isfinite, (grain, level, weight))):
                    raise ValueError("Non-finite grain sample in " + channel)
                if weight * area >= 10:
                    points[level / weight] = grain / weight
            if not points:
                raise ValueError(
                    f"No usable {channel} samples. Check the mask and degrain."
                )
            keys = " ".join(f"x{x} {y}" for x, y in sorted(points.items()))
            curves.append(channel + " {curve " + keys + "}")
        return "\n".join(curves)
    finally:
        warp["disable"].setValue(True)
        blend["disable"].setValue(True)
        for knob, script in saved:
            knob.clearAnimated()
            knob.fromScript(script)


def native_factory():
    """Match the exact host build. Never search a comp's working directory."""
    import os
    import platform
    import sys

    if sys.platform != "darwin" or platform.machine() != "arm64":
        return None
    directory = os.environ.get(
        "BDE_DASGRAIN_NATIVE_DIR",
        os.path.expanduser("~/Library/Application Support/BDE/DasGrain/3"),
    )
    if not os.path.isabs(directory):
        raise ValueError("BDE_DASGRAIN_NATIVE_DIR must be an absolute path.")
    name = "BDEGrainAnalyze3_" + nuke.NUKE_VERSION_STRING.replace(".", "_")
    path = os.path.join(directory, name + ".dylib")
    if not os.path.isfile(path):
        return None
    nuke.load(path)
    return getattr(nuke.nodes, name)


def native_curves(payload, frames, bins):
    # The receipt is written once, after all frames and fits succeed. Validate
    # every numeric field before assembling any Nuke curve script.
    from itertools import pairwise

    if payload.startswith("error "):
        raise ValueError(payload[6:])
    fields = payload.split("|")
    if len(fields) != 4 or [int(f) for f in fields[0].split()] != frames:
        raise RuntimeError("Incomplete native analysis. Previous curves retained.")
    curves = []
    for channel, values in zip(("red", "green", "blue"), fields[1:]):
        numbers = list(map(float, values.split()))
        if (
            not 2 <= len(numbers) <= 2 * bins
            or len(numbers) % 2
            or not all(map(math.isfinite, numbers))
        ):
            raise RuntimeError("Invalid native " + channel + " response.")
        points = list(zip(numbers[::2], numbers[1::2]))
        if any(y <= 0 for x, y in points) or any(
            x >= next_x for (x, _), (next_x, _) in pairwise(points)
        ):
            raise RuntimeError("Invalid native curve coordinates.")
        keys = " ".join(f"x{x} {y}" for x, y in points)
        curves.append(channel + " {curve " + keys + "}")
    return "\n".join(curves)


def native_measure(node, factory, frames, bins, target, task, mask):
    task.setMessage(f"Native RGB analysis • {len(frames)} frames")
    if task.isCancelled():
        return None
    # Keep temporary node edits out of Undo. The artist's final curve edit
    # happens after this scope, with the original undo state restored.
    nuke.Undo.disable()
    try:
        reader = factory(inputs=[node.node("CleanProbe"), node.node("GrainProbe")])
        try:
            reader["frame_count"].setValue(len(frames))
            reader["target"].setValue(target)
            reader["bins"].setValue(bins)
            reader["mask_mode"].setValue(mask)
            reader["rising"].setValue(node["curve_shape"].value() == "Rising")
            if task.isCancelled():
                return None
            nuke.execute(reader, nuke.FrameRanges(frames), views=[nuke.thisView()])
            if task.isCancelled():
                return None
            if reader.treeHasError():
                raise RuntimeError("Native analysis input failed.")
            return native_curves(reader["result"].value(), frames, bins)
        finally:
            nuke.delete(reader)
    finally:
        nuke.Undo.enable()


def robust_measure(node, frames, samples, task, quality):
    total = {"Quick": 12000, "Balanced": 32000, "Detailed": 128000}[quality]
    if len(frames) > 512:
        raise ValueError("Use up to 512 frames for sampled analysis.")
    budget = min(65536, max(256, total // len(frames)))
    width, height = node.input(1).width(), node.input(1).height()
    if width <= 0 or height <= 0:
        raise ValueError("Invalid image dimensions.")
    clean = node.node("CleanProbe")
    grain = node.node("GrainProbe")
    masked = node.node("ChannelMerge1")["A"].value() != "none"
    invert = node["invert_1"].value()
    if masked and node.input(3) is None:
        raise ValueError("Connect the analysis mask or set it to none.")
    factory = native_factory()
    if factory is not None:
        return native_measure(
            node,
            factory,
            frames,
            samples,
            total,
            task,
            (2 if invert else 1) if masked else 0,
        )
    nuke.tprint("DasGrain • No matching native reader. Analyzing with Python.")
    # Nuke 15 can cache a previous render's channel request. A one-pixel
    # request also resets a previous Node.sample read failure on retry.
    reader = node.node("ProbeRequest")
    scratch = reader["intensitydata"]
    saved = scratch.toScript()
    requests = [probe["temp_expr0"] for probe in (clean, grain)]
    previous = [knob.toScript() for knob in requests]
    channels = ("red", "green", "blue")
    data = [[], [], []]
    try:
        for i, frame in enumerate(frames):
            if task.isCancelled():
                return None
            task.setMessage(f"Sampling frame {frame}  ({i + 1}/{len(frames)})")
            task.setProgress(int(i * 90 / len(frames)))
            # Nuke caches the first sample context until a knob changes.
            # Invalidate both leaf ops before explicitly sampling this frame.
            if i == 0 and nuke.NUKE_VERSION_MAJOR != 15:
                nuke.execute(reader, frame, frame)
            for knob in requests:
                knob.setValue(f"({frame})")
            if nuke.NUKE_VERSION_MAJOR == 15:
                nuke.execute(reader, frame, frame)
            pixels = [
                point
                for row in positions(width, height, budget, frame)
                for point in row
            ]
            if masked:
                weights = [clean.sample("alpha", x, y, frame=frame) for x, y in pixels]
                if invert:
                    weights = [1.0 - w for w in weights]
            else:
                weights = [1.0] * len(pixels)
            levels = [
                (
                    clean.sample("red", x, y, frame=frame),
                    clean.sample("green", x, y, frame=frame),
                    clean.sample("blue", x, y, frame=frame),
                )
                for x, y in pixels
            ]
            initial = sum(map(len, data))
            for j, ((x, y), level, weight) in enumerate(zip(pixels, levels, weights)):
                if j % 2048 == 0 and task.isCancelled():
                    return None
                if weight <= 0 or not math.isfinite(weight):
                    continue
                for k, channel in enumerate(channels):
                    residual = grain.sample(channel, x, y, frame=frame)
                    if residual and math.isfinite(residual) and math.isfinite(level[k]):
                        data[k].append((level[k], residual, min(weight, 1.0)))
            # Node.sample can return zeros and only flag a failed Read on
            # the input tree. A masked frame with no support is otherwise valid.
            if clean.treeHasError() or grain.treeHasError():
                raise RuntimeError(f"Analysis input failed on frame {frame}.")
            if sum(map(len, data)) == initial and not masked:
                raise ValueError(
                    f"No residual on frame {frame}. Check the plate and degrain or exclude this frame."
                )
    finally:
        scratch.clearAnimated()
        scratch.fromScript(saved)
        for knob, value in zip(requests, previous):
            knob.fromScript(value)
    curves = []
    for i, channel in enumerate(channels):
        if task.isCancelled():
            return None
        task.setMessage("Fitting " + channel)
        task.setProgress(90 + i * 3)
        try:
            points = fit(data[i], samples, node["curve_shape"].value() == "Rising")
        except ValueError as exc:
            raise ValueError(f"{channel}: {exc}") from exc
        keys = " ".join(f"x{x} {y}" for x, y in points)
        curves.append(channel + " {curve " + keys + "}")
    return "\n".join(curves)


def analyze(node):
    plate, clean = node.input(1), node.input(2)
    if plate is None or clean is None:
        raise ValueError("Connect plate and degrained plate.")

    def geometry(image):
        fmt = image.format()
        return fmt.width(), fmt.height(), fmt.pixelAspect()

    if geometry(plate) != geometry(clean):
        raise ValueError("Plate and degrained plate formats must match.")
    samples = int(node["sample_count"].value())
    if not 1 <= samples <= 1024:
        raise ValueError("Use 1–1024 brightness samples.")
    frames = frames_for(
        node,
        max(plate.firstFrame(), clean.firstFrame()),
        min(plate.lastFrame(), clean.lastFrame()),
    )
    if not node["analyze"].enabled():
        return
    node["analyze"].setEnabled(False)
    try:
        task = nuke.ProgressTask("DasGrain • Analyze")
        method = node["analysis_method"].value()
        with node:
            if method == "Classic":
                result = measure(node, frames, samples, task)
            else:
                result = robust_measure(node, frames, samples, task, method)
            if result is None or task.isCancelled():
                return
            # One knob change synchronizes both ColorLookups via Sampler1.
            # Nothing touches the artist's curves until all channels succeed.
            lut = node.node("Sampler1")["lut"]
            old = lut.toScript()
            try:
                lut.fromScript(result)
            except Exception:
                lut.fromScript(old)
                raise
            task.setProgress(100)
    finally:
        node["analyze"].setEnabled(True)
