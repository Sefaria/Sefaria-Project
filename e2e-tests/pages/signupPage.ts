import { Page, expect } from "@playwright/test"
import { LANGUAGES, t } from "../globals"
import { HelperBase } from "./helperBase"
import { clickContinueWithEmail } from "../utils"

// Google's public test key: its captcha accepts everyone. https://developers.google.com/recaptcha/docs/faq
const CAPTCHA_TEST_KEY = '6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI';

export class SignUpPage extends HelperBase{
    constructor(page: Page, language: string){
        super(page, language)
    }

    // /register lands on AuthPage's ChooseView before the RegisterView form
    // exists — see clickContinueWithEmail in utils.ts (shared with LoginPage).
    async clickContinueWithEmail() {
        await clickContinueWithEmail(this.page, this.language);
    }

    // This class will be good to validate error messages associated with sign-up.
    // RegisterView (static/js/auth/RegisterView.jsx) has no educator checkbox.
    async fillNewUser(email: string, password: string, firstName: string, lastName: string){
        const labels = this.language === LANGUAGES.HE
            ? { email: 'דוא״ל', password: 'סיסמה', first: 'שם פרטי', last: 'שם משפחה' }
            : { email: 'Email Address', password: 'Password', first: 'First Name', last: 'Last Name' };
        await this.page.getByLabel(labels.email).fill(email)
        await this.page.getByLabel(labels.password).fill(password)
        await this.page.getByLabel(labels.first).fill(firstName)
        await this.page.getByLabel(labels.last).fill(lastName)
    }

    /**
     * Really creates an account, with an address that can't get mail, and waits for the page it leads to.
     * Only where the site uses Google's test captcha, so never on a site with real readers.
     */
    async signUpNewReader(): Promise<void> {
        await this.clickContinueWithEmail(); // returns once the page's code is running, so the key is known
        const key = await this.page.evaluate(() => (window as any).Sefaria?.recaptchaSiteKey);
        if (key !== CAPTCHA_TEST_KEY) {
            throw new Error("Signing up needs a site with Google's test captcha key (build/ci/local_settings_e2e.py)");
        }
        const unique = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
        await this.fillNewUser(`playwright+sign-up-${unique}@sefaria-e2e.test`, `Pw-${unique}-e2e!`, 'Playwright', 'Reader');
        const captcha = this.page.frameLocator('#auth-captcha-slot iframe[title="reCAPTCHA"]').getByRole('checkbox');
        await captcha.click({ timeout: t(20000) });
        await expect(captcha).toBeChecked({ timeout: t(20000) });
        await this.page.locator('#register-form button.auth-primary').click();
        await expect(this.page).not.toHaveURL(/\/register(\?|$)/, { timeout: t(30000) });
    }
}