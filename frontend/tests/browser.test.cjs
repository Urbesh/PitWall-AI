const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({ channel: "chrome" });
  try {
    const p = await b.newPage({ viewport: { width: 1330, height: 920 } });
    p.setDefaultTimeout(18000);
    const errors = [];
    p.on("response", (r) => {
      if (r.status() >= 400) console.log(r.status(), r.url());
    });
    p.on("pageerror", (e) => errors.push(e.message));
    const click = (name) =>
      p.getByRole("button", { name, exact: true }).click();
    const snap = async (name) => {
      if (process.env.SCREENSHOT_DIR)
        await p.screenshot({
          path: require("node:path").join(
            process.env.SCREENSHOT_DIR,
            "Audit-" + name + ".png",
          ),
          fullPage: true,
        });
    };
    const check = async (name) => {
      for (const width of [
        320, 360, 375, 414, 480, 599, 721, 800, 951, 1024, 1330,
      ]) {
        await p.setViewportSize({ width, height: 920 });
        const over = await p.evaluate(() => [
          document.body.scrollWidth,
          ...Array.from(
            document.querySelectorAll(
              "section,button,.row,.spread,nav,.hero,.controls,table",
            ),
          )
            .filter((x) => x.scrollWidth > x.clientWidth + 2)
            .map((x) => [x.className, x.scrollWidth - x.clientWidth]),
        ]);
        assert.deepEqual(over, [width], name + " width " + width);
        if (width === 375 || width === 1330) await snap(name + width);
      }
    };
    await p.goto(process.env.PITWALL_URL || "http://127.0.0.1:5173");
    await p.locator(".hero").waitFor();
    await p.evaluate(() => document.fonts.ready);
    await check("Strategy");
    await p.locator("select").first().selectOption("9566");
    await p.locator("select").nth(1).selectOption("18");
    await p.locator("select").last().selectOption("42");
    await p.getByText("Plan unavailable").waitFor();
    await click("Duel simulator");
    await p.locator(".winner").waitFor();
    await check("Duel");
    await p.locator("input").press("End");
    await click("Simulate 10,000 trials");
    await p.getByText(/5.0s starting gap/).waitFor();
    await click("Backtests");
    await p.getByText("Adaptive").waitFor();
    await check("Backtests");
    await click("Race replay");
    await p.locator(".signal").waitFor();
    await check("Replay");
    assert.equal(
      await p
        .locator(".signal strong")
        .innerText()
        .then((x) => parseInt(x)),
      277,
    );
    const clock = p.getByLabel("Race time");
    await click("Next lap");
    await click("Previous lap");
    assert.equal(await clock.inputValue(), "3048318");
    await click("Play");
    await p.waitForFunction(
      () =>
        Number(document.querySelector('input[aria-label="Race time"]').value) >
        3048318,
    );
    await click("Pause");
    const now = await clock.inputValue();
    await p.locator(".roster button").nth(1).click();
    assert.equal(await clock.inputValue(), now);
    await click("Restart");
    assert.equal(await clock.inputValue(), "0");
    for (const name of ["Hungary", "Monza", "Baku", "Singapore", "Austria"]) {
      await click(name);
      await p.locator(".signal").waitFor();
      await p.locator(".map svg g").first().waitFor();
    }
    await p.route("**/api/telemetry?**", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      delete data.cars["1"];
      await route.fulfill({ json: data });
    });
    await click("Baku");
    await p.getByText(/No telemetry for car/).waitFor();
    await p.locator(".roster button").nth(1).click();
    await p.getByText(/No telemetry for car/).waitFor({ state: "hidden" });
    await p.unroute("**/api/telemetry?**");
    await p.route("**/api/telemetry?**", (route) =>
      route.fulfill({ json: { track: [] } }),
    );
    await click("Hungary");
    await p.getByText(/Telemetry unavailable/).waitFor();
    await p.route("**/api/replay?**", (route) => route.fulfill({ json: [] }));
    await click("Monza");
    await p.getByRole("alert").waitFor();
    await p.unroute("**/api/replay?**");
    await click("Retry");
    await p.locator(".map").waitFor();
    await p.route("**/api/drivers?**", (route) => route.fulfill({ json: [] }));
    await click("Race strategy");
    await p.getByText(/No eligible drivers/).waitFor();
    await p.unroute("**/api/drivers?**");
    await p.locator("select").first().selectOption("9598");
    await p.locator(".spread").waitFor();
    await p.route("**/api/predict", (route) =>
      route.fulfill({ json: { history: [] } }),
    );
    await p.locator("select").first().selectOption("9550");
    await p.getByRole("alert").waitFor();
    await p.unroute("**/api/predict");
    await click("Retry");
    await p.locator(".hero").waitFor();
    await click("Race weekend");
    await click("Try Austria 2024");
    await p.getByText("RECORDED · 6×").waitFor();
    await p.locator(".ml-box").waitFor();
    await p.getByText("Plan stability").waitFor();
    assert.equal(await p.locator(".wk-board tbody tr").count(), 20);
    await p.locator(".wk-board tbody button").nth(1).click();
    await p.getByText(/Undercut/).first().waitFor();
    await p.getByLabel("Pit scenario").selectOption("SC");
    await p.getByText(/SC · Next stop scenario/).waitFor();
    await p.getByText(/13.2 s pit loss next lap/).waitFor();
    await p.getByLabel("Assumed pit loss").press("End");
    await p.getByText(/Assumed pit loss · 40 s/).waitFor();
    await p.getByText(/24.0 s pit loss next lap/).waitFor();
    await p.getByLabel("Pit scenario").selectOption("AUTO");
    await p.getByText(/Undercut/).first().waitFor();
    await check("Weekend");
    await p.route("**/api/weekend?demo=false**", (route) => route.abort());
    await click("Live timing");
    await p.getByText(/Dashboard disconnected/).waitFor();
    assert.equal(await p.locator(".wk-board").count(), 0);
    assert.equal(await p.locator(".ml-panel").count(), 0);
    assert.deepEqual(errors, []);
    console.log("PASS");
  } finally {
    await b.close();
  }
})();
