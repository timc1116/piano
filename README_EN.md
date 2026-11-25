# Muse — Piano Studio

**English** | [中文](README.md)

Muse is a local-first Windows desktop application for transcribing, reviewing, editing, comparing, and exporting piano ideas. It preserves source material, uncertainty, edit permissions, and project history so that generated changes remain inspectable and reversible.

Current package: **0.6.0rc1 (release candidate)**

- [Concise feature list](FEATURES.md)
- [English user guide](USER_GUIDE.md)
- [Current v0.6 status](docs/v0.6/STATUS.md)
- [AI arrangement v2 T1 contract and status](docs/ai-arrangement-plan/T1_CONTRACT.md)

## Quick start on Windows

1. Double-click **`启动钢琴创作助手.vbs`**.
2. Open an existing `.piano` project, or import one M4A, MP3, or WAV recording.
3. Choose an available transcription backend and create the project.
4. Review the transcription, save the allowed edit range, and correct notes before generating or adopting candidates.
5. Compare the original and edited versions, then export MIDI or eligible MusicXML.

If the local environment is missing or damaged, run **`诊断钢琴创作助手.vbs`** first. Run **`安装或修复钢琴创作助手.vbs`** only when you intend to install or repair dependencies.

## What the project supports

The desktop workflow includes audio-to-MIDI transcription, source-preserving `.piano` projects, piano-roll editing, issue tracking, range and note locks, beat/meter confirmation, version history, A/B playback, optional ChatGPT-backed piano-edit candidates, strict candidate adoption, MIDI export, and notation-safe MusicXML export. A separate rule-based climax prototype can add independent instrument tracks while retaining the original piano.

The project workspace uses one consistent dark theme, with all arrangement, editing, review, and analysis areas reachable from the persistent left sidebar.

The application interface is English-only. Existing project data, authored notes and comments, and model-generated text are shown verbatim. Typography uses 14 px general controls and table rows, 13 px sidebar links, 16–18 px panel headings, and 12–13 px Consolas numerics for time and level values.

See [FEATURES.md](FEATURES.md) for the exact current scope and limitations.

## Privacy and network use

Ordinary startup, local project editing, playback, and export do not upload recordings. Transcription models run locally. The optional ChatGPT candidate workflow sends the documented symbolic request only after an explicit generation action and per-request consent; the original recording remains local. Local credentials, user projects, recordings, model environments, caches, and generated work directories are excluded from Git.

## Development

The main package is `piano_assistant`. Developer and troubleshooting commands are documented in the [User Guide](USER_GUIDE.md#appendix-a--developer-and-troubleshooting-commands). The full test suite can be run with:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The source-conditioned arrangement v2 effort is staged. T1 now provides an isolated, tested M1 context/proposal/MIDI roundtrip with source protection and is awaiting user acceptance. Its evidence is mock engineering data; T2 model trials and later music-quality stages have not started.
