// Full receiver walkthrough against a running stack (docker compose up + seed).
//   E2E_PASSWORD=<RECYPHER_SEED_DEMO_PASSWORD> npx playwright test
import { expect, test } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD ?? "";

test("receiver journey: showcase → requirement → sealed matches → route/cost → like unseals → quote persists", async ({ page }) => {
  test.skip(!PASSWORD, "set E2E_PASSWORD to the seeded demo password");

  // 1. Showcase
  await page.goto("/");
  await expect(page.getByText("Find the right industrial resource. Discover nearby opportunities. Compare the true estimated sourcing cost.")).toBeVisible();
  await expect(page.getByText("Sample data — illustrative only")).toBeVisible();

  // 2. Sign in as receiver
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await page.getByLabel("Email").fill("receiver@sample.recypher.test");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/receiver/);

  // 3. 500 t fly ash, Kunigal, 100 km, ₹800/t cap, brick manufacturing
  await page.goto("/receiver/requirements/new");
  await page.getByTestId("preset-kunigal").click();
  await expect(page.getByLabel("Quantity (tonnes)")).toHaveValue("500");
  await expect(page.getByLabel("Max material price (₹/tonne)")).toHaveValue("800");
  await page.getByTestId("submit-requirement").click();
  await expect(page).toHaveURL(/\/receiver\/requirements\/[0-9a-f-]+$/);

  // 4. Matches render; sellers are masked
  await expect(page.getByText("Preliminary recommendation only", { exact: false })).toBeVisible();
  const rows = page.getByTestId("deal-row");
  await expect(rows.first()).toBeVisible();
  await expect(page.locator("body")).not.toContainText("KSPCB-");
  await expect(page.locator("body")).not.toContainText("[SAMPLE] Shreyas");
  await expect(page.getByText("Demonstration assumption").first()).toBeVisible();

  // 5. Inspect a deal: OSRM road metrics or an explicit unavailable state — never a fabricated distance
  await rows.first().click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByText(/Seller sealed/)).toBeVisible();
  await expect(drawer.getByText(/Road distance|Routing service unavailable/).first()).toBeVisible();

  // 6. Like → unseal
  await drawer.getByTestId("like-deal").click();
  await expect(drawer.getByTestId("seller-disclosed")).toBeVisible();
  await expect(drawer.getByText("[SAMPLE]", { exact: false }).first()).toBeVisible();

  // 7. Structured quote request
  await drawer.getByLabel("Message (optional)").fill("Monthly supply for brick plant; please confirm moisture.");
  await drawer.getByTestId("submit-quote").click();
  await expect(drawer.getByText(/Quote request submitted/)).toBeVisible();

  // 8. Persistence across reload
  await page.goto("/receiver/quotes");
  await page.reload();
  await expect(page.getByTestId("quote-list")).toContainText("Pending");
});
