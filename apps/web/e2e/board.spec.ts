import { expect, test } from "@playwright/test";
import { addLead, createCampaign, createService, newUser } from "./helpers";

test("move a lead on the board and keep a note", async ({ page }) => {
  await newUser(page);
  await createService(page);
  await createCampaign(page);
  await addLead(page, "Blue Door Lodge");
  await expect(page.getByText("Lead added")).toBeVisible();
  await page.setViewportSize({ width: 375, height: 800 });

  await page.getByRole("link", { name: "Board", exact: true }).click();
  await expect(page.getByRole("region", { name: "New (1)" })).toContainText("Blue Door Lodge");
  await expect(page.getByRole("region", { name: "Won (0)" })).toBeVisible();
  const stage = page.getByLabel("Stage of Blue Door Lodge");
  await stage.focus();
  // Arrowing through the list must not move the lead at each step.
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("region", { name: "New (1)" })).toContainText("Blue Door Lodge");
  await stage.selectOption({ label: "Meeting" });
  await page.getByRole("button", { name: "Move Blue Door Lodge" }).press("Enter");
  await expect(stage).toBeFocused();
  await expect(page.getByRole("region", { name: "Meeting (1)" })).toContainText("Blue Door Lodge");
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);

  await page.setViewportSize({ width: 1280, height: 800 });
  const top = async (name: string) => (await page.getByRole("region", { name }).boundingBox())!.y;
  expect(await top("New (0)")).toBe(await top("Qualified (0)"));
  for (const name of ["New (0)", "Researched (0)", "Meeting (1)", "Lost (0)"])
    await expect(page.getByRole("region", { name })).toBeInViewport();
  const card = page.getByRole("article").filter({ hasText: "Blue Door Lodge" });
  await card.dragTo(page.getByRole("region", { name: "Replied (0)" }));
  await expect(page.getByRole("region", { name: "Replied (1)" })).toContainText("Blue Door Lodge");
  await page.setViewportSize({ width: 375, height: 800 });

  await page.getByRole("link", { name: "Blue Door Lodge" }).click();
  await expect(page.getByLabel("Stage", { exact: true })).toHaveValue("REPLIED");
  await expect(page.getByText("Meeting → Replied")).toBeVisible();
  await page.getByLabel("Note").fill("Call <b>Friday</b>");
  await page.getByRole("button", { name: "Add note" }).click();
  await expect(page.getByText("Call <b>Friday</b>")).toBeVisible();
  await expect(page.getByLabel("Note")).toHaveValue("");

  // A move that fails must say so.
  await page.route("**/stage", (route) => route.fulfill({ status: 500, body: "{}" }));
  await page.getByLabel("Stage", { exact: true }).selectOption({ label: "Won" });
  await page.getByRole("button", { name: "Move Stage" }).click();
  await expect(page.getByText("Something went wrong")).toBeVisible();
});
