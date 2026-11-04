# Feature List

[English README](README_EN.md) | [User Guide](USER_GUIDE.md) | [中文说明](README.md)

Piano Assistant is a local-first Windows desktop tool for turning piano recordings into reviewable, editable music projects. The current package version is **0.6.0rc1**.

## Available now

- Import M4A, MP3, and WAV recordings from the desktop application.
- Transcribe piano audio with Basic Pitch or an optional isolated Transkun installation.
- Open local `.piano` projects with preserved source assets and version history.
- Review notes in a piano roll with zoom, passage selection, issue markers, and A/B playback.
- Add, delete, move, resize, and change the velocity of notes through a draft-before-save workflow.
- Define editable ranges and protect notes or passages with persistent locks.
- Confirm melody, bass, inner-voice roles, hands, beat grids, tempo, and meter without silently guessing unknown data.
- Generate three source-bound piano-edit candidates through the optional ChatGPT plan connection, then compare, comment on, adopt, or reject complete dependency groups.
- Export saved versions as MIDI and eligible notation-safe versions as MusicXML.
- Restore historical versions without deleting later history.
- Use bilingual Chinese and English desktop interfaces, diagnostics, and guides.
- Run local climax-arrangement experiments that keep the original piano and add separate instrumental tracks for audition.

## Current limits

- Transcriptions and generated arrangements still require human listening and correction.
- MIDI files can be registered by the home screen, but direct desktop project creation from MIDI is not yet available.
- The climax-arrangement path is a local rule-based prototype; it is not a validated general AI arranger.
- The older piano-candidate path can call a model when the user explicitly starts generation and authorizes that request.
- The source-conditioned arrangement plan has completed **T1 M1 engineering roundtrip tests**, awaiting user acceptance: structured context, one-track proposal validation, source-preserving MIDI output and readback. This is an isolated offline tool; real model trials and musical acceptance remain pending. See [T1 contract](docs/ai-arrangement-plan/T1_CONTRACT.md).
- MusicXML export is deliberately strict and does not provide publication-grade engraving, built-in staff viewing, or automatic fingering.
- Musical quality, cross-work generalization, and clean-Windows acceptance remain separate human validation tasks.

For step-by-step instructions, see the [English User Guide](USER_GUIDE.md).
