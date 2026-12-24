import { expect, test } from "@playwright/test";
import { addLead, createCampaign, createService, importCsv, newUser } from "./helpers";

test("new user reaches a ready campaign", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);

  await importCsv(page, "name,city\nHotel Sagar,Puri\n,Puri\nLotus Clinic,Puri\n");
  await expect(page.getByRole("status")).toContainText("2 leads added");
  await expect(page.getByText("Row 3: Name is required")).toBeVisible();

  await addLead(page, "Blue Door Lodge");
  await expect(page.getByText("Lead added")).toBeVisible();
  await expect(page.getByRole("row")).toHaveCount(4); // the heading row and three leads
});

test("a flagged duplicate can be merged", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await importCsv(page, "name,city\nHotel Example,Puri\nHotel Exampel,Puri\n");
  await page.getByRole("button", { name: "Merge" }).click();
  await expect(page.getByRole("row")).toHaveCount(2);
});

test("a signed-out visitor is sent to the login page", async ({ page }) => {
  await page.goto("/campaigns");
  await expect(page).toHaveURL(/\/login/);
});
