import assert from "node:assert/strict";
import { expect } from "@playwright/test";

// Works with persisted reports in the authenticated UI or the synthetic backend.
// Refresh is GET-only; never click send or retry. No programmatic scrolling:
// hidden-overflow containers can pass scrollIntoView while real input fails.
export async function verifyConversationScroll(page) {
  const workspace = page.locator('section[aria-labelledby="conversation-title"]');
  const draft = page.locator("#conversation-message");
  const top = () => workspace.evaluate(el => el.scrollTop);
  await draft.fill("Bozza non inviata: conservare durante gli aggiornamenti.");
  const text = await draft.inputValue();
  for (const viewport of [{ width: 1365, height: 800 }, { width: 390, height: 560 }]) {
    await page.setViewportSize(viewport);
    await workspace.focus();
    await page.keyboard.press("Control+Home");
    await expect.poll(top).toBe(0);
    await expect(page.locator("#conversation-title")).toBeInViewport();
    const box = await workspace.boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + 180);
    // Chromium updates wheel hit testing asynchronously after viewport resize.
    await page.waitForTimeout(200);
    await page.mouse.wheel(0, 450);
    await expect.poll(top).toBeGreaterThan(100);
    const wheelTop = await top();
    // Pixel-sized wheel events approximate a trackpad gesture; physical hardware
    // cannot be attested by a headless browser.
    for (let i = 0; i < 8; i++) await page.mouse.wheel(0, 12);
    await expect.poll(top).toBeGreaterThan(wheelTop + 40);
    await workspace.focus();
    const beforeKey = await top();
    await page.keyboard.press("PageDown");
    await expect.poll(top).toBeGreaterThan(beforeKey);
    await page.keyboard.press("Control+End");
    await expect(draft).toBeInViewport();
    await expect(page.getByRole("button", { name: "Aggiorna cronologia e stato", exact: true })).toBeInViewport();
    // All expanded content remains in the same scroll area.
    await workspace.locator("details").evaluateAll(nodes => nodes.forEach(n => { n.open = true; }));
    await workspace.focus();
    await page.keyboard.press("Control+Home");
    await expect.poll(top).toBe(0);
    await page.keyboard.press("Control+End");
    await expect(draft).toBeInViewport();
    await page.getByRole("button", { name: "Aggiorna cronologia e stato", exact: true }).click();
    await expect(draft).toHaveValue(text);
    await workspace.focus();
    await page.keyboard.press("Control+Home");
    await expect.poll(top).toBe(0);
    // A background refresh must not pull the reader back to the composer.
    const refreshed = page.waitForResponse(r => r.request().method() === "GET" && /\/turns$/.test(new URL(r.url()).pathname));
    await page.getByRole("button", { name: "Aggiorna cronologia e stato", exact: true }).evaluate(el => el.click());
    await refreshed;
    await expect.poll(top).toBe(0);
    await expect(draft).toHaveValue(text);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  }
}
