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
    const tour = p.getByRole("dialog");
    let simulations = 0;
    p.on("request", (r) => {
      if (r.method() === "POST" && r.url().endsWith("/api/simulate"))
        simulations++;
    });
    await tour.waitFor();
    assert.ok(await tour.getByText("Previous").isDisabled());
    await click("Next");
    await click("Previous");
    await tour.getByText("Welcome to PitWall AI").waitFor();
    await click("Skip tour");
    await p.reload();
    await p.locator(".hero").waitFor();
    assert.equal(await tour.count(), 0);
    await click("Tour");
    for (let i = 1; i <= 15; i++) {
      await tour.getByText("PITWALL / " + i + " OF 15").waitFor();
      console.log("Tour", i);
      for (const [width, height] of [
        [1330, 920],
        [320, 568],
      ]) {
        await p.setViewportSize({ width, height });
        await p.waitForFunction(() => {
          const ring = document
            .querySelector(".tour-ring:not([hidden])")
            ?.getBoundingClientRect();
          const card = document
            .querySelector(".tour-card")
            .getBoundingClientRect();
          return (
            ring &&
            card.width > 0 &&
            card.right <= innerWidth &&
            card.bottom <= innerHeight &&
            ring.bottom <= card.top &&
            ring.top >= 0
          );
        });
      }
      if (i === 6 && process.env.TOUR_SCREENSHOT)
        await p.screenshot({ path: process.env.TOUR_SCREENSHOT });
      await click(i === 15 ? "Finish" : "Next");
    }
    assert.equal(simulations, 0);
    await p.setViewportSize({ width: 1330, height: 920 });
    await p.reload();
    await p.locator(".hero").waitFor();
    assert.equal(await tour.count(), 0);
    await p.evaluate(() => document.fonts.ready);
    const restricted = await b.newPage({
      viewport: { width: 568, height: 320 },
    });
    await restricted.addInitScript(() =>
      Object.defineProperty(window, "localStorage", {
        get() {
          throw new Error("Storage blocked");
        },
      }),
    );
    await restricted.route("**/api/races?**", (r) => r.abort());
    await restricted.goto(p.url());
    await restricted.getByRole("button", { name: "Next", exact: true }).click();
    await restricted.locator(".tour-note").waitFor();
    await restricted.getByRole("button", { name: "Skip tour" }).click();
    await restricted.getByRole("button", { name: "Retry" }).waitFor();
    await restricted.close();
    await check("Strategy");
    const pick = (key) =>
      p.getByLabel("Grand Prix", { exact: true }).selectOption(String(key));
    const season = (year) =>
      p.getByLabel("Season", { exact: true }).selectOption(String(year));
    await pick(9566);
    await click("Tour");
    await p.keyboard.press("Escape");
    await tour.waitFor({ state: "detached" });
    assert.equal(
      await p.getByLabel("Grand Prix", { exact: true }).inputValue(),
      "9566",
    );
    await p.locator(".controls select").first().selectOption("18");
    await p.locator("select").last().selectOption("42");
    await p.getByText("Plan unavailable").waitFor();
    await pick(9472);
    await p.getByLabel("Driver in focus", { exact: true }).waitFor();
    await click("Duel simulator");
    await p.locator(".winner").waitFor();
    await check("Duel");
    await p.locator("input").press("End");
    await click("Simulate 10,000 trials");
    await p.getByText(/5.0s starting gap/).waitFor();
    await p.getByLabel("Driver A", { exact: true }).selectOption("44");
    await p.getByLabel("Driver B", { exact: true }).selectOption("16");
    await p
      .getByText(/Chance of Lewis Hamilton leading Charles Leclerc/)
      .waitFor();
    assert.equal(
      await p
        .locator('select[aria-label="Driver B"] option[value="44"]')
        .isDisabled(),
      true,
    );
    await click("LEC");
    await p
      .getByText(/Chance of Charles Leclerc leading Lewis Hamilton/)
      .waitFor();
    assert.equal(await p.getByLabel("Starting gap").inputValue(), "-5000");
    await check("Focus");
    await click("Backtests");
    await p.locator(".archive-score").waitFor();
    await p.getByText("Original 2024 validation benchmarks").click();
    await p.getByText("Adaptive").waitFor();
    await check("Backtests");
    await pick(9550);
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
    for (const key of [9566, 9590, 9598, 9606, 9550]) {
      await pick(key);
      await p.locator(".signal").waitFor();
      await p.locator(".map svg g").first().waitFor();
    }
    await p.route("**/api/telemetry?**", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      delete data.cars["1"];
      await route.fulfill({ json: data });
    });
    await pick(9598);
    await p.getByText(/No telemetry for car/).waitFor();
    await p.locator(".roster button").nth(1).click();
    await p.getByText(/No telemetry for car/).waitFor({ state: "hidden" });
    await p.unroute("**/api/telemetry?**");
    await p.route("**/api/telemetry?**", (route) =>
      route.fulfill({ json: { track: [] } }),
    );
    await pick(9566);
    await p.getByText(/Telemetry unavailable/).waitFor();
    await p.unroute("**/api/telemetry?**");
    await p.route("**/api/replay?**", (route) => route.fulfill({ json: [] }));
    await pick(9590);
    await p.getByRole("alert").waitFor();
    await p.unroute("**/api/replay?**");
    await click("Retry");
    await p.locator(".map").waitFor();
    await p.route("**/api/drivers?**", (route) => route.fulfill({ json: [] }));
    await click("Race strategy");
    await p.getByText(/No eligible drivers/).waitFor();
    await p.unroute("**/api/drivers?**");
    await pick(9598);
    await p.locator(".spread").waitFor();
    await p.route("**/api/predict", (route) =>
      route.fulfill({ json: { history: [] } }),
    );
    await pick(9550);
    await p.getByRole("alert").waitFor();
    await p.unroute("**/api/predict");
    await click("Retry");
    await p.locator(".hero").waitFor();
    for (const [year, key] of [
      [2023, 7953],
      [2025, 9839],
    ]) {
      await season(year);
      await pick(key);
      await p.getByLabel("Driver in focus", { exact: true }).waitFor();
      await p.locator(".ml-panel").waitFor();
      await check("Season" + year);
      await click("Race replay");
      if (await p.getByText(/races .*Sensor replay/).count()) {
        console.log("Checking sensor replay", key);
        await p
          .locator(".signal")
          .waitFor()
          .catch(async (e) => {
            console.log(
              (await p.locator("body").innerText()).slice(0, 800),
              errors,
            );
            throw e;
          });
        await p.locator('g[data-position="sensor"]').first().waitFor();
        await p.getByText("Race checkpoints", { exact: true }).waitFor();
      } else {
        await p.getByText(/Positions interpolated/).waitFor();
      }
      await p.locator(".map svg g").first().waitFor();
      await click("Next lap");
      await check("Track" + year);
      await click("Duel simulator");
      await p.locator(".winner").waitFor();
      assert.equal(
        await p.getByLabel("Grand Prix", { exact: true }).inputValue(),
        String(key),
      );
      await click("Backtests");
      await p.locator(".archive-score").waitFor();
      await check("Score" + year);
      await click("Race strategy");
    }
    await click("Race replay");
    await season(2023);
    await pick(9173);
    await p.locator(".roster button").filter({ hasText: "PER" }).click();
    await p.getByRole("button", { name: /Pit L13 ·/ }).click();
    assert.equal(await p.getByLabel("Playback speed").inputValue(), "1");
    const scrub = async (value) =>
      clock.evaluate((el, t) => {
        Object.getOwnPropertyDescriptor(
          HTMLInputElement.prototype,
          "value",
        ).set.call(el, String(t));
        el.dispatchEvent(new Event("input", { bubbles: true }));
      }, value);
    await scrub(1800000);
    const parked = p.locator('g[data-car="11"][data-status="IN GARAGE"]');
    await parked.waitFor();
    const point = await parked.getAttribute("transform");
    await scrub(3900000);
    assert.equal(await parked.getAttribute("transform"), point);
    await check("Garage");
    await scrub(4160000);
    await p.locator('g[data-car="11"][data-status="OUT LAP"]').waitFor();
    await scrub(4500000);
    await p.locator('.motionState[data-status="RETIRED"]').waitFor();
    assert.equal(await p.locator('g[data-car="11"]').count(), 0);
    await scrub(2000000);
    await parked.waitFor();
    await season(2025);
    for (const [key, code, driver, lap, hold] of [
      [9971, "TSU", 22, 8, 2300],
      [10006, "PIA", 81, 20, 2100],
      [9877, "PIA", 81, 47, 2100],
    ]) {
      await pick(key);
      if (!(await p.getByText(/races .*Sensor replay/).count())) {
        assert.notEqual(process.env.PITWALL_VERIFY_ALL_SENSORS, "1");
        continue;
      }
      await p.locator(".signal").waitFor();
      await p.locator(".roster button").filter({ hasText: code }).click();
      const field = await (
        await p.request.get(
          process.env.PITWALL_URL + "/api/replay?session_key=" + key,
        )
      ).json();
      const v = field
        .find((c) => c.number === driver)
        .visits.find((v) => v.lap === lap);
      assert.equal(v.clock_source, "realigned");
      assert.equal(v.hold, hold);
      await scrub(v.arrival + 10);
      const stopped = p.locator(
        'g[data-car="' +
          driver +
          '"][data-status="STOPPED"][data-position="sensor"]',
      );
      await stopped.waitFor();
      const box = await stopped.getAttribute("transform");
      await scrub(v.arrival + hold - 10);
      await p.locator('.motionState[data-status="STOPPED"]').waitFor();
      assert.equal(await stopped.getAttribute("transform"), box);
      await scrub(v.arrival + hold);
      await p.locator('.motionState[data-status="IN PIT"]').waitFor();
      console.log("Checked recorded stop", key, driver, lap);
    }
    await click("Race weekend");
    await click("Try Austria 2024");
    await p.getByText("RECORDED · 6×").waitFor();
    await p.locator(".ml-box").waitFor();
    await p.getByText("Plan stability").waitFor();
    assert.equal(await p.locator(".wk-board tbody tr").count(), 20);
    await p.locator(".wk-board tbody button").nth(1).click();
    await p
      .getByText(/Undercut/)
      .first()
      .waitFor();
    await p.getByLabel("Pit scenario").selectOption("SC");
    await p.getByText(/SC · Next stop scenario/).waitFor();
    await p.getByText(/13.2 s pit loss next lap/).waitFor();
    await p.getByLabel("Assumed pit loss").press("End");
    await p.getByText(/Assumed pit loss · 40 s/).waitFor();
    await p.getByText(/24.0 s pit loss next lap/).waitFor();
    await p.getByLabel("Pit scenario").selectOption("AUTO");
    await p
      .getByText(/Undercut/)
      .first()
      .waitFor();
    await check("Weekend");
    await click("2023–25 archive");
    await p.getByLabel("Season").selectOption("2024");
    await p.getByLabel("Grand Prix", { exact: true }).selectOption("1239");
    await p.getByText("Austrian Grand Prix 2024 · Race").waitFor();
    await p.getByLabel("Archive checkpoint").press("End");
    await p.getByText(/Final classification/).waitFor();
    await p
      .getByLabel("Session", { exact: true })
      .selectOption({ label: "Qualifying" });
    await p.getByText("Austrian Grand Prix 2024 · Qualifying").waitFor();
    assert.equal(await p.locator(".ml-panel").count(), 0);
    await p.getByText("Lap and sector times").click();
    await p.locator(".wk-sectors tbody tr").first().waitFor();
    await check("Archive");
    await p.route("**/api/weekend?demo=false**", (route) => route.abort());
    await click("Live timing");
    await p.getByText(/Dashboard disconnected/).waitFor();
    assert.equal(await p.locator(".wk-board table").count(), 0);
    assert.equal(await p.locator(".ml-panel").count(), 0);
    let personal = false;
    await p.route("https://api.openf1.org/token", (route) =>
      route.fulfill({
        json: { access_token: "mock-token", expires_in: 3600 },
        headers: { "Access-Control-Allow-Origin": "*" },
      }),
    );
    await p.route("**/api/weekend?demo=false**", (route) => {
      const req = route.request();
      assert(!req.url().includes("mock-token"));
      personal = req.headers().authorization === "Bearer mock-token";
      return route.fulfill({
        json: personal
          ? { state: "waiting", notice: "Test session waiting" }
          : { state: "offline" },
      });
    });
    await click("Use username and password");
    await p.getByLabel("Username", { exact: true }).fill("local-test");
    await p.getByLabel("Password", { exact: true }).fill("fake-password");
    await click("Connect OpenF1");
    await p.getByText("Test session waiting").waitFor();
    assert(personal);
    assert(
      !(await p.evaluate(() =>
        JSON.stringify([localStorage, sessionStorage]).includes("mock-token"),
      )),
    );
    await click("Disconnect");
    await p.getByText("offline", { exact: true }).waitFor();
    assert(!personal);
    assert.deepEqual(errors, []);
    console.log("PASS");
  } finally {
    await b.close();
  }
})();
