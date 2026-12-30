# BDE DasGrain 3.0

A self-contained Nuke Group based on Fabian Holtz’s DasGrain 1.8. The fork changes analysis, scatter and soft-mask blending. It keeps the five inputs, outputs, camera-space controls and editable RGB response curves.

## Optional native Analyze

Quick, Balanced and Detailed automatically use C++ for scanline sampling and RGB fitting when a matching native analyzer is available. **Balanced** is the default. Native builds are supported on Apple silicon macOS for Nuke 15.0v1 and 17.1v2. The single-file portable Group below includes both builds. To install standalone libraries for use with the standard Group, build them locally as described under Development, then run `python3 dasgrain/native/install_macos.py` from the repository root. The installer checks the local ad hoc signatures and places the libraries in `~/Library/Application Support/BDE/DasGrain/3/`. These are local builds without Developer ID notarization. Restart Nuke if replacing a library it already loaded.

Analyze looks up the exact Nuke version when clicked. Other platforms and versions without a matching build use the embedded Python code. A mismatched or damaged library that fails to load stops the analysis and leaves the previous curves intact. Classic keeps its original CurveTool workflow. No startup hook is needed.

The native node lives only during analysis. The saved Group contains ordinary editable RGB curves. Opening, rendering and regraining on other machines require no DasGrain library. To remove acceleration, quit Nuke and remove only the installed `BDEGrainAnalyze3_*.dylib` files from the versioned folder.

## Single-file version with Mac acceleration

Download [BDE_DasGrain_portable.nk](../BDE_DasGrain_portable.nk) and share it by itself. This separate Group includes both local Apple silicon builds for Nuke 15.0v1 and 17.1v2. It adds about 67 KiB per Group. Opening, pasting and rendering never ask to load bundled code.

At the first Quick, Balanced or Detailed Analyze in the GUI, the Group reuses a registered analyzer or an existing installation. Otherwise, on a matching Mac, it asks once per Nuke session whether to load the analyzer supplied inside the comp. Only approve code from a source you trust. The embedded checksum detects damage. It cannot authenticate an editable comp. The libraries are ad hoc signed, without notarization.

On approval the Group writes the matching library to a private temporary directory, calls Nuke’s file loader and removes the temporary copy. Nuke keeps the analyzer available until exit. Declining, a missing bundled build or a blocked temporary load leaves Analyze on Python. Headless sessions never extract bundled code. An explicit `BDE_DASGRAIN_NATIVE_DIR` takes precedence over the bundle. As in the standard Group, a broken installed library reports a load error.

For a local build, first build both libraries under `dasgrain/native/bin` as shown below. Run `python3 dasgrain/build.py --portable` and `python3 dasgrain/build.py --portable --check`. The output is the single-file distribution Group. With an isolated HOME, no installed library and a fresh `DASGRAIN_TEST_DIR`, run `dasgrain/native/verify_portable.py` in three fresh Nuke terminal processes sharing that test directory. The tests simulate the GUI responses, check native results and cleanup, then verify exact renders after reopening and Python fallback on a failed load.

## Try it on a shot

1. Paste [BDE_DasGrain.nk](../BDE_DasGrain.nk) into the graph. The Script Editor equivalent is `nuke.nodePaste("/path/to/BDE_DasGrain.nk")`.
2. Connect comp, original plate and degrained plate to inputs 0, 1 and 2. Inputs 3 and 4 take an optional mask and external normalized grain.
3. Set the project and native linear camera spaces. Start with **Balanced → Rising → Analyze**. Inspect the RGB curves on **Adjust**.
4. For grain replacement, use **Replace → Scatter → activate**. Draw a box over even grain with no picture detail. Changing the box holds the source at the current frame. The pattern changes each frame. Start with **Patch blend**, 40 px cells and 2 px edge blend.
5. Check **grain QC** and the regrained comp in motion. Toggle the overlay to inspect seams, then switch it off. If a soft mask joins versions of the same grain, try **Linear** for the mask blend.

![Replace controls in Nuke 17.1v2](controls.png)

## Existing scripts and toolkit integration

The separate [NST_DasGrain.gizmo](dropin/NST_DasGrain.gizmo) exposes the same Group through the toolkit command `nuke.createNode("NST_DasGrain")`. It keeps the original node name. For an isolated trial, add only the extracted `dasgrain/dropin` directory to the plug-in path of a fresh test session before invoking the command. The source copy in `NukeSurvivalToolkit/gizmos` is the unmodified test reference.

Nuke saves these Groups inside each script. Existing embedded 1.8 Groups retain their contents when new nodes use 3.0. No automatic migration runs. A template with its own embedded Group keeps that version too. This package makes no startup, template, shared toolkit or farm changes.

## Analysis

| Method | Target pixels across selected frames | Use |
| --- | ---: | --- |
| Quick | 12,000 | Iterate or check a box |
| Balanced | 32,000 | Default for typical shots |
| Detailed | 128,000 | Small mattes, thin exposure ranges or noisy fits |
| Classic | Full-frame passes | Compare with the v1.8 method |

The sampled modes use deterministic jittered cells and reuse scanlines. They measure all three channels at the same positions. Each frame gets a target of 256 to 65,536 positions, limited by image dimensions. Sampling supports up to 512 selected frames. Classic supports 4,096. Brightness bins are limited to 1–1,024.

The fitter uses a signed logarithmic exposure axis, merges poorly supported bins, weights soft mattes and centers the signed residuals on a weighted median. A robust cap limits the influence of hot pixels and detail missed by the degrain. Quantized two-level variation has a separate fallback. The output stays in mean absolute deviation units. **Rising** pools downward steps by weight. **Measured** retains dips, including real highlight roll-off.

Masks that miss the sampled pixels can leave too few measurements. Widen the matte, add frames or use Detailed. Invalid inputs, an empty fit, cancellation or an error keep the previous RGB curves. The button restores its private working knobs. Explicit frame sampling leaves the playhead alone. Python checks both input trees for read errors, including on masked frames. A one-pixel CurveTool request resets cached errors before a retry. Nuke 15 needs this on each selected frame to clear stale channel requests.

## Scatter and masks

- **Patch blend** uses a Blink kernel for integer translations of whole RGB patches. It rotates the lattice and changes its phase per frame. Distortion bends boundaries while the source samples stay on their original grid. Up to four overlapping patches contribute to a pixel. Normalizing the squared weights preserves variance for independent patches. A filtered estimate of the held box average prevents a uniform color offset from revealing seams.
- Patch blend fits the requested cell size to the source area. The box needs at least 8 × 8 pixels inside the held image data window. A larger area reduces visible repetition. Very small boxes cannot supply the texture diversity of a full plate.
- **Fast Voronoi** computes offsets in Blink with a 4 × 4 neighborhood. **Classic Voronoi** keeps the original 5 × 5 pattern. Both use the old temporal edge blending, which gets expensive quickly. Edge blend is bounded to 0–15. Use 0 for an unblended comparison.
- **Equal power** maintains the combined strength of independent zero-mean grain across replacement masks. A shared bias or correlated source can brighten the transition. Use **Linear** in that case. **Classic** keeps the original gain approximation.
- Zero response no longer divides by zero. Nonpositive luminance bypasses compensation. Troubleshoot checks numerical curve values. The callbacks avoid overwriting common Script Editor variables. OCIO links guard against deletion during Group teardown.

## Benchmark measurements

Apple M5 Pro, two Nuke threads, synthetic inputs. Times describe this workload. Source reads, upstream processing, selected frames, hardware and other activity affect actual shots.

**Analyze, milliseconds per click** at 1920 × 1080 with ten frames, 20 brightness bins and three spatial ramp channels. Median of six trials per method across two sessions, alternating order and clearing Nuke’s image cache. Timings predate the additional Python check for missing masked frames. The test resets the curves and verifies the reader used, all three populated channels and identical serialized curves between Python and native runs of each sampled mode.

| Nuke | Engine | Quick | Balanced | Detailed |
| --- | --- | ---: | ---: | ---: |
| 15.0v1 | Python | 168 | 360 | 1,240 |
| 15.0v1 | C++ | 26 | 41 | 101 |
| 17.1v2 | Python | 216 | 539 | 2,097 |
| 17.1v2 | C++ | 25 | 41 | 112 |

Original 1.8 took 773 ms in 15.0v1 and 732 ms in 17.1v2 for its different full-frame method. Quick was the first mode to load the library. Those first clicks took 32–166 ms across the four sessions.

A separate Nuke 17.1v2 test wrote both synthetic inputs to local half-float RGB EXR sequences before measuring the same ten-frame workload. Median Balanced time fell from 488 to 51 ms and Detailed from 1,909 to 108 ms over six trials. The OS file cache stayed warm.

Native acceleration affects Analyze only. The render graph is unchanged from 2.0. The following measurements are from that version.

**Regrain, milliseconds per frame** in the Nuke 17.1v2 GUI. A full-frame CurveTool consumed the regrain. Each case used 40 px cells, no distortion, one warm-up and three timed frames. The table shows medians. Image caches were cleared between cases. File encoding and Analyze are excluded. GPU enabled means Nuke reported Apple M5 Pro and the Blink control was enabled. No hardware trace was taken.

| Format and backend | Original, 0 px | Fast Voronoi, 0 px | Patch, 0 px | Original, 2 px | Patch, 2 px |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1080p, GPU enabled | 147 | 99 | 49 | 1,019 | 52 |
| 1080p, CPU | 193 | 110 | 54 | 1,032 | 49 |
| 3840 × 2160, GPU enabled | 994 | 590 | 319 | 4,060 | 326 |
| 3840 × 2160, CPU | 759 | 379 | 140 | 4,155 | 151 |

The 4K GPU-enabled Patch blend trials at 2 px ranged from 134 to 332 ms. Try both settings on your own comp. Much of the gain comes from eliminating temporal supersampling, including when Blink runs on CPU.

## Quality and regression checks

- The native builds target each Nuke library’s minimum macOS version. Testing was on one Apple M5 Pro Mac only. The C++ sampling grid matched Python across 35 combinations of frame, aspect and sample count. Fit checks cover signed HDR levels, highlight roll-off, quantized residuals, fractional weights, unsupported bins and invalid data.
- The Analyze button produced identical serialized RGB curves through both engines on both tested Nuke builds, including disjoint negative and positive frames and inverted soft masks. Tests cover 25 repeated analyses, interrupted and incomplete runs, simulated cancellation, a missing middle EXR and retry, graph and Undo state, and the Nuke 17 GUI. A fresh process with no matching binary reopened the script, rendered an identical float RGBA frame and regenerated the same curves in Python.

- A controlled 12-stop test used a known varying Gaussian noise level, a 0.35-sigma offset and 1% large residuals. Mean absolute relative error over 32 knots was 3.65% with the robust estimator and 30.19% with an uncorrected absolute residual estimator using identical samples, bins and pooling. This test isolates the estimator. A camera-footage comparison still needs a shot.
- In the synthetic patch test the seam-to-interior standard deviation ratio was 0.987. Adjacent-frame correlation was −0.006. The test uses a biased source, checks matching red and green samples, and checks that a flat input stays flat. Equal-power and linear mask tests cover a 256-step ramp and inversion.
- Licensed Nuke 15.0v1 and 17.1v2 tests cover analyzed curves, cancel and retry, invalid ranges, missing inputs, zero response, held frames, cropped data windows, all five outputs, external grain, masks, save and reopen, and original and replacement Groups in one script. Classic settings matched the reference in 24 CPU and nine GPU-enabled float RGBA comparisons. Patch CPU and GPU-enabled renders passed a 0.00001 per-channel tolerance at 256 × 160 with distortion off and on.
- Synthetic float EXR sequences at frames 1001–1004 and 1.5 pixel aspect reproduced known per-frame amplitudes. Reanalysis after scatter and a separate Group’s Classic analysis reproduced the saved curves.
- Nuke 15 logged CurveTool validation warnings during Classic analysis and the Python fallback. Clearing the unmodified reference can log OCIO link errors. Reopened links and rendered output were checked. Production plates, stereo renders, render-farm hosts and long-session crash rates remain untested.

## Development

The pinned [upstream Group](https://github.com/CreativeLyons/NukeSurvivalToolkit_publicRelease/blob/b6ebfa3e88fb8cd00d02bd3f5e74b83da2978d9e/NukeSurvivalToolkit/gizmos/NST_DasGrain.gizmo) is also included as a byte-identical [reference fixture](../NukeSurvivalToolkit/gizmos/NST_DasGrain.gizmo). Original tool by Fabian Holtz, with Voronoi work by Ivan Busquets. See the [toolkit license](../LICENSE).

Edit the readable sources in this directory. The generator verifies the original graph and both Blink source hashes. Regenerate descriptors in Nuke 15 after editing either kernel. Run each integration check in a fresh, empty licensed process. The checks create temporary files and reopen their own scripts. Put OpenImageIO’s `oiiotool` on PATH or set `OIIOTOOL` to its absolute path.

```sh
# Only after editing the kernels
"$NUKEXE" --safe -i -t -m 2 "$PWD/dasgrain/describe.py"

python3 dasgrain/build.py
python3 dasgrain/build.py --check
python3 dasgrain/test_response.py
python3 dasgrain/native/test_fit.py

# Build from source using the exact installed SDK on Apple silicon.
dasgrain/native/build_macos.sh /Applications/Nuke17.1v2/Nuke17.1v2.app dasgrain/native/bin
dasgrain/native/build_macos.sh /Applications/Nuke15.0v1/Nuke15.0v1.app dasgrain/native/bin
python3 dasgrain/native/install_macos.py

# Use a unique directory. The second process opens the first process's script.
work=$(mktemp -d)
export DASGRAIN_TEST_DIR="$work/saved"
"$NUKEXE" --safe -i -t -m 2 "$PWD/dasgrain/native/verify_native.py"
BDE_DASGRAIN_NATIVE_DIR="$work/empty" "$NUKEXE" --safe -i -t -m 2 "$PWD/dasgrain/native/verify_native.py"

"$NUKEXE" --safe -i -t -m 2 "$PWD/dasgrain/verify.py"
"$NUKEXE" --safe -i -t -m 2 "$PWD/dasgrain/verify_reads.py"
"$NUKEXE" --safe -i -t -m 2 "$PWD/dasgrain/bench_analysis.py"
```

Set `NUKEXE` to the executable inside the app. `BDE_DASGRAIN_NATIVE_DIR` overrides the per-user search directory for testing and must point to a trusted absolute path.

To reproduce the Analyze table, run `bench_analysis.py` in two fresh sessions for each Nuke version. Collect the three `MEASURE` values per engine and method from both sessions. Take the median of those six values in seconds and multiply by 1,000. The per-session `MEDIAN` lines are for a quick check.

For the additional Nuke 17 EXR measurement, keep the same generator, ten frames and format. Before the `cases` loop in a local copy of `bench_analysis.py`, write `src` and `plate` to separate temporary %04d.exr sequences with Nuke Write set to RGB, 16-bit half and raw. Read back both with raw enabled and first and last set to 1 and 10. Assign these Reads to `src` and `plate`. Limit the mode loop to `("Balanced", "Detailed")` and run the same two-session procedure without clearing the OS file cache. The writes finish before timing starts.

For GPU checks use a separate empty GUI profile. Run `verify.py` via `runpy.run_path(absolute_path, run_name="__main__")`. Run `benchmark.py` the same way in another empty test script. Set `DASGRAIN_BENCH_LOG` to an unused log path and `DASGRAIN_WIDTH` to 1920 or 3840.
