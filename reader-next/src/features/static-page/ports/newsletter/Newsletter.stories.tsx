import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ReactNode } from "react";
import { expect, userEvent, within } from "storybook/test";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { NewsletterList } from "~/lib/newsletter/api";
import { EMPTY_FORM, validate } from "~/lib/newsletter/model";
import { LEGACY_STATIC_CSS } from "~/lib/static-page/legacy-css.gen";
import { Mount, StaticPageBody } from "../legacy-blocks";
import { ConfirmationView, SuccessView, type ConfirmationViewProps } from "./ConfirmationView";
import styles from "./Newsletter.module.css";
import { NewsletterFormView, type NewsletterFormViewProps } from "./NewsletterFormView";
import { Testimonials } from "./PageSections";

/** The newsletter page's steps, inside the frame and scoped legacy CSS of a static page. The lists have no icons: those are the site's files. */
const LISTS: NewsletterList[] = [
  { key: "news", displayName: { en: "Sefaria News & Resources", he: "חדשות ומשאבים" }, icon: null, primary: true },
  { key: "edu", displayName: { en: "Educator Resources", he: null }, icon: null, primary: false },
  { key: "parashah", displayName: { en: "Weekly Parashah Study Companion", he: null }, icon: null, primary: false },
  { key: "updates", displayName: { en: null, he: "עדכונים חדשים מספריא" }, icon: null, primary: false },
];
const none = () => undefined;

function Frame({ children, bare }: { children: ReactNode; bare?: boolean }) {
  const he = useInterfaceLang() === "hebrew";
  const lang = he ? "interface-hebrew" : "interface-english";
  return (
    <>
      <style>{LEGACY_STATIC_CSS}</style>
      <div id="staticContentWrapper" className={lang} data-static-page="newsletter" dir={he ? "rtl" : "ltr"}>
        <div id="content" className={lang}>
          <Mount name="Newsletter">
            <StaticPageBody>{bare ? children : <div className={styles.root}>{children}</div>}</StaticPageBody>
          </Mount>
        </div>
      </div>
    </>
  );
}
const Form = (props: Partial<NewsletterFormViewProps>) => (
  <Frame>
    <NewsletterFormView data={EMPTY_FORM} signedIn={null} lists={LISTS} errors={{}} failure={null} submitting={false} onText={none} onBlur={none} onToggle={none} onMarketing={none} onSubmit={none} {...props} />
  </Frame>
);
const Confirmation = (props: Partial<ConfirmationViewProps>) => (
  <Frame>
    <ConfirmationView email="user1@example.com" lists={LISTS} selected={{ news: true, edu: true }} diff={null} optedOut={false} learningLevel={null} failure={null} submitting={false} onLevel={none} onSave={none} onSkip={none} {...props} />
  </Frame>
);

// @feature STA-012 @feature PRM-016
const meta = { title: "Static pages/Newsletter", parameters: { layout: "fullscreen" } } satisfies Meta;
export default meta;
type Story = StoryObj<typeof meta>;

const phone = { viewport: { value: "mobile" } };
const reader = { email: "user1@example.com" };

export const SignedOut: Story = { render: () => <Form /> };
export const SignedOutPhone: Story = { globals: phone, render: () => <Form data={{ ...EMPTY_FORM, selected: { news: true } }} /> };
export const Invalid: Story = { render: () => <Form errors={validate(EMPTY_FORM, false)} /> };
export const Failed: Story = { render: () => <Form failure={{ key: "newsletter_sign_up_page.generic_error" }} data={{ ...EMPTY_FORM, firstName: "Reader", lastName: "One", email: "user1@example.com", confirmEmail: "user1@example.com", selected: { news: true } }} /> };
export const Submitting: Story = { render: () => <Form submitting data={{ ...EMPTY_FORM, firstName: "Reader", selected: { news: true } }} /> };
export const SignedIn: Story = { render: () => <Form signedIn={reader} data={{ ...EMPTY_FORM, selected: { news: true } }} /> };
export const SignedInNoMarketing: Story = { render: () => <Form signedIn={reader} data={{ ...EMPTY_FORM, selected: { news: true }, wantsMarketingEmails: false }} /> };
export const Confirmed: Story = {
  render: () => <Confirmation />,
  play: async ({ canvasElement }) => {
    // the choices are real radios: the keyboard reaches them
    await userEvent.tab();
    await expect(within(canvasElement).getAllByRole("radio")[0]).toHaveFocus();
  },
};
export const ConfirmedPhone: Story = { globals: phone, render: () => <Confirmation learningLevel={2} /> };
export const PreferencesChanged: Story = { render: () => <Confirmation diff={{ added: ["parashah"], removed: ["edu"] }} /> };
export const OptedOut: Story = { render: () => <Confirmation diff={{ added: [], removed: [] }} optedOut /> };
export const LearningLevelExpired: Story = { render: () => <Confirmation learningLevel={3} failure={{ key: "newsletter_sign_up_page.learning_level_expired" }} /> };
export const Success: Story = { render: () => <Frame><SuccessView /></Frame> };
export const WhatPeopleSay: Story = { render: () => <Frame bare><Testimonials /></Frame> };
