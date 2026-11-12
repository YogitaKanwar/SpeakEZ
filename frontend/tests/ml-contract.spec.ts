import { expect, test } from "@playwright/test";

for (const basis of ["topic_match", "rubric"] as const) {
  test(`feedback labels ${basis} and handles unavailable real scores`, async ({ page }) => {
    let checklistRequests = 0;
    page.on("request", (request) => { if (request.url().endsWith("/interview/structure")) checklistRequests++; });
    await page.route("**/api/score", async (route) => {
      // Synthetic transport fixture tests rendering only; no real inference is claimed.
      const response = await route.fetch();
      const result = await response.json();
      result.simulated = false;
      result.scores.structure = null;
      result.relevance_basis = basis;
      result.content_feedback = { source: basis === "rubric" ? "llm_assessment" : "heuristic_checklist",
        prep: [], star: [], score: null, reasons: [], relevance_rubric_score: basis === "rubric" ? 84 : null,
        relevance_rubric_reason: basis === "rubric" ? "Direct answer with a supporting example." : null };
      await route.fulfill({ response, json: result });
    });
    await page.goto("/session");
    await page.getByRole("button", { name: "Try a sample answer" }).click();
    const feedback = page.getByRole("region", { name: "Answer feedback" });
    await expect(feedback.getByText(basis === "rubric" ? "Relevance" : "Topic match", { exact: true })).toBeVisible();
    await expect(feedback.getByText(basis === "rubric" ? "Topic match" : "Relevance", { exact: true })).toHaveCount(0);
    await expect(feedback.getByText("Unavailable", { exact: true })).toBeVisible();
    await expect(feedback.getByRole("img", { name: "Bar chart showing measured communication scores" })).toBeVisible();
    if (basis === "rubric") await expect(feedback.getByText(/LLM relevance rubric \(84\/100\)/)).toBeVisible();
    expect(checklistRequests).toBe(0);
  });
}
