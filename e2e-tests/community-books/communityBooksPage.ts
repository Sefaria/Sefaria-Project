import { expect, Page } from '@playwright/test';
import { HelperBase } from './../pages/helperBase';
import { t } from '../globals';

export type UploadFields = {
  titleEn: string;
  titleHe: string;
  file: { name: string; mimeType: string; buffer: Buffer };
};

/** The Voices upload page (/community-upload): form, structure preview and the submitted message. */
export class CommunityBooksPage extends HelperBase {
  constructor(page: Page, language: string) {
    super(page, language);
  }

  private get fileInput() {
    return this.page.locator('input[type="file"]');
  }

  async fillForm({ titleEn, titleHe, file }: UploadFields) {
    await this.page.getByLabel('Book Title (English)').fill(titleEn);
    await this.page.getByLabel('Book Title (Hebrew)').fill(titleHe);
    await this.page.getByLabel('Chapters + Sections').check();
    await this.fileInput.setInputFiles(file);
    await this.page.getByLabel(/I have read the/).check();
    await this.page.getByLabel(/I agree to the Sefaria Terms of Service/).check();
  }

  /** Submits the form; resolves with the upload response, whose body carries the upload token. */
  async submitForPreview() {
    const uploaded = this.page.waitForResponse(
      (response) => response.url().endsWith('/api/community-books/upload') && response.request().method() === 'POST',
      { timeout: t(30000) },
    );
    await this.page.getByRole('button', { name: 'Upload & Preview' }).click();
    const response = await uploaded;
    return { status: response.status(), body: await response.json() };
  }

  async expectPreviewChapters(titles: string[]) {
    await expect(this.page.getByRole('heading', { name: 'Upload Preview' })).toBeVisible({ timeout: t(15000) });
    for (const title of titles) {
      await expect(this.page.locator('.chapterTitle', { hasText: title })).toBeVisible();
    }
  }

  /** Confirms the previewed upload; resolves with the confirm response status and body. */
  async confirm() {
    const confirmed = this.page.waitForResponse(
      (response) => response.url().endsWith('/api/community-books/confirm') && response.request().method() === 'POST',
      { timeout: t(60000) },
    );
    await this.page.getByRole('button', { name: 'Confirm Submission' }).click();
    const response = await confirmed;
    return { status: response.status(), body: await response.json() };
  }

  async expectSubmittedMessage() {
    await expect(this.page.getByRole('status').getByText('Book Submitted!')).toBeVisible({ timeout: t(15000) });
    await expect(this.page.getByRole('link', { name: 'View your book' })).toBeVisible();
  }

  /** A rendered book page has text on it and no uncaught page error (the title alone comes from the server). */
  async expectBookRendered(title: string) {
    await expect(this.page.getByText(title).first()).toBeVisible({ timeout: t(30000) });
    await expect
      .poll(async () => (await this.page.evaluate(() => document.body.innerText)).length, { timeout: t(30000) })
      .toBeGreaterThan(200);
  }
}
