import { expect, test } from "@playwright/test";
import { addLead, createCampaign, createService, newUser } from "./helpers";

test("draft, approve and simulate a send", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await addLead(page, "Hotel Example", "hotel-example.in");
  await expect(page.getByText("Lead added")).toBeVisible();
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByTestId("run-progress")).toContainText("1 of 1 done");
  await page.setViewportSize({ width: 375, height: 800 });
  await page.getByRole("link", { name: "Hotel Example" }).click();

  await expect(page.getByRole("heading", { name: "Opportunity: Booking websites" })).toBeVisible();
  await expect(page.getByText(/^Observed on their website/)).toBeVisible();
  await expect(page.getByText(/^Inferred, not seen/)).toBeVisible();

  await page.getByRole("button", { name: "Draft email" }).press("Enter");
  await expect(page.getByLabel("Message")).toHaveValue(/online booking/);
  await expect(page.getByRole("button", { name: "Approve" })).toBeDisabled();
  await page.getByLabel("Recipient").fill("owner@hotel-example.in");
  await page.getByRole("button", { name: "Save changes" }).click();
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("button", { name: "Simulate send" }).click();
  await expect(
    page.getByText("Simulated send recorded. Nothing was sent to anyone."),
  ).toBeVisible();

  await page.getByLabel("Message").fill("A changed message");
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("button", { name: "Simulate send" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);

  await page.getByRole("link", { name: "Drafts" }).click();
  await expect(page.getByRole("link", { name: "Hotel Example" })).toBeVisible();
});
