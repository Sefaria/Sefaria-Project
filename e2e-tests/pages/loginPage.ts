import { Page, expect } from "@playwright/test";
import { LANGUAGES, testUser, t } from "../globals";
import { AUTH_LABELS } from "../constants";
import { HelperBase } from "./helperBase";
import { changeLanguage, clickContinueWithEmail } from "../utils";

export class LoginPage extends HelperBase{
    constructor(page: Page, language: string){
        super(page, language)
    }

    // /login lands on AuthPage's ChooseView before the email/password form
    // exists — see clickContinueWithEmail in utils.ts (shared with SignUpPage).
    async clickContinueWithEmail() {
        await clickContinueWithEmail(this.page, this.language);
    }

    async loginAs( user: { email: string; password: string }) {
        await this.submitEmailLogin(user);

        // await for the page to load after login
        await this.page.waitForLoadState('domcontentloaded');
        await changeLanguage(this.page, this.language);
    }

    /**
     * Logs in with email and password from the login page and leaves the redirect to the caller (loginAs also
     * re-applies the interface language afterwards, which a flow that lands on its own page does not want).
     */
    async submitEmailLogin( user: { email: string; password: string }) {
        const _loginHE = async () => {
            await this.clickContinueWithEmail();
            await this.page.getByLabel('דוא״ל').fill(user.email);
            await this.page.getByLabel('סיסמה').fill(user.password);
            await this.page.getByRole('button', { name: 'התחברות' }).click();
        }
        const _loginEN = async () => {
            await this.clickContinueWithEmail();
            await this.page.getByLabel('Email Address').fill(user.email);
            await this.page.getByLabel('Password').fill(user.password);
            await this.page.getByRole('button', { name: /^Log in$/i }).click();
        }

        if (this.language === LANGUAGES.HE) {
            await _loginHE();
        } else {
            await _loginEN();
        }
    }

    /** The email sign-up form (AuthPage's RegisterView) is shown. */
    async expectEmailSignupFormShown(): Promise<void> {
        const label = AUTH_LABELS.FIRST_NAME[this.language === LANGUAGES.HE ? LANGUAGES.HE : LANGUAGES.EN];
        await expect(this.page.getByPlaceholder(label)).toBeVisible({ timeout: t(15000) });
    }

    /** The email sign-up form is gone (e.g. after Back). */
    async expectEmailSignupFormGone(): Promise<void> {
        const label = AUTH_LABELS.FIRST_NAME[this.language === LANGUAGES.HE ? LANGUAGES.HE : LANGUAGES.EN];
        await expect(this.page.getByPlaceholder(label)).toBeHidden({ timeout: t(15000) });
    }

}
