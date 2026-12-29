import { expect, test } from "@playwright/test";
import { addLead, createCampaign, createService, newUser } from "./helpers";

test("the agent's steps and the pipeline reflect real work", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await addLead(page, "Hotel Example", "hotel-example.in");
  await expect(page.getByText("Lead added")).toBeVisible();

  const steps = page.getByRole("list", { name: "Agent steps" }).getByRole("listitem");
  await expect(steps).toHaveCount(5);
  await expect(steps.first()).toContainText("waiting");

  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByTestId("run-progress")).toContainText("1 of 1 done");
  await expect(steps.nth(3)).toContainText("done");
  await expect(steps.nth(4)).toContainText("your turn");

  await page.goto("/dashboard");
  await expect(page.getByTestId("headline")).toHaveText("1 business on the line. No drafts waiting.");
  const pipeline = page.getByRole("region", { name: "Pipeline" });
  // The entrance animation once erased the band colour: black text on black.
  await expect(page.locator(".band").first()).toHaveCSS("background-color", "rgb(255, 246, 220)");
  await pipeline.getByRole("link", { name: /Hotel Example, / }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Hotel Example");
});
