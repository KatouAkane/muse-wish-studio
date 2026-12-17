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
