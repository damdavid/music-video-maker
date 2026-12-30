// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import { expect, test, vi } from "vitest";

test("a page whose app never starts says why, and stays quiet while the app is up", () => {
  vi.useFakeTimers();
  const html = readFileSync("index.html", "utf8");
  document.body.innerHTML = '<div id="root"><p>Loading</p></div>';
  new Function(html.match(/<script>([\s\S]*?)<\/script>/)![1])();
  const root = document.getElementById("root")!;
  const crash = (text: string) => {
    window.dispatchEvent(new ErrorEvent("error", { message: text }));
    vi.advanceTimersByTime(100);
    return document.getElementById("startup-error")?.textContent ?? "";
  };
  root.innerHTML = "<main>the app</main>";
  expect(crash("harmless")).toBe("");
  root.innerHTML = "";
  expect(crash("it broke")).toContain("it broke");
  vi.useRealTimers();
});
