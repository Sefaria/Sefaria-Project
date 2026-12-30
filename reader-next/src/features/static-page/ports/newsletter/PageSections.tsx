/**
 * The parts of /newsletter around the form: the header, the example emails and what readers say (static/js/StaticPages.jsx).
 *
 * @feature STA-012 Educators, Word-by-Word, newsletter and sponsorship pages
 */
import type { CSSProperties } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { bi } from "~/lib/newsletter/strings";
import { asset, Both, GreyBox, H2Block, ResponsiveNBox, Section, SimpleInterfaceBlock } from "../legacy-blocks";
import styles from "./Newsletter.module.css";

export function Hero() {
  const lang = useInterfaceLang() === "hebrew" ? "he" : "en";
  const image = (size: string) => `url("${asset(`/static/img/newsletter-signup-page/newsletter-signup-page-header-${lang}${size}.png`)}")`;
  return (
    <div className={`staticPageHeader ${styles.hero}`} style={{ "--_wide": image(""), "--_phone": image("-mobile") } as CSSProperties}>
      <div className="staticPageBlockInner flexContainer">
        <div className="staticPageHeaderTextBox">
          <h1>
            <Both {...bi("newsletter_sign_up_page.hero_title")} />
          </h1>
          <SimpleInterfaceBlock classes="staticPageHeaderText" {...bi("newsletter_sign_up_page.hero_description")} />
        </div>
      </div>
    </div>
  );
}

const EXAMPLES = [
  {
    title: "Weekly Parashah Study Companion",
    text: [
      "Plug into the rhythm of Torah with our free study guide to the weekly reading. Each guide includes an overview of the Torah portion’s key themes, curated commentaries, and ideas for deeper independent learning.",
      "Over 25,000 learners of all levels use this guide to explore new perspectives, inspire discussion, or prepare sermons and Torah study classes.",
    ],
    color: "var(--sefaria-color-brand)",
    src: "/static/files/email-examples/weekly-parashah-bereshit-email-example.html",
  },
  {
    title: "Timeless Topics",
    text: [
      "Discover the connections between ancient wisdom and contemporary life with this weekly series. Each issue explores Jewish sources on a different everyday theme, drawing from various periods and perspectives in Jewish thought.",
      "Whether you're interested in ethics, philosophy, or practical life guidance, these emails help you explore how Jewish texts speak to timeless questions.",
    ],
    color: "var(--category-talmud-gold)",
    src: "/static/files/email-examples/topics-silence-email-example.html",
  },
];

/** Two of the emails, shown whole. They are in English, so the Hebrew interface leaves the section out. */
export function EmailExamples() {
  if (useInterfaceLang() === "hebrew") return null;
  return (
    <>
      <GreyBox light>
        <H2Block {...bi("newsletter_sign_up_page.email_examples_header")} />
      </GreyBox>
      {EXAMPLES.map(({ title, text, color, src }) => (
        <div className="feature" key={title}>
          <div className="staticPageBlockInner flexContainer">
            <div className="featureText" style={{ borderColor: color }}>
              <div className="featureHeader">
                <h3>
                  <span className="int-en">{title}</span>
                </h3>
              </div>
              <div className="int-en">
                {text.map((p) => (
                  <p key={p}>{p}</p>
                ))}
              </div>
            </div>
            <div className={styles.example}>
              <iframe src={asset(src)} title={title} />
            </div>
          </div>
        </div>
      ))}
    </>
  );
}

/** Different readers in each language. */
const QUOTES = [
  {
    en: "I want to thank you for the great new resource! While I am excited to utilize Sefaria for all my teaching, this new newsletter helped me directly create my latest d’var Torah blog entry, focused on the need for silence. Deeply appreciate all the work y’all do.",
    he: "תודה על כל השפע, החידושים וההתחדשות!",
  },
  {
    en: "The Sefaria Parashah weekly series has been an invaluable resource to ground me in the weekly rhythm of the Torah cycle and to prepare me for the weekly Torah study at my synagogue. I look forward to receiving the email every Monday, so that I know I am on track in the Torah cycle. The summary, the commentaries, and the reflection questions are super helpful for letting me deepen my thoughts for the group study.",
    he: "הדף מהקישור המצורף הוא יפה וודאי שניתן לקחת משם גם לימינו שלנו. אשמח להשתמש בחומרים אילו בכיתה שלי.",
  },
  {
    en: "Finding time to study and learn can be very difficult when time is limited and direction difficult. I have found the material sent out each week very helpful in both getting me to study/learn and giving my learning direction by sending topics and useful links to materials and sources",
    he: "ממש מרגש ונוגע, הבאתם עם הרבה מגוון ונגיעות, תודה רבה.",
  },
  { en: "I look forward to receiving these emails each week to kick off my Torah study and explore new and refreshing topics", he: "תודה על המייל המתומצת, והעיון בתוב" },
];

export function Testimonials() {
  const lang = useInterfaceLang() === "hebrew" ? "he" : "en";
  return (
    <div className={styles.testimonials}>
      <H2Block {...bi("newsletter_sign_up_page.testimonials_header")} />
      <Section>
        <ResponsiveNBox
          threshold2={Number.POSITIVE_INFINITY}
          threshold3={Number.POSITIVE_INFINITY}
          content={QUOTES.map((quote) => (
            <div className={styles.quote} key={quote.en}>
              <img src={asset(`/static/img/newsletter-signup-page/quote-${lang}.svg`)} alt="" />
              <div className={lang === "he" ? "int-he" : "int-en"}>{quote[lang]}</div>
            </div>
          ))}
        />
      </Section>
    </div>
  );
}
