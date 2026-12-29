# DasGrain 3.0

[Fabian Holtz’s DasGrain](https://www.nukepedia.com/tools/gizmos/other/dasgrain/) starts with the best grain reference on a shot, the plate itself. Subtract a clean pass, measure how the residual changes with exposure, then put the right amount back on the comp. I wanted to keep that workflow and the editable RGB curves.

Two things kept getting in the way. A few pixels of edge blend could turn Scatter into the slowest part of a regrain. And if I cancelled a long analysis, I could lose the curves I had just adjusted. This fork started with those problems. It grew into an experiment in how quickly you can get a useful match while keeping the result easy to inspect and change.

## Get the Group

Both files are self-contained Nuke Groups that you can download and paste into the node graph.

| Download | Contents |
| --- | --- |
| [BDE_DasGrain.nk](BDE_DasGrain.nk) | Standard Group with Python analysis and Blink scatter |
| [BDE_DasGrain_portable.nk](BDE_DasGrain_portable.nk) | Same workflow with optional embedded C++ analysis for Apple silicon Nuke 15.0v1 and 17.1v2 |

No compiler or additional DasGrain plug-in is needed to paste and render either Group. The standard Group uses the embedded Python analyzer unless a matching native library is available. The portable Group also offers to load a matching bundled library on the first sampled Analyze in the GUI. You can decline and use Python.

If you prefer the Nuke Script Editor, save the download locally and paste it with the path to your copy.

```python
import nuke
nuke.nodePaste("/path/to/BDE_DasGrain.nk")
```

## Using it on a shot

1. Connect the comp, original plate and degrained plate to inputs 0, 1 and 2. Inputs 3 and 4 accept an optional mask and external normalized grain.
2. Set the project color space and the camera’s native linear space. Start with **Balanced → Rising → Analyze**. The resulting RGB curves are editable on the **Adjust** tab.
3. For grain replacement, enable **Scatter** on the **Replace** tab. Select a box of even grain, clear of picture detail. Start with **Patch blend**, a 40 px cell size and 2 px edge blend.
4. Check **grain QC** and the regrained comp in motion. If the replacement mask crosses correlated grain, try **Linear** for the mask blend.

![Scatter and replacement controls in Nuke](dasgrain/controls.png)

## What changed since DasGrain 1.8

- **Analysis.** Quick, Balanced and Detailed aim for 12,000, 32,000 and 128,000 sampled pixels respectively across the selected frames. The original full-frame method remains available as Classic. The new fitter uses a signed logarithmic exposure axis, weighted median centering and robust residual limits to reduce the influence of missed detail and outliers. Rising smooths downward steps in the response. Measured keeps dips such as highlight roll-off.
- **Scatter.** Patch blend translates intact RGB patches on the original pixel grid. Overlapping patches use a variance-preserving weight normalization for independent grain. The patch lattice changes phase and rotation per frame. A second mode, Fast Voronoi, uses Blink for the offset calculation. Classic Voronoi retains the original pattern.
- **Soft masks.** Equal power preserves the combined variance of independent, zero-mean grain. Linear is useful when the grain is shared or correlated. Classic retains the old gain approximation.
- **Reliability.** A cancelled or failed Analyze keeps the previous curves. Zero response is handled explicitly, temporary analysis state is restored, and saved Groups keep editable RGB curves without a dependency on C++.

These choices have trade-offs. Sampled analysis can miss small mattes or poorly represented exposure ranges. Try Detailed or add frames when coverage is sparse. Scatter needs a clean box inside the held image data window of at least 8 × 8 pixels. Larger boxes give the pattern more texture variety. The variance-preserving weights assume the overlapping patches are independent. Check the result against the plate in motion.

## Where the time went

**Scatter** originally hid cell edges by evaluating multiple time offsets. With a 2 px blend, that means nine samples. Patch blend computes the overlap in a single Blink pass. At a boundary it looks up at most four patches, keeps the three color channels together and normalizes the weights. This changes the layout of the seams and the grain realization. For the original pattern, choose Classic Voronoi. Fast Voronoi is a middle ground that tests 16 candidates instead of 25 and keeps the original edge blending.

**Analyze** used to revisit the image for each brightness bin and channel. The sampled methods spread points across the frame and read all three channels at the same locations. Sharing scanlines saves upstream work. Adding more brightness bins now mostly changes the fit. It no longer multiplies the number of full-frame passes.

**The optional C++ analyzer** is the extra. Even after sampling fewer pixels, Python was crossing into Nuke for every channel of every point. A small NDK node reads the two inputs a scanline at a time, fits the same curves in C++ and returns just the frame list and RGB knots. The Group checks all three curves before it replaces anything, then deletes the temporary node. That saves time when you click Analyze. Playback and renders use the saved curves.

## Measured results

These are synthetic tests on an Apple M5 Pro with two Nuke threads. Actual shots depend on the input reads, upstream nodes, selected frames and hardware.

**Analyze** at 1920 × 1080 across ten frames, with 20 brightness bins. Median of six clicks per method across two sessions, with the Nuke image cache cleared between trials. All sampled Python and native pairs produced identical serialized RGB curves.

| Nuke | Original 1.8 | Balanced Python | Balanced C++ | C++ speedup over Balanced Python |
| --- | ---: | ---: | ---: | ---: |
| 15.0v1 | 773 ms | 360 ms | 41 ms | 8.8× |
| 17.1v2 | 732 ms | 539 ms | 41 ms | 13.1× |

The 1.8 timings use its full-frame method. In another Nuke 17.1v2 test, reading synthetic half-float RGB EXR sequences with a warm OS file cache, Balanced went from 488 ms in Python to 51 ms in C++ (9.6×).

**Scatter and regrain** in the Nuke 17.1v2 GUI using a 40 px cell size and 2 px edge blend. Median of three timed frames after one warm-up, with each case consumed by a full-frame CurveTool. The render graph is unchanged from 2.0, where these measurements were taken.

| Format | Backend | Original 1.8 | Patch blend | Speedup |
| --- | --- | ---: | ---: | ---: |
| 1080p | CPU | 1,032 ms | 49 ms | 21.1× |
| 1080p | GPU enabled | 1,019 ms | 52 ms | 19.6× |
| 4K UHD | CPU | 4,155 ms | 151 ms | 27.5× |
| 4K UHD | GPU enabled | 4,060 ms | 326 ms | 12.5× |

GPU enabled refers to the Nuke setting and reported GPU. Timings exclude Analyze and file encoding. The 4K GPU-enabled Patch blend trials varied from 134 to 332 ms. Much of the speed difference comes from replacing the original temporal edge supersampling.

For quality, a controlled 12-stop estimator test with known Gaussian grain amplitude, a 0.35-sigma offset and 1% large residuals produced 3.65% mean absolute relative error across 32 knots. An uncorrected absolute residual estimator using the same samples, bins and pooling produced 30.19%. A synthetic scatter test measured a seam-to-interior standard deviation ratio of 0.987 and adjacent-frame correlation of −0.006.

The tests also cover masks, cropped data windows, held frames, existing scripts, cancelled analysis, save and reopen, EXR sequences and comparisons against 1.8. The [technical guide](dasgrain/README.md) contains the full methods, additional measurements, reproducible test commands and known limits. Production footage, stereo, farm hosts and long-session crash rates still need testing.

## Compatibility and acceleration

The five inputs, outputs, camera-space controls and editable response curves are preserved. Existing scripts that contain embedded 1.8 Groups keep those Groups. Classic analysis, Classic Voronoi and Classic mask blend are available for comparison with the original behavior. A separate [NST toolkit drop-in](dasgrain/dropin/NST_DasGrain.gizmo) can be tested using `nuke.createNode("NST_DasGrain")` in a fresh session with that directory on the plug-in path.

Testing used Nuke 15.0v1 and 17.1v2 on Apple silicon macOS. These are the exact versions supported by the bundled C++ analyzer. Other Nuke versions and platforms use the Python analysis path when a compatible Group loads. They remain untested here. See the [native source and build instructions](dasgrain/README.md#development) to build the optional library locally against the exact Nuke SDK.

The portable Group’s libraries are ad hoc signed locally and have no Developer ID notarization. Loading requires your consent in a matching Nuke GUI session, and a headless session never extracts a bundled binary. The analyzer is used only during Analyze. Saved curves and regrain rendering work independently of the library, including when a script is moved to another machine.

## Source and credits

This standalone project is [dr1pvfx/DasGrain](https://github.com/dr1pvfx/DasGrain), developed on the `dev` branch. The [source directory](dasgrain/) includes readable Python, Blink and C++ source, the Group generator, and synthetic regression and benchmark scripts. It retains a [pinned 1.8 reference](NukeSurvivalToolkit/gizmos/NST_DasGrain.gizmo) to reproduce generation and test Classic against the original.

Thanks to Fabian Holtz for creating DasGrain, Ivan Busquets for the original Voronoi work, and Tony Lyons for the [Nuke Survival Toolkit](https://github.com/CreativeLyons/NukeSurvivalToolkit_publicRelease). This fork retains the toolkit’s [MIT license](LICENSE).
