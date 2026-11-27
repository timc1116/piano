# Piano Workspace for Windows

Download and extract **Piano-Windows-Team-20261127-r4.zip**. Do not use an older ZIP or run the scripts from inside the ZIP.

1. Install 64-bit CPython 3.9 for Windows.
2. Double-click **Install or Repair Piano.vbs**. The first install downloads the required Python packages.
3. Double-click **Open Piano.vbs**. Open a .piano project or import a recording.
4. To generate DuET scores, set up the separate DuET runtime and model following [the workspace guide](docs/WINDOWS_WORKSPACE.md). The model is not bundled.

If setup fails, run **Diagnose Piano.vbs** and send the report to the team. Do not include API keys in the report or repository. Online features require separately configured credentials.

This version adds concise Python source comments (30.49% of application lines) without changing app behavior. See [the coverage report](docs/COMMENT_COVERAGE.md).
