import { expect, test, type Page } from "@playwright/test";
import { addLead, createCampaign, createService, newUser } from "./helpers";

async function researched(page: Page) {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await addLead(page, "Hotel Example", "hotel-example.in");
  await expect(page.getByText("Lead added")).toBeVisible();
  await addLead(page, "Blue Door Lodge");
  await expect(page.getByRole("row")).toHaveCount(3);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByTestId("run-progress")).toContainText("2 of 2 done");
}

async function openLead(page: Page, name: string) {
  await page.getByRole("link", { name }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(name);
}

test("campaign run shows progress and results", async ({ page }) => {
  await researched(page);
  await expect(page.getByTestId("run-progress")).toContainText("Completed");
  await expect(page.getByRole("row", { name: /Hotel Example/ })).toContainText(/\d+\.\d/);
  await page.goto("/dashboard");
  await expect(page.getByTestId("stat-Businesses researched")).toContainText("2");
  await expect(page.getByRole("link", { name: "Puri hotels" })).toBeVisible();
  await page.goto("/leads");
  await expect(page.getByRole("row")).toHaveCount(3);
});

test("every reason opens its evidence", async ({ page }) => {
  await researched(page);
  await openLead(page, "Hotel Example");
  await page.getByRole("button", { name: /Bookings depend on the telephone/ }).click();
  const proof = page.getByTestId("open-evidence");
  await expect(proof).toContainText("Confirmed");
  await expect(proof).toContainText("Call us to reserve your room");
  await expect(proof).toContainText(/\d{4}/);
  await expect(proof.getByRole("link").first()).toHaveAttribute("rel", "noopener noreferrer");
});

test("absence is worded honestly", async ({ page }) => {
  await researched(page);
  await openLead(page, "Hotel Example");
  const item = page.getByRole("listitem").filter({ hasText: "not seen on the pages read" });
  await expect(item.first()).toBeVisible();
  await expect(item.first()).not.toContainText("Confirmed");
});

test("confirm no website updates the score", async ({ page }) => {
  await researched(page);
  await openLead(page, "Blue Door Lodge");
  const status = page.getByTestId("qualification");
  await expect(status).toContainText("Needs review");
  const before = await page.getByTestId("score").textContent();
  await page.getByRole("button", { name: "Confirm there is no website" }).click();
  await expect(page.getByTestId("score")).not.toHaveText(before!);
  await expect(status).not.toContainText("Needs review");
});

test("lead page works on a phone and by keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await researched(page);
  await openLead(page, "Hotel Example");
  const reason = page.getByRole("button", { name: /Bookings depend on the telephone/ });
  await reason.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("open-evidence")).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
