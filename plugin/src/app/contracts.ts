/** Data projected by the in-repository MuseWish MCP tools (not browser globals). */
export interface SidebarTrack {
  name: string;
  role: string;
  label: string;
  gain_db: number;
  pan?: number;
  instrument?: string;
  solo?: boolean;
  mute?: boolean;
  active_sections?: string[];
}

interface Note {
  beat: number;
  pitch: number;
  duration?: number;
  velocity?: number;
  lane?: string;
}
interface Chord {
  bar: number;
  beat?: number;
  duration?: number;
  midi_voicing: number[];
  symbol?: string;
}
type DrumGrid = Record<string, (boolean | number)[]>;

export interface SidebarSection {
  id: string;
  label: string;
  kind: string;
  bars: number;
  energy?: number;
  locked: boolean;
  prosody_conflict_count: number;
  lyrics_lines?: string[];
  lyric_tokens?: { text: string; prosody_ok: boolean }[];
  chords?: Chord[];
  bass_notes?: Note[];
  arp_notes?: Note[];
  melody_notes?: Note[];
  track_notes?: Record<string, Note[]>;
  has_drum_fill?: boolean;
  drum_fill_grid?: DrumGrid;
  drum_grid?: DrumGrid;
}

export interface SidebarBlueprint {
  title: string;
  wish_text?: string;
  genre_pack_id: string;
  bpm: number;
  time_sig: string;
  key_root: string;
  scale_mode: string;
  language_mode: string;
  vocal_gender: string;
  game_loop_mode?: boolean;
  total_bars: number;
  duration_seconds: number;
  sections: SidebarSection[];
  tracks_mix: SidebarTrack[];
}

interface QaGate { score: number; passed: boolean; summary?: string }
interface ProsodyConflict {
  section_label?: string;
  section_id?: string;
  text?: string;
  syllable?: string;
  hint?: string;
  reason?: string;
}
export interface ProsodyOverview {
  prosody_score?: number | null;
  passed?: boolean;
  banned_p0_count?: number;
  linter_score?: number | null;
  conflict_count?: number;
  mode?: string;
  issues?: (string | { phrase?: string; message?: string })[];
  prosody_conflicts?: ProsodyConflict[];
}
export interface SidebarProject {
  project_id: string;
  project_file_uri?: string;
  blueprint: SidebarBlueprint;
  revision: number;
  engine_mode: string;
  active_variant: string;
  has_master_wav: boolean;
  has_bundle_zip: boolean;
  prosody_overview?: ProsodyOverview;
  qa_report?: { passed: boolean; overall_score: number; gates?: Record<string, QaGate> };
}
export interface SidebarPack { id: string; name: string; default_bpm: number }
export interface SidebarSnapshot {
  active_project_id?: string | null;
  active_project?: SidebarProject | null;
  projects?: { project_id: string; title: string; bpm: number; language_mode: string; qa_score: number | null }[];
  packs?: SidebarPack[];
  studio?: { online: boolean; url?: string };
  tier?: number;
}

/** Response contracts used by this view; all tools keep their existing wire names. */
export interface SidebarToolResults {
  musewish_list_projects: SidebarSnapshot;
  musewish_get_project_detail: SidebarSnapshot;
  musewish_quick_wish: SidebarSnapshot;
  musewish_run_qa: SidebarSnapshot;
  musewish_reroll_track: SidebarSnapshot;
  musewish_toggle_section_lock: SidebarSnapshot;
  musewish_set_engine: SidebarSnapshot;
  musewish_free_vram: { evicted_model?: string };
  musewish_get_audio_snippet: { available: boolean; data_uri?: string; duration_sec: number; total_duration_sec: number };
  musewish_ensure_studio_server: { online: boolean; started?: boolean; error?: string; url?: string };
}
