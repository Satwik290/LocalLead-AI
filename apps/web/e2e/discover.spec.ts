import { expect, test } from "@playwright/test";
import { createCampaign, createService, newUser } from "./helpers";

test("find businesses from OpenStreetMap", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);

  await page.getByRole("button", { name: "Find businesses" }).click();
  await expect(page.getByText("2 leads added")).toBeVisible();
  await expect(page.getByRole("link", { name: "Hotel Sagar" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sea View Lodge" })).toBeVisible();
  await expect(page.getByRole("link", { name: "OpenStreetMap contributors" })).toBeVisible();

  await page.getByRole("button", { name: "Find businesses" }).click();
  await expect(page.getByText("0 leads added")).toBeVisible();
});
