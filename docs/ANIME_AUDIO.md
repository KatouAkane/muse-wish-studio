# Offline anime audio (G16)

From the source checkout, with explicit user-owned local input and output directories:

    python3 -B studio_cli.py ingest-audio reference.wav --input-root ./media --out-dir ../render/timing
    python3 -B studio_cli.py mix-dialogue score.wav --dialogue iris=iris.wav --dialogue twin=twin.wav --input-root ./media --out-dir ../render/dialogue

The output parent must already exist. The result folder must be new and outside the
repository and installed plugin directories. Inputs are strictly relative
PCM WAV (16/24/32 bit, mono or stereo, 16–48 kHz). All aligned mix stems must
match the BGM sample clock and begin at sample zero, with intentional pre-roll
silence included. Shorter stems are silent at the end. The per-file limit is 10
million sample frames, and the combined decoded input limit is 24 million samples.
No media is sent to another service.

## Flow handoff

- **Timing** emits only v1.0 `anime_timing_grid.json`. The beat estimator
  measures regular pulses, not score notation or downbeat. It rejects silence
  and ambiguous evidence, and it may select a metrical half/double interpretation
  on real music. Recommended cuts combine structural energy changes and every
  fourth observed beat; four beats here is not an inferred time signature.
  Section labels are energy cues, not semantic song-form recognition.
- **Dialogue** emits v1.0 `dialogue_mix_manifest.json`, `mixed_master.wav`
  (stereo PCM16 at the original BGM rate), and valid empty ASS/VTT sidecars
  because G16 has no authored transcript or timed text. No words are invented.
  The manifest is written last. Frames are half-open on the source sample clock;
  a final partial frame is retained. Each role's track is independent and uses
  only `closed`, `half_a_e`, and `open_a_o`; these are amplitude-based
  acting cues, not language-aware visemes.
- The BGM ducking control is linked stereo, smoothly interpolated, with 6–9 dB
  plateau attenuation (default 7.5 dB). The program meter is based on
  [ITU-R BS.1770-5](https://www.itu.int/rec/R-REC-BS.1770-5-202311-I/en).
  The published quantized master must measure −14 ±1 LUFS and ≤ −1.0 dBTP on
  the offline meter, or the mix is rejected. This is not broadcast meter certification.

G16 tests use code-generated fixture audio and run in Dot Gate. Windows native
handle behavior, real recordings, independent calibrated meter results, and
native listening are separate checks; do not infer them from Ubuntu CI.


## G21: scripted bilingual scene and editable audio tracks

Run the new command from the source checkout. Keep the original
`mix-dialogue` for already aligned stems and its G16 behavior.

    python3 -B studio_cli.py mix-dialogue-scripted score.wav \
      --timing-grid anime_timing_grid.json --script scene.json \
      --input-root ./media --out-dir ../render/scripted-scene --edit-stems

The local v1.0 scene script has these fields (only visible_cast is optional):

    {
      "schema_version": "1.0",
      "visible_cast": ["iris", "twin"],
      "bar_frames_24fps": [0, 48],
      "breath_frames_24fps": [8, 28],
      "lines": [
        {
          "line_id": "line_1", "character_id": "iris", "wav": "iris_01.wav",
          "earliest_frame_24fps": 8, "latest_frame_24fps": 20,
          "ja": "これは合成テストです。", "zh": "这是合成测试。"
        }
      ]
    }

C must match the actual BGM duration and 24 fps grid. Each WAV clip shares the
BGM sample rate. Use trimmed clips with their desired edges, authored speech
slots and explicit bar/breath anchors; beat positions do not infer bar meter,
human breathing or phonemes. In authored order the planner uses the earliest
feasible explicit anchor, or the first feasible sample in the declared start
window. It preserves the full clip and requires at least 180 ms between
end-exclusive sample windows. If that is impossible it publishes nothing.
Episodes with many clips should be prepared in bounded scenes, not one giant
array. Role mouth tracks remain energy-based and are computed from each role
alone; eye acting is the renderer's responsibility. Optional visible_cast
names every visible character (1–8 case-distinct IDs); every cue speaker must
be listed. A cast member that never speaks still receives a full-length closed
mouth track. With visible_cast an empty lines array gives a score-only scene
with valid empty subtitles and closed mouths. The original no-cast script
still obtains its roster from the speaking cues.

The existing Wire D manifest remains exact v1.0, including its original
relative master/ASS/VTT names. Scripted output fills those subtitle files with
one Japanese and one Chinese line per cue. Times come from the same sample
windows; ASS uses centiseconds and WebVTT milliseconds, with outward rounding
to retain both cue edges. ASS uses bottom-center title-safe margins. Authors
should split over-wide lines; use a local renderer font with both CJK
repertoires. ASS braces and reverse slashes are written as literal fullwidth
forms, and WebVTT text is escaped. `dialogue_timeline.json` records just
the selected sample windows, role IDs, timing, anchor provenance and the
SHA-256 of both authoring JSON inputs.

With `--edit-stems`, the optional `dialogue_stems_manifest.json` binds
`A1_BGM_Ducked.wav` and `A2_Dialogue.wav` by SHA-256 and records the
exact master and Wire D hashes. Both stems are stereo PCM16 at the same
sample rate, sample count and zero origin as the master. They are
`pre_master` editable buses, not a byte-exact recombination of the
post-master, loudness-calibrated delivery WAV. The master is independently
checked by the same G16 loudness/true-peak gate. No field is added to Wire C/D.
