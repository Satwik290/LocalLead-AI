import { expect, type Page } from "@playwright/test";

export async function newUser(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Email").fill(`u${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("correct horse battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard|\/campaigns/);
}

export async function createService(page: Page) {
  await page.goto("/services");
  await page.getByLabel("Service name").fill("Booking websites");
  await page.getByLabel("Description").fill("Websites with online booking for hotels");
  await page.getByLabel("Target industries").fill("hotel, restaurant");
  await page.getByLabel("Cities covered").fill("Puri");
  await page.getByLabel("Problems it solves").fill("bookings only by phone");
  await page.getByRole("button", { name: "Save service" }).click();
  await expect(page.getByRole("heading", { name: "Booking websites" })).toBeVisible();
}

export async function createCampaign(page: Page) {
  await page.goto("/campaigns");
  await page.getByLabel("Campaign name").fill("Puri hotels");
  await page.getByLabel("City").fill("Puri");
  await page.getByLabel("Categories").fill("hotel");
  await page.getByLabel("Service offered").selectOption({ label: "Booking websites" });
  await page.getByRole("button", { name: "Create campaign" }).click();
  await page.getByRole("link", { name: "Puri hotels" }).click();
  await expect(page.getByRole("heading", { name: "Puri hotels" })).toBeVisible();
}

export async function importCsv(page: Page, csv: string) {
  await page
    .getByLabel("CSV file")
    .setInputFiles({ name: "leads.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Import" }).click();
}

export async function addLead(page: Page, name: string, website = "") {
  await page.getByLabel("Business name").fill(name);
  await page.getByLabel("Business city").fill("Puri");
  await page.getByLabel("Website").fill(website);
  await page.getByLabel("Business category").fill("hotel");
  await page.getByRole("button", { name: "Add lead" }).click();
}
