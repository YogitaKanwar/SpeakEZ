export type PracticeMode = "drill_5" | "focus_15" | "full_30";

export interface ScoreResponse {
  session_id: string;
  answer_id: string;
  mode: PracticeMode;
  question_text: string;
  target_skill: string;
  difficulty: number;
  duration_sec: number;
  transcript: string;
  words: { word: string; start: number; end: number }[];
  filler_events: { word: string; start: number; end: number }[];
  pause_events: { start: number; end: number }[];
  audio_features: {
    wpm: number;
    speech_ratio: number;
    pause_ratio: number;
    avg_pause_sec: number;
    pitch_mean: number;
    pitch_std: number;
    energy_std: number;
    jitter: number;
    shimmer: number;
    filler_rate: number;
    repetition_rate: number;
  };
  webcam: {
    enabled: boolean;
    gaze_ratio: number | null;
    head_pose_var: number | null;
    posture_score: number | null;
    away_events: { start: number; end: number }[] | null;
    slouch_events: { start: number; end: number }[] | null;
  };
  scores: {
    fluency: number | null;
    prosody: number | null;
    disfluency: number | null;
    relevance: number | null;
    structure: number | null;
    delivery_overall: number | null;
    eye_contact: number | null;
    posture: number | null;
    vocal_assertiveness: number | null;
    vocal_energy: number | null;
  };
  explanations: {
    feature: string;
    direction: "up" | "down";
    impact: number;
    text: string;
    timestamp: number | null;
  }[];
  flags: string[];
  adaptive: {
    skill_ratings: Record<string, number>;
    next_skill: string;
    next_difficulty: number;
    next_question_type: string;
  };
  simulated: boolean;
  relevance_basis?: "topic_match" | "rubric";
  content_feedback?: ContentFeedback | null;
}

export type ContentFeedback = {
  source: string;
  prep: { name: string; present: boolean; evidence: string }[];
  star: { name: string; present: boolean; evidence: string }[];
  score: number | null;
  reasons: string[];
  relevance_rubric_score?: number | null;
  relevance_rubric_reason?: string | null;
};
