# Piano Workspace for Windows

## Portable team build (r6c, noncommercial use)

Download the [r6c release](https://github.com/timc1116/piano/releases/tag/piano-team-windows-r6c-nc). Extract the complete **Piano-Team-Windows-x64-r6c-NC.zip** and double-click
**Open Piano.vbs**. The ZIP includes its own Windows x64 Python runtimes,
Qt, Basic Pitch with ONNX, FFmpeg, DuET model and Verovio/resvg renderer.
The local import, transcription, score preview and MusicXML export workflow
uses no account. Attribution and the model terms are in **Third Party/NOTICES.txt**.
Clean-machine desktop acceptance is pending.

## Developer setup from source

The steps below are for developers, not for users of the r6c portable ZIP.

1. Install 64-bit CPython 3.9 for Windows.
2. Double-click **Install or Repair Piano.vbs**. The first install downloads the required Python packages.
3. Double-click **Open Piano.vbs**. Open a .piano project or import a recording.
4. To generate DuET scores, set up the separate DuET runtime and model following [the workspace guide](docs/WINDOWS_WORKSPACE.md). The model is not bundled.

If setup fails, run **Diagnose Piano.vbs** and send the report to the team. Do not include API keys in the report or repository. Online features require separately configured credentials.

This version adds concise Python source comments (30.46% of application lines) without changing app behavior. See [the coverage report](docs/COMMENT_COVERAGE.md).

Score preview and MusicXML export work without MuseScore after you run the installer. MuseScore 3 is optional and still required for score audio and aligned-score MIDI conversion. DuET model inference still requires the separate model setup noted above.
