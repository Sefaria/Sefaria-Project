import { useState } from "react";
import { useAppNavigate } from "~/features/shared/useAppNavigate";
import { Mount, StaticPageBody } from "../legacy-blocks";
import { NewsletterForm, type Stage } from "./NewsletterForm";
import { EmailExamples, Hero, Testimonials } from "./PageSections";

/**
 * /newsletter (static/js/StaticPages.jsx NewsletterPage, static/js/NewsletterSignUpPage): the header, the sign-up form and, until the
 * form is sent, two example emails (the English interface only) and what readers say about them. Its own chunk: StaticPageRoute.
 *
 * @feature STA-012 Educators, Word-by-Word, newsletter and sponsorship pages
 */
export function NewsletterPage() {
  const navigate = useAppNavigate();
  const [stage, setStage] = useState<Stage>("form");
  return (
    <Mount name="Newsletter">
      <StaticPageBody>
        <Hero />
        <NewsletterForm stage={stage} onStage={setStage} goHome={() => navigate({ to: "/" })} />
        {stage === "form" ? (
          <>
            <EmailExamples />
            <Testimonials />
          </>
        ) : null}
      </StaticPageBody>
    </Mount>
  );
}
