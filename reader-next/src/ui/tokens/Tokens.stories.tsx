import type { Meta, StoryObj } from "@storybook/react-vite";

const meta = {
  title: "Foundations/Tokens",
  parameters: { layout: "padded", docs: { description: { component: "Design tokens ported from the old client. Switch Theme in the toolbar." } } },
} satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;

/** Each category and the token that colours it: Sefaria/design-system's --category-* names, and the reader's own for Sheets. */
const CATEGORIES: [string, string][] = [
  ["Tanakh", "--category-tanakh-teal"], ["Commentary", "--category-commentary-blue"], ["Mishnah", "--category-mishnah-blue"],
  ["Talmud", "--category-talmud-gold"], ["Midrash", "--category-midrash-green"], ["Halakhah", "--category-halakhah-red"],
  ["Kabbalah", "--category-kabbalah-purple"], ["Liturgy", "--category-liturgy-rose"], ["Jewish Thought", "--category-philosophy-purple"],
  ["Tosefta", "--category-taanitic-green"], ["Chasidut", "--category-chasidut-green"], ["Musar", "--category-mussar-purple"],
  ["Responsa", "--category-responsa-red"], ["Second Temple", "--category-apocrypha-pink"], ["Modern Commentary", "--category-modern-works-blue"],
  ["Reference", "--category-reference-orange"], ["Targum", "--category-essay-links-green"], ["Sheets", "--sefaria-cat-sheets"],
];
const SURFACES = ["--surface-page", "--sefaria-color-surface-subtle", "--surface-subtle", "--surface-selected-accent", "--surface-hover-accent", "--action-primary", "--sefaria-color-link", "--feedback-error-text", "--sefaria-color-success"];
const SPACES = ["--spacing-xsmall", "--spacing-small", "--spacing-medium", "--spacing-large", "--spacing-xlarge", "--spacing-2xlarge", "--sefaria-space-8", "--spacing-5xlarge", "--sefaria-space-12"];

const swatch = { display: "grid", gap: 4, fontSize: 12 } as const;

export const Colors: Story = {
  render: () => (
    <div style={{ display: "grid", gap: 24 }}>
      <section>
        <h3>Category palette</h3>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))", gap: 12 }}>
          {CATEGORIES.map(([c, token]) => (
            <div key={c} style={swatch}>
              <div style={{ height: 40, borderRadius: 6, background: `var(${token})` }} />
              {c}
            </div>
          ))}
        </div>
      </section>
      <section>
        <h3>Surfaces &amp; interaction</h3>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))", gap: 12 }}>
          {SURFACES.map((s) => (
            <div key={s} style={swatch}>
              <div style={{ height: 40, borderRadius: 6, border: "1px solid var(--sefaria-color-border)", background: `var(${s})` }} />
              {s}
            </div>
          ))}
        </div>
      </section>
    </div>
  ),
};

export const Typography: Story = {
  render: () => (
    <div style={{ display: "grid", gap: 16, maxWidth: 640 }}>
      <div style={{ fontFamily: "var(--global-font-family-serif-en)", fontSize: "var(--sefaria-reader-body-en)" }}>
        English text face: When God began to create heaven and earth
      </div>
      <div lang="he" dir="rtl" style={{ fontFamily: "var(--global-font-family-serif-he)", fontSize: "calc(var(--sefaria-reader-body-en) * var(--sefaria-reader-body-he-ratio))" }}>
        בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ
      </div>
      <div style={{ fontFamily: "var(--global-font-family-sans-en)" }}>UI sans (English): Texts · Topics · Donate</div>
      <div lang="he" dir="rtl" style={{ fontFamily: "var(--global-font-family-sans-he)" }}>ממשק (עברית): מקורות · נושאים · תרומה</div>
    </div>
  ),
};

export const Spacing: Story = {
  render: () => (
    <div style={{ display: "grid", gap: 6 }}>
      {SPACES.map((n) => (
        <div key={n} style={{ display: "flex", alignItems: "center", gap: 12, fontSize: 12 }}>
          <code style={{ width: 160 }}>{n}</code>
          <div style={{ height: 12, width: `var(${n})`, background: "var(--action-primary)" }} />
        </div>
      ))}
    </div>
  ),
};
