# Third-Party & Clean-Room Asset Notices

The MuseWish Studio application, backend, and plugin source code are licensed under the **PolyForm Noncommercial License 1.0.0** (see [LICENSE](./LICENSE)).

All external runtime libraries, optional Phase 2 model integrations, and bundled acoustic/genre assets strictly exclude GPL/AGPL/CC-BY-NC infectious dependencies:

1. **Genre Packs (`packs/*.musepack.json`)**: Clean-room declarative arrangement schemas authored under permissive `MIT` data terms so user-created musical compositions and exported audio remain unencumbered.
2. **Acoustic Sample Bank (`assets/` / verified CC0 recordings)**: 57 public-domain `CC0-1.0` instrument recordings verified by SHA-256 digest during `scripts/build_cc0_sample_bank.py --verify`.
3. **Python & Node.js Runtime Dependencies**: Permissively licensed (`MIT` / `BSD-3-Clause` / `Apache-2.0`) packages including `FastAPI`, `Uvicorn`, `NumPy`, `SciPy`, `soundfile`, `pypinyin`, `httpx`, `@modelcontextprotocol/sdk`, `@modelcontextprotocol/ext-apps`, `zod`, `esbuild`, and `typescript`.
4. **Optional Phase 2 Local GPU Model Adapters (`:8019`)**: Clean-room REST adapters supporting permissively licensed weights only (`ACE-Step 1.5`, `OpenVoice V2`, `CosyVoice 2`, `Demucs v4`, `BasicPitch` — `MIT` / `Apache-2.0`).
5. **Optional Colab engine [magenta/magenta-realtime](https://github.com/magenta/magenta-realtime)** uses Apache-2.0 code and [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) weights. Neither is bundled. The weights have no NonCommercial restriction. When sharing weights or adaptations, credit the creators as specified in the model card, retain supplied notices, link the source and license, and indicate changes. Consult the relevant model card for terms of use.
6. **Optional Colab engine YuE2-3B** uses `Apache-2.0` code and weights for full-song vocal/guitar flat-master synthesis on external Colab `L4`/`A100` runtimes. Neither code nor weights are bundled; retain upstream Apache-2.0 notices when deploying externally.
