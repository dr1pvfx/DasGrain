"""Embedded in the Troubleshoot button."""

import math
from itertools import pairwise

import nuke


def troubleshoot(node):
    messages = []
    inputs = [node.input(i) for i in range(3)]
    if None in inputs:
        messages.append(
            "Connect comp, plate and degrained plate to their respective inputs."
        )
    else:
        formats = [image.format() for image in inputs]
        if len({(f.width(), f.height(), f.pixelAspect()) for f in formats}) > 1:
            messages.append("The input formats or pixel aspect ratios differ.")
        _, plate, clean = inputs
        if (plate.firstFrame(), plate.lastFrame()) != (
            clean.firstFrame(),
            clean.lastFrame(),
        ):
            messages.append(
                "Check that the plate and degrained frame ranges correspond."
            )
    messages.append("Use the original plate and degrain before paint or despill.")
    if node["luminance"].value() <= 0:
        messages.append(
            "Use a positive luminance amount. Compensation is currently bypassed."
        )
    elif node["luminance"].value() == 1:
        messages.append("If the plate retains luminance grain, set the degrain amount.")
    # In a LookupCurves script, x positions carry an 'x' prefix. Values are
    # plain numbers. Ignore interpolation tags and compare numbers per curve.
    for line in node.node("Sampler1")["lut"].toScript().splitlines():
        channel, _, data = line.partition("{curve")
        if not data:
            continue
        values = []
        for token in data.rstrip("}").split():
            try:
                values.append(float(token))
            except ValueError:
                continue
        if not values:
            messages.append("Missing " + channel.strip() + " response. Run Analyze.")
        elif (
            not all(map(math.isfinite, values))
            or min(values) <= 0
            or (
                node["curve_shape"].value() == "Rising"
                and any(b < a for a, b in pairwise(values))
            )
        ):
            messages.append(
                "Check the " + channel.strip() + " curve for dips or invalid values."
            )
    if node["scatter"].value():
        if tuple(node["box"].value()) == (100, 100, 500, 300):
            messages.append(
                "Scatter uses the default box. Pick an area without plate detail."
            )
        if (
            node["edge_blend_size"].value() >= 3
            and node["scatter_mode"].value() != "Patch blend"
        ):
            messages.append("Edge blending is expensive. Try 0–2 while working.")
    messages.append(
        "After copying from another shot, reanalyze and reset the scatter box."
    )
    nuke.message("<b>DasGrain checks</b><br><br>" + "<hr>".join(messages))
