"""Contract-shaped deterministic sample output; no trained models are loaded."""

from schemas import ScoreRequest, ScoreResponse

_WORDS = [
    ("Hi,", 0.20, 0.48),
    ("I'm", 0.50, 0.72),
    ("Maya", 0.74, 1.10),
    ("Chen,", 1.12, 1.48),
    ("a", 1.62, 1.73),
    ("product", 1.75, 2.13),
    ("designer", 2.15, 2.67),
    ("with", 2.84, 3.04),
    ("four", 3.06, 3.35),
    ("years", 3.37, 3.72),
    ("of", 3.74, 3.84),
    ("experience", 3.86, 4.55),
    ("building", 4.72, 5.18),
    ("simple,", 5.20, 5.64),
    ("useful", 5.66, 6.10),
    ("tools.", 6.12, 6.55),
    ("I", 8.00, 8.13),
    ("started", 8.15, 8.58),
    ("my", 8.60, 8.77),
    ("career", 8.79, 9.23),
    ("in", 9.25, 9.38),
    ("customer", 9.40, 9.94),
    ("research,", 9.96, 10.52),
    ("Um,", 10.68, 10.90),
    ("I", 10.92, 11.02),
    ("enjoy", 11.04, 11.44),
    ("understanding", 11.46, 12.22),
    ("what", 12.24, 12.50),
    ("people", 12.52, 12.91),
    ("need", 12.93, 13.26),
    ("before", 13.28, 13.66),
    ("designing", 13.68, 14.24),
    ("a", 14.26, 14.36),
    ("solution.", 14.38, 15.03),
    ("Um,", 15.30, 15.62),
    ("in", 15.84, 15.96),
    ("my", 15.98, 16.15),
    ("current", 16.17, 16.61),
    ("role,", 16.63, 16.96),
    ("I", 17.12, 17.23),
    ("led", 17.25, 17.55),
    ("a", 17.57, 17.68),
    ("redesign", 17.70, 18.27),
    ("that", 18.29, 18.54),
    ("reduced", 18.56, 19.04),
    ("onboarding", 19.06, 19.70),
    ("time", 19.72, 20.05),
    ("by", 20.07, 20.24),
    ("twenty", 20.26, 20.65),
    ("percent.", 20.67, 21.20),
    ("I", 21.48, 21.60),
    ("work", 21.62, 22.00),
    ("well", 22.02, 22.32),
    ("with", 22.34, 22.56),
    ("engineers", 22.58, 23.16),
    ("and", 23.18, 23.38),
    ("enjoy", 23.40, 23.79),
    ("turning", 23.81, 24.22),
    ("complex", 24.24, 24.73),
    ("problems", 24.75, 25.25),
    ("into", 25.27, 25.55),
    ("clear", 25.57, 25.92),
    ("experiences.", 25.94, 26.75),
    ("I'm", 27.02, 27.24),
    ("now", 27.26, 27.55),
    ("looking", 27.57, 27.98),
    ("for", 28.00, 28.18),
    ("a", 28.20, 28.31),
    ("team", 28.33, 28.70),
    ("where", 28.72, 29.08),
    ("I", 29.10, 29.20),
    ("can", 29.22, 29.46),
    ("help", 29.48, 29.78),
    ("shape", 29.80, 30.15),
    ("a", 30.17, 30.27),
    ("thoughtful", 30.29, 30.87),
    ("product.", 30.89, 31.55),
]

_TRANSCRIPT = (
    "Hi, I'm Maya Chen, a product designer with four years of experience building "
    "simple, useful tools. I started my career in customer research. Um, I enjoy "
    "understanding what people need before designing a solution. Um, in my current "
    "role, I led a redesign that reduced onboarding time by twenty percent. I work "
    "well with engineers and enjoy turning complex problems into clear experiences. "
    "I'm now looking for a team where I can help shape a thoughtful product."
)


def score_answer(request: ScoreRequest) -> ScoreResponse:
    """Return a deterministic simulated answer matching the B1 response contract."""
    webcam = (
        {
            "enabled": True,
            "gaze_ratio": 0.82,
            "head_pose_var": 0.14,
            "posture_score": 0.88,
            "away_events": [{"start": 10.4, "end": 11.1}],
            "slouch_events": [],
        }
        if request.webcam_enabled
        else {
            "enabled": False,
            "gaze_ratio": None,
            "head_pose_var": None,
            "posture_score": None,
            "away_events": None,
            "slouch_events": None,
        }
    )
    scores = {
        "fluency": 84.0,
        "prosody": 79.0,
        "disfluency": 76.0,
        "relevance": 91.0,
        "structure": 87.0,
        "delivery_overall": 83.0,
        "eye_contact": 82.0 if request.webcam_enabled else None,
        "posture": 88.0 if request.webcam_enabled else None,
        "vocal_assertiveness": 78.0,
        "vocal_energy": 74.0,
    }

    return ScoreResponse(
        session_id=request.session_id,
        answer_id=request.answer_id,
        mode=request.mode,
        question_text=request.question_text,
        target_skill=request.target_skill,
        difficulty=request.difficulty,
        duration_sec=32.0,
        transcript=_TRANSCRIPT,
        words=[{"word": word, "start": start, "end": end} for word, start, end in _WORDS],
        filler_events=[
            {"word": "Um,", "start": 10.68, "end": 10.90},
            {"word": "Um,", "start": 15.30, "end": 15.62},
        ],
        pause_events=[{"start": 6.55, "end": 8.00}],
        audio_features={
            "wpm": 132.0,
            "speech_ratio": 0.87,
            "pause_ratio": 0.13,
            "avg_pause_sec": 1.45,
            "pitch_mean": 184.0,
            "pitch_std": 31.0,
            "energy_std": 0.12,
            "jitter": 0.018,
            "shimmer": 0.065,
            "filler_rate": 3.9,
            "repetition_rate": 0.0,
        },
        webcam=webcam,
        scores=scores,
        explanations=[
            {
                "feature": "relevance",
                "direction": "up",
                "impact": 0.82,
                "text": "The answer names your role and experience immediately, making the introduction easy to follow.",
                "timestamp": 0.74,
            },
            {
                "feature": "pauses",
                "direction": "down",
                "impact": 0.46,
                "text": "A pause of about 1.45 seconds separates the opening summary from your career story.",
                "timestamp": 6.55,
            },
            {
                "feature": "filler_words",
                "direction": "down",
                "impact": 0.32,
                "text": "A filler appears before the example; try a short silent pause to make the transition more deliberate.",
                "timestamp": 15.30,
            },
            {
                "feature": "structure",
                "direction": "up",
                "impact": 0.71,
                "text": "A measurable onboarding result gives the experience section a clear, specific example.",
                "timestamp": 17.70,
            },
        ],
        flags=[],
        adaptive={
            "skill_ratings": {
                "self_introduction": 87.0,
                "evidence_and_impact": 79.0,
                "concise_delivery": 76.0,
            },
            "next_skill": "evidence_and_impact",
            "next_difficulty": min(request.difficulty + 1, 5),
            "next_question_type": "behavioral_accomplishment",
        },
        simulated=True,
    )


def score_recording(request: ScoreRequest, duration_sec: float) -> ScoreResponse:
    """Keep demo scoring available without attributing a canned transcript to audio."""
    data = score_answer(request).model_dump()
    data.update(duration_sec=duration_sec, transcript="", words=[], filler_events=[],
                pause_events=[], explanations=[], flags=["audio_analysis_unavailable",
                "scores_and_audio_features_simulated"])
    if request.webcam_enabled:
        data["webcam"].update(away_events=[], slouch_events=[])
    if request.webcam_metrics is not None:
        data["webcam"] = request.webcam_metrics.model_dump()
        data["scores"]["eye_contact"] = request.webcam_metrics.gaze_ratio * 100 if request.webcam_enabled else None
        data["scores"]["posture"] = request.webcam_metrics.posture_score * 100 if request.webcam_enabled and request.webcam_metrics.posture_score is not None else None
        data["flags"].append("webcam_browser_estimates" if request.webcam_enabled else "camera_off")
    return ScoreResponse.model_validate(data)
