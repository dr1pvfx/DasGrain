"""Included only by build.py --portable, inside the Analyze button."""

import nuke


def native_factory():
    import base64
    import hashlib
    import os
    import platform
    import sys
    import tempfile
    import zlib
    from pathlib import Path

    if sys.platform != "darwin" or platform.machine() != "arm64":
        return None

    if "BDE_DASGRAIN_NATIVE_DIR" in os.environ:
        return installed_factory()  # noqa: F821 - defined by the Group builder

    version = nuke.NUKE_VERSION_STRING
    name = "BDEGrainAnalyze3_" + version.replace(".", "_")
    # Nuke retains the registered Op after removing the temporary file.
    if name in nuke.plugins(nuke.REGISTERED):
        return getattr(nuke.nodes, name)
    installed = installed_factory()  # noqa: F821 - defined by the Group builder
    if installed or not nuke.GUI:
        return installed

    libraries = {}  # BUILD_LIBRARIES
    if version not in libraries:
        return None
    size, digest, data = libraries[version]
    # Remember a decline for this library only, until Nuke quits.
    declined = "_bde_dasgrain_declined_" + digest
    if getattr(nuke, declined, False):
        return None
    if not nuke.ask(
        "BDE DasGrain • Portable Analyze\n\n"
        f"Load the C++ analyzer bundled with this Group for Nuke {version}?\n"
        "It executes native code from a temporary file for this session. "
        "Only choose Yes if you trust the source of this comp.\n\n"
        "Choose No to analyze with Python."
    ):
        setattr(nuke, declined, True)
        return None

    try:
        # This checks for damaged data. An editable script cannot prove who
        # supplied it, so loading still requires the artist's trust decision.
        unpack = zlib.decompressobj()
        binary = unpack.decompress(base64.b64decode(data, validate=True), size + 1)
        if (
            not unpack.eof
            or unpack.unused_data
            or len(binary) != size
            or hashlib.sha256(binary).hexdigest() != digest
        ):
            raise ValueError("Bundled analyzer failed its integrity check.")
        with tempfile.TemporaryDirectory(prefix="BDE-DasGrain-") as directory:
            path = Path(directory) / (name + ".dylib")
            with path.open("xb") as output:
                output.write(binary)
            nuke.load(str(path))
        if name not in nuke.plugins(nuke.REGISTERED):
            raise RuntimeError("The bundled analyzer did not register.")
    except (OSError, RuntimeError, ValueError, zlib.error) as error:
        setattr(nuke, declined, True)
        nuke.tprint(f"DasGrain • Bundled analyzer unavailable. {error}")
        return None
    return getattr(nuke.nodes, name)
