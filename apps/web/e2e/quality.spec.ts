import { expect, test } from "@playwright/test";
import { newUser } from "./helpers";

test("the quality screen is one click away and says when nothing has been run", async ({ page }) => {
  await newUser(page);
  await page.getByRole("link", { name: "Quality" }).click();
  await expect(page.getByRole("heading", { name: "Quality", level: 1 })).toBeVisible();
  await expect(page.getByText("No quality run yet")).toHaveCount(2);
});
