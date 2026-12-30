import { defineConfig } from "astro/config";
import starlight from "@astrojs/starlight";

const site = "https://unidroid-ai.github.io";
const base = "/FTBench";

export default defineConfig({
  site,
  base,
  trailingSlash: "always",
  devToolbar: { enabled: false },
  integrations: [
    starlight({
      title: "FTBench",
      description: "Isolated, reproducible Isaac Lab evaluation for robot policies.",
      disable404Route: true,
      customCss: ["./src/styles/fonts.css", "./src/generated/tokens.css", "./src/styles/starlight.css"],
      components: {
        Header: "./src/components/starlight/Header.astro",
        MobileMenuFooter: "./src/components/starlight/MobileMenuFooter.astro",
        PageTitle: "./src/components/starlight/PageTitle.astro",
        Sidebar: "./src/components/starlight/Sidebar.astro",
        ThemeProvider: "./src/components/starlight/ThemeProvider.astro",
        ThemeSelect: "./src/components/starlight/ThemeSelect.astro",
      },
      head: [
        { tag: "meta", attrs: { property: "og:image", content: `${site}${base}/og/docs.png` } },
        { tag: "meta", attrs: { name: "theme-color", content: "#141311" } },
      ],
      favicon: "/favicon.svg",
      expressiveCode: { themes: ["vitesse-dark"], defaultProps: { frame: "none" }, styleOverrides: { borderRadius: "6px", borderWidth: "0px", codeBackground: "var(--bg-0)", codeFontSize: ".9375rem", codeLineHeight: "1.65", codePaddingBlock: "1.1rem", frames: { terminalBackground: "var(--bg-0)", terminalTitlebarBackground: "var(--bg-0)", terminalTitlebarBorderBottomColor: "var(--bg-0)", frameBoxShadowCssValue: "none" } } },
      sidebar: [
        { label: "Get started", items: [{ label: "Overview", link: "/docs/" }, "docs/start/install", "docs/start/first-run", "docs/start/read-a-report"] },
        { label: "Concepts", items: ["docs/concepts/suites", "docs/concepts/isolation", "docs/concepts/reproducibility"] },
        { label: "Guides", items: ["docs/guides/policies", "docs/guides/compare", "docs/guides/submit", "docs/guides/troubleshooting"] },
        { label: "Reference", items: ["docs/reference/cli", "docs/reference/files", "docs/reference/exit-codes"] },
        { label: "Project", items: ["docs/project/contributing", "docs/project/changelog"] },
      ],
    }),
  ],
});
