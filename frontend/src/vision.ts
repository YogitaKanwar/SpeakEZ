import type { FaceLandmarkerResult, PoseLandmarkerResult } from "@mediapipe/tasks-vision";
import type { ScoreResponse } from "./types";

export type WebcamMetrics = ScoreResponse["webcam"];
export type Features = { gaze_x: number; gaze_y: number; yaw: number; pitch: number; roll: number;
  shoulder_tilt: number; torso_lean: number; face_x: number; face_y: number; face_visible: number; pose_visible: number };
export type Row = Features & { time_sec: number };
export type Classifier = { version: 1; kind: "thresholds"; gaze: number; head: number; tilt: number; lean: number } |
  { version: 1; kind: "linear"; gaze_weights: Partial<Features>; posture_weights: Partial<Features>; gaze_bias: number; posture_bias: number };
export const defaults: Classifier = { version: 1, kind: "thresholds", gaze: 0.22, head: 0.35, tilt: 0.18, lean: 0.28 };
const featureNames = ["gaze_x", "gaze_y", "yaw", "pitch", "roll", "shoulder_tilt", "torso_lean", "face_x", "face_y", "face_visible", "pose_visible"] as const;
export function parseClassifier(raw: unknown): Classifier {
  if (!raw || typeof raw !== "object") throw new Error("Classifier must be an object.");
  const item = raw as Record<string, unknown>;
  if (item.version !== 1 || !["thresholds", "linear"].includes(String(item.kind))) throw new Error("Unsupported classifier schema.");
  const finite = (value: unknown) => typeof value === "number" && Number.isFinite(value) && Math.abs(value) <= 100;
  if (item.kind === "thresholds") {
    if (!["gaze", "head", "tilt", "lean"].every((key) => finite(item[key]) && Number(item[key]) > 0 && Number(item[key]) <= 2)) throw new Error("Invalid classifier thresholds.");
    if (Object.keys(item).some((key) => !["version", "kind", "gaze", "head", "tilt", "lean"].includes(key))) throw new Error("Unknown classifier field.");
  } else {
    for (const key of ["gaze_weights", "posture_weights"]) {
      const weights = item[key];
      if (!weights || typeof weights !== "object" || Object.entries(weights).some(([name, value]) => !featureNames.includes(name as typeof featureNames[number]) || !finite(value))) throw new Error("Invalid classifier weights.");
    }
    if (!finite(item.gaze_bias) || !finite(item.posture_bias)) throw new Error("Invalid classifier bias.");
    if (Object.keys(item).some((key) => !["version", "kind", "gaze_weights", "posture_weights", "gaze_bias", "posture_bias"].includes(key))) throw new Error("Unknown classifier field.");
  }
  return item as Classifier;
}
export const cameraOff = (): WebcamMetrics => ({ enabled: false, gaze_ratio: null, head_pose_var: null, posture_score: null, away_events: null, slouch_events: null });

export function extractFeatures(face: FaceLandmarkerResult, pose: PoseLandmarkerResult): Features {
  const points = face.faceLandmarks[0];
  const body = pose.landmarks[0];
  const row: Features = { gaze_x: 0, gaze_y: 0, yaw: 0, pitch: 0, roll: 0, shoulder_tilt: 0, torso_lean: 0, face_x: 0, face_y: 0, face_visible: points ? 1 : 0, pose_visible: body ? 1 : 0 };
  if (points) {
    const left = points[33], right = points[133], iris = points[468];
    const width = Math.max(0.001, Math.hypot(right.x - left.x, right.y - left.y));
    row.gaze_x = (iris.x - (left.x + right.x) / 2) / width;
    row.gaze_y = (iris.y - (left.y + right.y) / 2) / width;
    row.face_x = points[1].x; row.face_y = points[1].y;
    const matrix = face.facialTransformationMatrixes[0]?.data;
    if (matrix) { row.yaw = Math.atan2(matrix[8], matrix[10]); row.pitch = Math.atan2(-matrix[9], Math.hypot(matrix[8], matrix[10])); row.roll = Math.atan2(matrix[1], matrix[5]); }
  }
  if (body) {
    const left = body[11], right = body[12], hipLeft = body[23], hipRight = body[24];
    row.pose_visible = Math.min(left.visibility ?? 0, right.visibility ?? 0, hipLeft.visibility ?? 0, hipRight.visibility ?? 0) >= 0.4 ? 1 : 0;
    row.shoulder_tilt = Math.atan2(right.y - left.y, Math.max(0.01, Math.abs(right.x - left.x)));
    row.torso_lean = ((left.x + right.x) - (hipLeft.x + hipRight.x)) / (2 * Math.max(0.03, Math.abs((hipLeft.y + hipRight.y - left.y - right.y) / 2)));
  }
  return row;
}

export function mean(rows: Features[]): Features {
  return Object.fromEntries(featureNames.map((key) => [key, rows.reduce((sum, row) => sum + row[key], 0) / Math.max(1, rows.length)])) as Features;
}
export function classify(row: Features, neutral: Features, classifier: Classifier) {
  const delta = Object.fromEntries(featureNames.map((key) => [key, row[key] - neutral[key]])) as Features;
  delta.face_visible = row.face_visible; delta.pose_visible = row.pose_visible;
  if (classifier.kind === "linear") {
    const dot = (weights: Partial<Features>, bias: number) => Object.entries(weights).reduce((sum, [key, weight]) => sum + delta[key as keyof Features] * (weight ?? 0), bias) >= 0;
    return { looking: Boolean(row.face_visible) && dot(classifier.gaze_weights, classifier.gaze_bias), upright: Boolean(row.pose_visible) && dot(classifier.posture_weights, classifier.posture_bias) };
  }
  return { looking: Boolean(row.face_visible) && Math.hypot(delta.gaze_x, delta.gaze_y) <= classifier.gaze && Math.abs(delta.yaw) < classifier.head && Math.abs(delta.pitch) < classifier.head,
    upright: Boolean(row.pose_visible) && Math.abs(delta.shoulder_tilt) < classifier.tilt && Math.abs(delta.torso_lean) < classifier.lean };
}

export function aggregate(rows: Row[], neutral: Features | null, duration: number, classifier: Classifier): WebcamMetrics {
  if (!neutral || rows.length < 3 || duration <= 0) return cameraOff();
  const valid = rows.filter((row) => row.time_sec >= 0 && row.time_sec <= duration);
  if (!valid.length) return cameraOff();
  const states = valid.map((row) => classify(row, neutral, classifier));
  function events(key: "looking" | "upright") {
    const output: { start: number; end: number }[] = [];
    let start: number | null = null;
    valid.forEach((row, index) => {
      if (!states[index][key] && start === null) start = row.time_sec;
      const end = states[index][key] ? row.time_sec : index === valid.length - 1 ? duration : null;
      if (start !== null && end !== null) { if (end - start >= 0.7) output.push({ start, end }); start = null; }
    });
    return output;
  }
  const angles = valid.filter((row) => row.face_visible).map((row) => row.yaw - neutral.yaw);
  const average = angles.reduce((sum, value) => sum + value, 0) / Math.max(1, angles.length);
  return { enabled: true, gaze_ratio: states.filter((state) => state.looking).length / states.length,
    head_pose_var: angles.reduce((sum, value) => sum + (value - average) ** 2, 0) / Math.max(1, angles.length),
    posture_score: states.filter((state) => state.upright).length / states.length,
    away_events: events("looking"), slouch_events: events("upright") };
}

export function captureCsv(rows: Row[], label: string): string {
  if (!["look_camera", "look_down", "look_side", "head_turned", "upright", "slouch", "glances"].includes(label)) throw new Error("Unknown capture label.");
  const buckets = new Map<number, Row[]>();
  rows.forEach((row) => { const second = Math.floor(row.time_sec); buckets.set(second, [...(buckets.get(second) ?? []), row]); });
  return ["time_sec," + featureNames.join(",") + ",label", ...Array.from(buckets, ([second, bucket]) => {
    const average = mean(bucket);
    return [second, ...featureNames.map((key) => average[key].toFixed(6)), label].join(",");
  })].join("\n");
}
