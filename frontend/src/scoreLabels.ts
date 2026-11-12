export function scoreLabel(skill: string, basis: "topic_match" | "rubric" = "topic_match"): string {
  if (skill === "relevance") return basis === "rubric" ? "Relevance" : "Topic match";
  if (skill === "rubric_relevance") return "Relevance";
  if (skill === "topic_match") return "Topic match";
  return skill.replace(/_/g, " ");
}
