import { expect, test } from "@playwright/test";
import { addLead, createCampaign, createService, newUser } from "./helpers";

test("a finished run has a history and nothing left to stop", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await addLead(page, "Hotel Example", "hotel-example.in");
  await expect(page.getByText("Lead added")).toBeVisible();
  await addLead(page, "Blue Door Lodge");
  await expect(page.getByRole("row")).toHaveCount(3);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByTestId("run-progress")).toContainText("2 of 2 done");
  await expect(page.getByTestId("run-progress")).toContainText("Completed");
  await expect(page.getByRole("button", { name: "Pause" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Cancel" })).toHaveCount(0);

  await page.setViewportSize({ width: 375, height: 800 });
  await page.getByRole("link", { name: /Run history/ }).click();
  await expect(page.getByRole("heading", { name: "Hotel Example" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Blue Door Lodge" })).toBeVisible();
  await expect(page.getByText("Lead scored").first()).toBeVisible();
  await expect(page.getByText(/tokens/).first()).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
