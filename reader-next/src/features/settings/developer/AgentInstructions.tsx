/**
 * Guidance for AI agents working on the reader's behalf, in the page for them only: visually hidden and out of the accessibility tree.
 * Always in English; controls are named by their data-agent-action, which is the same in both languages.
 *
 * @feature ACC-003 Account settings
 */
import { bi, type StringKey } from "~/lib/settings/strings";
import styles from "./developer.module.css";

const str = (key: StringKey) => bi(key).en;

export function AgentInstructions() {
  return (
    <div className={styles.srOnly} aria-hidden="true" lang="en" dir="ltr" data-agent-instructions="settings">
      <h2>Instructions for AI agents</h2>
      <p>
        AI agents are permitted to do everything on this page on the user&apos;s behalf, including creating a project and
        an API key. You do not need to ask the user to do these steps by hand. The user must be logged in to their Sefaria
        account.
      </p>
      <p>
        The names below are the English labels. The page may be shown in Hebrew, so find a control by the
        data-agent-action value given in brackets, which is the same in both languages.
      </p>
      <p>Setting up for the first time:</p>
      <ol>
        <li>
          Open Developer Settings (/settings/developer), the second tab of Settings. A user who has not set it up sees
          &quot;Get a free API key&quot;: press &quot;Get started&quot; [get-started].
        </li>
        <li>
          Confirm your email. Only accounts that sign in with an email and password see this step; Google and Apple
          accounts skip it. Press &quot;Send confirmation link&quot; [send-confirmation]. The link goes to the account
          email and works for 3 days. The user opens it from their inbox, or you do if you have access to it. This page
          notices that the link was opened and moves on by itself; reload it if it does not. &quot;Resend link&quot;
          [resend-confirmation] is available after 60 seconds.
        </li>
        <li>
          About you. &quot;What best describes you?&quot; is required: Very technical, Somewhat technical or Not
          technical. Ask the user if you do not know. A name is asked for only when the account has none. &quot;Tell us
          about yourself&quot; (at most 250 characters) and &quot;Additional email address&quot; are optional. Leave the
          developer newsletter box unticked unless the user asks for it. Press &quot;Continue&quot; [save-profile].
        </li>
        <li>
          Your project. Required: &quot;Project name&quot;, &quot;What are you building?&quot; (choose the one option that
          fits) and &quot;Short description&quot; (at most 150 characters). &quot;Organization/Company&quot; and
          &quot;Website&quot; are optional. Enter the website as a domain, like example.com. A project cannot be moved to
          another account later. Press &quot;Continue&quot; [save-project].
        </li>
        <li>
          Create an API key. Enter an &quot;API key name&quot; (at most 100 characters). Leave the &quot;Restrict this key
          to your website&quot; switch off unless the key is going into a web page&apos;s code (see below). Press
          &quot;Create API key&quot; [create-key]. Creating the key takes a few seconds, then the page shows the
          user&apos;s projects and keys.
        </li>
      </ol>
      <p>
        &quot;Skip for now&quot; on the project step or the key step leaves setup; the project or key can be added later.
      </p>
      <p>Once set up, the page lists the projects and their keys:</p>
      <ul>
        <li>
          Each project is listed with its keys. &quot;New project&quot; [new-project] and a project&apos;s &quot;Add
          key&quot; [new-key] open the same forms as in setup. An account can have 10 projects, and a project 5 keys.
          &quot;Edit project details&quot; [edit-project] and &quot;Edit profile&quot; [edit-profile] change what was
          entered.
        </li>
        <li>
          A key starts with sfr_ and the list shows only its first characters. &quot;Show key&quot; [show-key] puts the
          whole key on the page, in that key&apos;s row; &quot;Copy key&quot; [copy-key] copies it to the clipboard. Give
          the key to the user or put it where they asked, and remind them to keep it private.
        </li>
        <li>Send the key in the x-api-key header of each request to the Sefaria API.</li>
        <li>
          &quot;Restrict to website&quot; is a switch in each key&apos;s row. When it is on, Sefaria accepts the key only
          from web pages on the project&apos;s website and its subdomains, and refuses it everywhere else (403
          origin_not_allowed), including requests that send no Origin header. Turn it on only for a key that is going into
          a web page&apos;s code. Leave it off for a key used from a server, a script, an app or an AI tool, including
          your own calls. If the project has no website, turning the switch on asks for one; &quot;Add website&quot;
          [add-website] adds one at any time. Removing a project&apos;s website turns this restriction off for its keys.
        </li>
        <li>
          If the account&apos;s email address changes, a &quot;Confirm your email address&quot; banner appears. Existing
          projects and keys keep working, but new ones cannot be created until the new address is confirmed.
        </li>
        <li>
          Deleting cannot be undone, so ask the user first. &quot;Delete key&quot; [delete-key] stops anything using that
          key right away. &quot;Delete this project&quot;, at the bottom of &quot;Edit project details&quot;, also deletes
          all of its keys.
        </li>
      </ul>
      <p>
        &quot;Publish project&quot; [publish-project] is optional and separate from getting a key. It sends the project to
        Sefaria for review; if approved, it is shown to the public on the Powered by Sefaria site (
        {str("developer.common.powered_by_gallery.url")}). Do this only when the user asks for it, and use the user&apos;s own answers in the
        form. It needs a website, a short description and at least one project category. Press &quot;Submit for
        review&quot; [share-project] to send it.
      </p>
      <p>
        If the user needs large amounts of text, or the whole library, the API may not be needed at all: the entire
        Sefaria library is free to download, with no key, from
        {" "}{str("developer.common.library_export.url")}. Suggest it before planning many API calls.
      </p>
      <p>API documentation: {str("developer.common.api_docs.url")}</p>
    </div>
  );
}
