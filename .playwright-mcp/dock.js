async (page) => {
  const SHOTS = "/Users/akiva/Sefaria/dev/Sefaria-Project/.playwright-mcp";
  const NEXT = "http://localhost:3100";
  const LEGACY = "https://www.sefaria.org";
  const cases = [];
  for (const lang of ["english", "hebrew"]) {
    cases.push({ id: `one-1400-${lang}`, lang, w: 1400, h: 900, path: "/Genesis.1?lang=bi" });
    cases.push({ id: `two-1400-${lang}`, lang, w: 1400, h: 900, path: "/Genesis.1?lang=bi&p2=Rashi_on_Genesis.1.1.1&lang2=en" });
    cases.push({ id: `one-1100-${lang}`, lang, w: 1100, h: 800, path: "/Genesis.1?lang=bi" });
    cases.push({ id: `one-800-${lang}`, lang, w: 800, h: 900, path: "/Genesis.1?lang=bi" });
    cases.push({ id: `texts-1400-${lang}`, lang, w: 1400, h: 900, path: "/texts" });
  }
  const measure = async () => page.evaluate(async () => {
    const host = document.querySelector("lc-chatbot");
    if (!host) return { host: false };
    const root = host.shadowRoot;
    const cont = () => root.querySelector(".lc-chatbot-container");
    if (!cont().classList.contains("is-open")) document.dispatchEvent(new CustomEvent("chatbot:open", { detail: { source: "header" } }));
    await new Promise((r) => setTimeout(r, 800));
    if (!cont().classList.contains("mode-docked")) root.querySelector(".panel-btn")?.click();
    await new Promise((r) => setTimeout(r, 1500));
    const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)]; };
    // the reader's panels: legacy .readerPanel, next [data-panel] or the text column
    const panels = [...document.querySelectorAll(".readerPanel, [data-reader-frame]")].map(r);
    const seg = document.querySelector('[data-ref="Genesis 1:1"], .segment');
    return {
      docked: cont().classList.contains("mode-docked"), open: cont().classList.contains("is-open"),
      chat: r(root.querySelector(".lc-chatbot-panel")), host: r(host), panels, vw: innerWidth,
      overlap: (() => { const c = root.querySelector(".lc-chatbot-panel")?.getBoundingClientRect(); if (!c) return null; return panels.some((p) => p && p[0] < c.x + c.width - 2 && p[0] + p[2] > c.x + 2); })(),
      seg: r(seg), dir: document.documentElement.dir || getComputedStyle(document.body).direction,
      main: r(document.querySelector("#main")),
    };
  });
  const out = {};
  for (const c of cases) {
    await page.setViewportSize({ width: c.w, height: c.h });
    await page.context().clearCookies();
    await page.context().addCookies([
      { name: "interfaceLang", value: c.lang, domain: ".sefaria.org", path: "/" },
      { name: "interfaceLang", value: c.lang, domain: "localhost", path: "/" },
    ]);
    for (const [name, base] of [["legacy", LEGACY], ["next", NEXT]]) {
      await page.goto(base + c.path, { waitUntil: "domcontentloaded" });
      await page.waitForFunction(() => customElements.get("lc-chatbot") && document.querySelector("lc-chatbot")?.shadowRoot?.querySelector(".lc-chatbot-container"), null, { timeout: 30000 }).catch(() => {});
      await page.waitForTimeout(1500);
      out[`${c.id} ${name}`] = await measure();
      await page.screenshot({ path: `${SHOTS}/dock-${c.id}-${name}.png` });
    }
  }
  return out;
}
