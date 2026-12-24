import { expect, test } from "@playwright/test";
import { createCampaign, createService, importCsv, newUser } from "./helpers";

test("a budget pause can be raised and resumed", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  const paused = {
    id: "00000000-0000-0000-0000-000000000000",
    campaign_id: "00000000-0000-0000-0000-000000000000",
    status: "PAUSED",
    pause_reason: "The campaign's AI budget would be passed. Raise it, then resume",
    total: 2, done: 1, failed: 0, spent_usd: "2.00",
    created_at: "2026-12-24T00:00:00Z", completed_at: null,
  }; // prettier-ignore
  await page.route("**/api/v1/executions?*", (route) => route.fulfill({ json: [paused] }));
  await page.route("**/resume", (route) => route.fulfill({ json: paused }));
  await page.reload();
  await page.getByLabel("AI budget (USD)").fill("3.5");
  const patch = page.waitForRequest((r) => r.method() === "PATCH");
  const resume = page.waitForRequest((r) => r.url().endsWith("/resume"));
  await page.getByRole("button", { name: "Resume research" }).click();
  expect((await patch).postDataJSON()).toEqual({ budget_usd: "3.5" });
  await resume;
});

test("a merge that is refused says why", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await importCsv(page, "name,city\nHotel Example,Puri\nHotel Exampel,Puri\n");
  await page.route("**/resolve", (route) =>
    route.fulfill({ status: 409, json: { detail: "Research on one of these is not finished" } }),
  );
  await page.getByRole("button", { name: "Merge" }).click();
  await expect(page.getByText("Research on one of these is not finished")).toBeVisible();
});
