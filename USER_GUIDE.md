# AI Piano Composition Assistant — User Guide

After installation, open **Piano 钢琴工作区.vbs** in the project folder. [Windows setup, offline DuET and score export](docs/WINDOWS_WORKSPACE.md)

Last updated: November 3, 2026

[English README](README_EN.md) | [Concise Feature List](FEATURES.md) | [中文说明](README.md)

This guide is for the Windows desktop 0.6 release candidate. The normal workflow is graphical: import or open a piece, review the transcription, define what may change, edit or generate candidates, compare versions, and export MIDI or MusicXML. PowerShell is only a developer and troubleshooting fallback.

> The assistant is still under development. A candidate that passes validation and plays correctly is not automatically a better arrangement. Always compare it with the original and keep the original when the result is not musically convincing.

The source-conditioned arrangement v2 work has completed T1 M1 engineering tests and is awaiting user acceptance. Its isolated offline context/proposal/MIDI tools are documented in [the T1 contract](docs/ai-arrangement-plan/T1_CONTRACT.md); real model trials and musical acceptance remain pending. This guide describes the existing 0.6 desktop workflow.

## 1. Start the application

1. Open the project folder.
2. For the legacy workflow below, open **启动钢琴创作助手.vbs**.
3. On the home screen, either:
   - click **Open existing .piano project…**, or
   - drag one M4A, MP3, or WAV recording into **Import new material**.

You do not need to open PowerShell for normal use.

The launcher first performs an offline local installation check. It does not contact an update server, refresh an account, or load a transcription model. If the environment is missing or damaged:

1. Double-click **`诊断钢琴创作助手.vbs`** to open a bilingual local report.
2. Double-click **`安装或修复钢琴创作助手.vbs`** only when you want to repair the environment. It asks before downloading Python packages and changes only this folder's `.venv`.

Application code is updated only by manually replacing it with a complete release bundle. There is no background updater, silent download, or online version check during startup. The home screen's **Check local installation** button repeats the offline check and shows the installed application version and available transcription backends.

The Windows bundle requires official Windows x86-64 CPython 3.9. The installer verifies the version, 64-bit architecture, and CPython implementation; it never downloads Python automatically. Release entries store mutable data under `%LOCALAPPDATA%\PianoAssistant`. Legacy projects, samples, credentials, and cache are copied and hash-verified while the old copy remains untouched. Conflicting project, sample, or credential data is never overwritten.

Double-click **`卸载或清理钢琴创作助手.vbs`** to see the exact program and data locations, view uninstall instructions, clear only the rebuildable cache, or separately remove encrypted ChatGPT credentials. Every destructive choice requires explicit confirmation. The tool never removes projects or imported recordings and deliberately has no “delete all user data” action. Removing the release folder preserves `%LOCALAPPDATA%\PianoAssistant` by default.

Use **Language / 语言** in the upper-right corner to switch between English and Chinese. The application remembers the choice locally. Switching languages does not change the project, selection, playback state, draft edits, user-written comments, or existing candidate explanations. Windows controls the language of native file dialogs.

## 2. Import a new recording

The desktop import workflow supports M4A, MP3, and WAV recordings.

1. Drag one recording into the drop area, or click **Choose recording…**.
2. Choose an available transcription backend:
   - **Basic Pitch**, or
   - **Transkun**.
3. Accept the suggested `.piano` destination or click **Choose save location…**.
4. Click **Start transcription and create project**.
5. Wait for the project to open automatically.

Transcription runs in the background and the window remains responsive. Click **Cancel** to stop it. A failed or canceled import removes its temporary build directory and does not leave a half-created project.

The original recording remains read-only. Import does not call ChatGPT, upload the recording, or publish it. The transcription must still be checked against the original recording.

MID and MIDI files can be registered locally, but this build does not create a desktop project from them. The start button is disabled and the limitation is shown explicitly.

## 3. Understand the project window

A `.piano` file stores the project history and links the original recording, symbolic notes, permissions, annotations, review state, and generated candidates.

The main areas are:

- **Version selector** — view the working version, history, or generated candidates.
- **Player** — choose a time range and play the original recording or piano MIDI.
- **Piano roll** — inspect, select, and draft note edits.
- **Note details** — inspect exact note values and saved roles.
- **Issue markers** — record wrong notes, missing notes, or uncertain passages.
- **Edit range & locks** — define what may be changed.
- **Note correction** — add, update, or delete notes precisely.
- **Confirm voice roles** — confirm melody, bass, inner voice, or unknown.
- **Beat & meter** — detect, preview, and save a beat grid; stage uniform 6/8 timing repairs.
- **AI generation** — request and compare three validated candidates.

Click **Refresh** before editing when you have been viewing a historical version or candidate.

## 4. Select notes and passages

| Goal | Action |
|---|---|
| Select one note | Click its note bar. Selected notes are orange. |
| Select a passage | Drag a rectangle in the piano roll. You may start in empty space. |
| Inspect overlapping notes | Zoom in, then click repeatedly at the same position to cycle through them. |
| Zoom | Use **Zoom in / Zoom out** or the mouse wheel. |
| Move the view | Use the left and right arrow buttons. |
| Show the whole piece | Click **Fit piece**. This changes only the display. |
| Select the full playback range | Click **Full piece** in the player. |
| Enter an exact range | Enter seconds in **From / To**, then click **Show notes**. |
| Inspect exact values | Open **Note details** and click a row. |

Selecting a passage does **not** give the AI permission to edit it. Save an editing range first.

## 5. Play and compare

1. Set **From / To**, or box-select a passage.
2. Click **Original audio** to hear the corresponding recording.
3. Click **Piano MIDI** to hear the currently viewed version.
4. Click **Stop** to end playback.

Enable **Loop selection** before playing to repeat the passage. Changing the range or version stops the old loop.

To compare a candidate:

1. Select the candidate in the version selector.
2. Click **A: Baseline** to hear the version from which it was generated.
3. Click **B: Candidate** to hear the candidate over the same range.

Playback is an audition aid, not proof of timing accuracy or musical quality.

## 6. Mark wrong, missing, or uncertain notes

1. Click **Refresh**.
2. Select a note or passage. For a missing note, select the empty time area.
3. Enter a description under **Mark issue**.
4. Click **Save issue**.

Saving a marker does not change any note. Select a marker from the list to **Mark resolved**, **Reopen issue**, or **Delete issue**. These actions create a new project version; deletion does not erase the marker from older history. If a marker says it needs relocation after the music changes, select the new location and save a new marker before managing its status.

## 7. Define the editing range and locks

Open **Edit range & locks** after returning to the working version.

### Choose a range mode

1. Set **From / To** and click **Show notes**.
2. Choose a mode.
3. Click **Save range**.

| Mode | Meaning |
|---|---|
| **Strict** | Only the selected time range may change. Recommended for normal use. |
| **Adjacent** | A wider explicitly entered range may change, while the selected passage remains the focus. |
| **Free** | The full piece may change. Existing locks still apply. |

A note that crosses the range boundary is protected. Expand the range to include the note's complete start and end before editing it.

### Lock and unlock

- Select one note and click **Lock note** or **Unlock note**.
- Set a time range and click **Lock region**.
- Use **Clear region locks** to remove all range locks created in the current layer.

Removing a note lock does not remove a range lock or an older voice constraint.

## 8. Edit notes with a draft

All direct edits first enter an in-memory draft. They do not create a project version until you click **Save all edits**.

### Piano-roll editing

- Drag a note vertically to change pitch by semitones.
- Drag it horizontally to change its start while preserving duration.
- Drag its bar in the **Velocity** area to change velocity. A click without a drag does not change it.
- Right-click a note or velocity bar to enter pitch, start, end, and velocity precisely.

### Note correction

Open **Note correction** after saving an editing range.

- To update a note, select one note, change the fields, enter a reason, and click **Stage edit**.
- To add a missing note, enter pitch, start, end, velocity, and a reason, then click **Stage new note**.
- To delete a note, select it, enter a reason, and click **Stage deletion**.

Useful MIDI pitches: **C4=60, D4=62, E4=64, F4=65, G4=67, A4=69, B4=71, C5=72**.

You may make several edits and audition the draft before saving. Repeated changes to one note are merged into its final value. Returning a note to its original state, or adding and then deleting a new note, does not create a meaningless revision.

- Click **Save all edits** to create one atomic correction version.
- Click **Discard edits** to return to the saved working version.

If saving fails, the draft remains available. Switching versions, refreshing, restoring, exporting, changing protection, saving markers, starting AI generation, or closing the window asks whether to save, discard, or cancel.

This build does not support dragging note edges, batch dragging, freehand snapping, or drawing notes directly on the piano roll. The separate 6/8 timing repair described below can stage grid-based onset corrections.

## 9. Confirm voice roles

Use this when melody-aware analysis says that the melodic line is uncertain.

1. Compare **Original audio** and **Piano MIDI**.
2. Click one note or box-select only the notes whose role you genuinely know.
3. Open **Confirm voice roles**.
4. Confirm them as **Melody**, **Bass**, **Inner voice**, or **Unknown**.

Role confirmation creates a separate project version but does not change pitches, timing, the editing range, locks, or MIDI. The saved role appears in **Note details**.

Do not label an entire upper line merely because it contains the highest notes. If uncertain, label fewer notes or leave them unknown.

## 10. Detect and confirm beat and meter

1. Open **Beat & meter**.
2. Click **Detect beat & meter**. Detection runs locally and does not change notes.
3. Select a candidate and click **Preview accents**. A higher click marks the proposed first beat; lower clicks mark the other beats.
4. Compare candidates over a long enough passage. If the accents drift away from the musical pulse, try another candidate.
5. Correct BPM, beat origin, numerator, denominator, or pickup when needed.
6. Click **Save my confirmed grid** only after the pulse sounds correct.

Saving the grid stores meter, tempo or tempo changes, downbeat position, and pickup. It does not move, add, delete, or quantize notes.

Meter labels can remain ambiguous from audio alone. For example, 3/4 and 3/8 may describe the same accent pattern at different beat units. Listening and explicit confirmation remain authoritative.

## 11. Auto-repair hesitation

The current repair is deliberately narrow. It requires:

- a saved beat grid,
- a saved editing range, and
- user-confirmed melody notes.

In **Beat & meter**, click **Auto-repair hesitation**. When the whole piece has one confirmed constant 6/8 grid, the repair aligns complete chord/onset groups rather than moving melody notes alone. Attacks within 90 ms share one exact node. For the current piece, unconfirmed accompaniment is restricted to eighth-note on-beats. Melody retains the previously accepted ensemble timing; only a short repeated-note hesitation that would collide after correction shortens the earlier note and keeps the later attack. Explicit syncopation should be locked or confirmed separately, and meter or tempo changes require separate grid segments.

Repairs enter the unsaved draft:

1. Click **Before repair** and **After repair** over the same range.
2. If the result sounds more natural, click **Save all edits**.
3. If the rhythm or emotion is worse, click **Discard edits**. The project remains unchanged.

A detected item is a review candidate, not a claim that the performance is wrong.

## 12. Set the review state

Open **Whole-piece review** on the working version and enter the reviewer's name.

- **Confirm full review** — use only after checking the entire version against the original recording.
- **Skip for now; keep unreviewed** — continue without claiming a complete review.
- **Mark for review again** — request another full check.

These controls save review status only. Later note edits invalidate an older reviewed state.

## 13. Generate and compare AI candidates

### Prepare the request

1. Click **Refresh**.
2. Select the passage and save a Strict, Adjacent, or Free editing range.
3. Lock every note or passage that must remain unchanged.
4. Confirm melody roles when the line is otherwise ambiguous.
5. Save a beat grid before making meter-dependent rhythmic requests.

### Generate in the desktop window

1. Open **AI generation**.
2. Describe the musical goal and what must be preserved.
3. If required on your computer, enter an HTTP proxy such as `http://127.0.0.1:7890`. Leave it blank for a direct connection.
4. Click **Generate 3 candidates**.
5. After validation, select each new candidate, read **Candidate changes**, and compare A/B.

Click **Melody flow & accompaniment** to insert a melody-focused intent template. The template button itself does not call a model or clear a note draft. You may edit the intent before generating.

Generation sends symbolic notes, analysis, permissions, and the written intent through the configured ChatGPT-plan connection. It does not upload the original recording. Candidates remain separate versions and are never adopted automatically.

Click **Cancel** to stop. While a request is active, do not modify the project. Existing versions remain available for viewing and playback. A partial result may contain fewer than three usable candidates; insufficient evidence may legitimately produce no candidate.

Current automatic voice separation and musical judgment are limited. A long gap, leap, semitone, syncopation, tension note, or rubato is not automatically an error. Keep the original when the candidate does not sound better.

## 14. Save, restore, and export

| Goal | Action |
|---|---|
| Save work | Use the save button for the specific edit, marker, range, lock, role, grid, or review action. There is no separate Ctrl+S step. |
| Continue later | Close the window and reopen the same `.piano` file. |
| View history | Choose a version from the version selector. Viewing history does not change the working version. |
| Restore history | Select a historical version, click **Restore version**, and confirm. |
| Return to the working version | Click **Refresh**. |
| Export MIDI | Select a version, click **Export version**, and choose a folder that does not already exist. |
| Export MusicXML | Select a version, click **Export MusicXML**, and choose a new `.musicxml` file. Export requires a confirmed time grid, confirmed hands, exact notation-grid timing, explicitly confirmed notation voices for overlapping same-hand lines, and no CC64. Cross-bar ties and confirmed tempo/meter changes are supported. |
| Back up the whole project | Close the window, then copy the `.piano` file. |

An ordinary export folder contains `version.mid` and `piece.json`. MusicXML is a separate, roundtrip-verified notation export; it does not replace the authoritative performance seconds, and successful export does not certify engraving, hand layout, or playability. A generated candidate cannot be adopted through **Restore version**. Select it and use **Adopt whole candidate**, or select complete dependency groups and click **Commit group decisions atomically**. Selected groups are accepted and unselected groups are explicitly rejected in one final decision. A proper subset creates a `group-adoption-*` working version; rejecting every group leaves the working version unchanged. The app revalidates the candidate parent, revision, source, every dependency group, range, locks, routing, and MIDI. Candidate, parent, feedback, and history remain preserved.

After A/B listening, choose a verdict, enter a concrete comment, keep the relevant time selection, and click **Save feedback**. **Prepare next batch** turns the latest saved feedback into editable creative intent without going online. If you later click Generate, the app asks for fresh consent for that request; previous call permission is not reused and the original recording is not sent.

## 15. Privacy and local files

In an open project, use the **ChatGPT account** tab to refresh account status, sign in, reauthorize, sign out, or check the model catalog. These actions run in the background and do not read project notes or discard an unsaved note draft. Checking models reads the catalog only; it does not call a model or send a piece or test prompt.

Use **Analysis & report** to view a readable summary separated into computed results, candidate interpretations, unknowns/uncertainty, and human confirmations, plus the complete raw evidence report. When a note draft is unsaved, the page explicitly remains bound to the saved baseline.

- Recordings and `.piano` projects remain local unless you explicitly authorize another action.
- Imported samples are registered under the Git-ignored `work/user-samples` directory.
- Normal Git commits do not include `work/`.
- ChatGPT credentials are encrypted for the current Windows user and stored under the Git-ignored `work/.chatgpt-auth` directory.
- Never commit or share the `work/` directory, credentials, private recordings, project databases, or raw model-call archives.
- A local-sample permission does not automatically authorize model transfer or public distribution.

## 16. Troubleshooting

| Problem | What to do |
|---|---|
| A historical version cannot be edited | Click **Refresh**. Restore the old version first only if you truly want to continue from it. |
| The application asks for an editing range | Open **Edit range & locks**, define the range, and click **Save range**. |
| A note is outside the allowed range | Expand the range to cover the note's complete original and edited span. |
| A note is locked | Check note locks, range locks, and older voice constraints. Free mode does not bypass locks. |
| Same-pitch notes overlap | Adjust their start or end times so the same pitch does not overlap. |
| A note is too short | Increase the difference between end and start. |
| An output folder already exists | Choose a new folder name. Do not delete an older result merely to reuse its name. |
| No sound | Check Windows mute and output-device settings, then read any **Playback unavailable** message. |
| The window reports `init.tcl` or closes unexpectedly | Close old instances and restart. Reopen the same `.piano` file and inspect saved versions before regenerating. |
| Generation reports a network error | Check the proxy application, or clear the proxy field when using a direct connection. |
| Startup says the installation needs repair | Run **Diagnose Piano Assistant**, then explicitly run **Install or Repair Piano Assistant**. Startup itself never downloads or updates files. |
| You want to check for an application update | Obtain a complete release bundle from the maintainer. This build intentionally has no automatic online update check. |
| Beat or meter detection is uncertain | Preview several candidates over a longer passage and save none until the accents remain musically aligned. |
| Hesitation repair finds nothing | Confirm the melody, save the beat grid and editing range, and remember that broad rubato or phrase breathing is intentionally excluded. |

## 17. Features not yet available in the desktop workflow

- Dragging note edges to change duration.
- Batch note dragging, freehand snapping, or unrestricted quantization outside the confirmed uniform-6/8 repair.
- Drawing notes directly on the piano roll.
- A dedicated feedback-and-regenerate workflow.
- Built-in staff viewing, publication-grade engraving, fingering, or pedal notation. N1-B exports standard MusicXML with ties, confirmed polyphonic voices, and confirmed tempo/meter changes; MuseScore is developer QA only and is not bundled or required.

## Appendix A — Developer and troubleshooting commands

From the project folder:

```powershell
# Open the desktop application
.\.venv\Scripts\python.exe -m piano_assistant review-ui

# Analyze an audio file locally
.\.venv\Scripts\python.exe -m piano_assistant analyze 'C:\path\to\recording.m4a' --backend basic-pitch --out 'work\analysis-1'

# Open a project directly
.\.venv\Scripts\python.exe -m piano_assistant review-ui 'C:\path\to\piece.piano'

# Inspect ChatGPT-plan login status
.\.venv\Scripts\python.exe -m piano_assistant chatgpt status

# Login or list available models when required
.\.venv\Scripts\python.exe -m piano_assistant chatgpt login --proxy 'http://127.0.0.1:7890'
.\.venv\Scripts\python.exe -m piano_assistant chatgpt models --proxy 'http://127.0.0.1:7890'
```

Use a new output directory for every analysis. A failed analysis preserves `status.json` for diagnosis. The analysis command does not itself call a paid model or upload the source recording.

Advanced JSON-file commands include `estimate-grid`, `confirm-grid`, `estimate-voices`, `annotate`, `constrain`, `protect`, `correct`, `revise`, and `compare`. Their formats are documented in:

- [Time-grid contract](docs/TIME_GRID_CONTRACT.md)
- [Voice and hand annotation contract](docs/ANNOTATION_CONTRACT.md)
- [Melody and bass constraint contract](docs/CONSTRAINT_CONTRACT.md)
- [Editing range and lock contract](docs/v0.6/PROTECTION_CONTRACT.md)
- [Correction checkpoint](docs/v0.6/STAGE3_CHECKPOINT.md)

File-based commands do not automatically write back into an open `.piano` project. Prefer the desktop workflow for routine editing.
