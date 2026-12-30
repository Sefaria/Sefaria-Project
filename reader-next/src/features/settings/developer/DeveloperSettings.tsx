/**
 * Developer Settings, the second tab of Settings: setting up (confirm the email, About you, a project, a key), then the projects and
 * their keys, and publishing a project to Powered by Sefaria. This file picks the step or screen from the server's state and where the
 * visit is; the steps themselves are in the files beside it.
 *
 * @feature ACC-003 Account settings
 */
import { useRouter } from "@tanstack/react-router";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { langCode, useInterfaceLang } from "~/lib/i18n/interface-lang";
import { developerAnalytics, setupStatus, signInMethod } from "~/lib/settings/developer/analytics";
import {
  accountVerified, canAddProject, createKey, createProject, deleteProject, enableDeveloper, linkLive, saveProfile, setKeyRestriction, updateProject, withWebsite,
  type DeveloperProfile, type DeveloperProject, type DeveloperState, type ProjectBody,
} from "~/lib/settings/developer/api";
import { keyFailure } from "~/lib/settings/developer/errors";
import { AgentInstructions } from "./AgentInstructions";
import { ConfirmEmail } from "./confirm-email";
import { SetupDrafts } from "./drafts";
import { Home } from "./home";
import { PublishIcon } from "./icons";
import { KeyForm, Waiting, type KeyOptions } from "./key-form";
import type { FreshKey } from "./keys-table";
import { EditProject, NewProject } from "./project-steps";
import { PublishForm, Submitted } from "./publish";
import { ResourceLinks, scrollToTop } from "./step";
import type { View } from "./steps";
import { AccountProvider, T } from "./text";
import { Tip, TipWrap, useIsPhone } from "./tips";
import { useDeveloperState, type DeveloperStore, type Status } from "./use-developer-state";
import { useFocusReturn } from "./use-focus-return";
import { usePlace } from "./use-place";
import { AboutYou, Welcome } from "./welcome";
import styles from "./developer.module.css";

export type { DeveloperState } from "~/lib/settings/developer/api";

export interface DeveloperTabProps {
  /** The state the settings page loaded with. Null: this asks for it. */
  initial: DeveloperState | null;
  /** The project in the address (/settings/developer/projects/<id>). The home shows every project, so nothing here depends on it, as on the old page. */
  projectId: string | null;
  account: { email: string; fullName: string };
  onProjectChange: (id: string | null) => void;
  /** The reader is no longer logged in: everything here is already cleared. */
  onSessionEnded: () => void;
  /** Goes up when the reader clicks the Developer tab while on it: back to the tab's home. */
  homeSignal: number;
  /** The account's connected logins, for the sign_in_method analytics property. */
  socialProviders?: readonly string[];
}

/** The "Creating your key" screen stays up at least this long. */
const KEY_SETUP_MS = 4000;

/** `imageUrl` is the reader's profile picture; without one the profile card shows their initials. */
export function DeveloperSettings({ initial, account, onSessionEnded, homeSignal, socialProviders, imageUrl }: DeveloperTabProps & { imageUrl?: string }) {
  const store = useDeveloperState(initial, onSessionEnded);
  const { email, fullName } = account;
  const person = useMemo(() => ({ email, fullName, imageUrl }), [email, fullName, imageUrl]);
  const flowId = useFlow(store.status, store.state, homeSignal, socialProviders);
  if (store.status === "ended") return null;
  return (
    <AccountProvider value={person}>
      {store.status === "ready" ? (
        <Developer store={store} homeSignal={homeSignal} flowId={flowId} />
      ) : (
        <div className={styles.page}>
          {store.status === "failed" ? <p className={styles.warning} role="alert"><T k="developer.errors.session_check_failed.error" /></p> : null}
        </div>
      )}
      <AgentInstructions />
    </AccountProvider>
  );
}

const SETTINGS_PATH = /^\/settings(\/|$)/;

/** One analytics flow per visit to the tab: a click on the tab, or a return from the back/forward cache, starts another. */
function useFlow(status: Status, state: DeveloperState, homeSignal: number, socialProviders?: readonly string[]): string | null {
  const router = useRouter();
  const [flowId, setFlowId] = useState<string | null>(null);
  // while the tab opens, the router still remembers the page the reader is coming from
  const [fromTab] = useState(() => {
    const from = router.state.resolvedLocation?.pathname;
    return !!from && from !== router.state.location.pathname && SETTINGS_PATH.test(from);
  });
  const ready = status === "ready";
  const now = useRef({ state, socialProviders });
  useEffect(() => void (now.current = { state, socialProviders }));
  const seenSignal = useRef(homeSignal);
  const first = useRef(true);
  useEffect(() => {
    if (!ready) return setFlowId(null);
    const again = seenSignal.current !== homeSignal;
    seenSignal.current = homeSignal;
    if (again || (first.current && fromTab)) developerAnalytics.setNextSource("developer_tab");
    first.current = false;
    developerAnalytics.endFlow("developer_tab"); // nothing unless the tab was clicked again
    const { state: s, socialProviders: providers } = now.current;
    if (providers) developerAnalytics.setSignInMethod(signInMethod(providers));
    else if (!s.ssoConnected) developerAnalytics.setSignInMethod("email");
    setFlowId(developerAnalytics.startFlow(undefined, { setup_status: setupStatus(s) }));
  }, [ready, homeSignal, fromTab]);
  useEffect(() => () => developerAnalytics.endFlow(SETTINGS_PATH.test(router.latestLocation.pathname) ? "account_tab" : "navigated"), [router]);
  return flowId;
}

/**
 * step_started: once per step shown, again on returning to it, and for the step on screen when a new flow starts. Sent a tick after the
 * render and only if the screen is still shown: between a save's answer and the next step the home renders for a frame. `step` null (a
 * loader) isn't a step, so a failed key returning to its form isn't a new visit.
 */
function useStepStarted(flowId: string | null, step: string | null) {
  const last = useRef<{ flowId: string | null; step: string | null }>({ flowId: null, step: null });
  useEffect(() => {
    if (!flowId || !step || (last.current.flowId === flowId && last.current.step === step)) return;
    const timer = setTimeout(() => {
      last.current = { flowId, step };
      developerAnalytics.stepStarted(step);
    }, 0);
    return () => clearTimeout(timer);
  }, [flowId, step]);
}

/** What was typed in setup. Outside the component, so a look at another settings tab doesn't lose it; cleared when setup is left. */
const drafts = new SetupDrafts();

function Developer({ store, homeSignal, flowId }: { store: DeveloperStore; homeSignal: number; flowId: string | null }) {
  const { state, run } = store;
  const router = useRouter();
  const lang = langCode(useInterfaceLang());
  const pageRef = useRef<HTMLDivElement>(null);
  const toTop = () => scrollToTop(pageRef.current?.firstElementChild);
  /** The Powered by site's link (?share), and Continue on the email-confirmed page (?continue): how the page was opened. */
  const [arrived] = useState(() => {
    const { search } = router.state.location;
    return { share: "share" in search, resume: "continue" in search };
  });
  const { place, go } = usePlace({ startAtSetup: arrived.resume, homeSignal, onMoved: toTop });
  const { view, started } = place;
  const [sentHere, setSentHere] = useState(false);
  const [freshKey, setFreshKey] = useState<FreshKey | null>(null);
  const [freshProjectId, setFreshProjectId] = useState<string | null>(null);

  // Once set up, developer settings stay open: after an email change the projects and keys stay, and new ones wait for the new address.
  const developerOn = state.developerEnabled && (accountVerified(state) || !!state.profile);
  const settledIn = developerOn && !!state.profile;
  const needConfirm = !developerOn && !accountVerified(state);
  useFocusReturn(pageRef, !view);
  useEffect(() => {
    if (!started && !view) drafts.clear();
  }, [started, view]);

  // ?share with a profile opens the publish form; before that, setup runs first and ends there
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    const inHistory = !!(router.history.location.state as { devView?: unknown }).devView;
    if (arrived.share && settledIn && !inHistory) go({ view: { screen: "share", fromLink: true } });
  }, [arrived, settledIn, go, router]);

  const setView = (next: View | null) => go({ view: next });
  const open = (next: View) => {
    setView(next);
    toTop();
  };
  const home = () => {
    drafts.clear();
    setView(null);
    toTop();
  };
  const toWelcome = () => {
    go({ started: false });
    toTop();
  };

  // `advance` is called when the reader acts and its answer once the save worked, before the next screen opens, so step_completed always
  // comes before the next step_started and names the step it was sent from
  const { track, clicked, stepCompleted, currentStep } = developerAnalytics;
  const advance = () => {
    const step = currentStep();
    return () => stepCompleted("submitted", step);
  };
  const back = (fn: () => void) => () => {
    clicked("back");
    fn();
  };
  const cancel = (fn: () => void) => () => {
    clicked("cancel");
    fn();
  };
  const skip = (fn: () => void) => () => {
    stepCompleted("skipped");
    drafts.clear();
    fn();
  };
  const quiet = { quiet: true };

  const profileSaved = (profile: DeveloperProfile) => run(track(saveProfile(profile), "profile_saved", { itemType: "profile" }), quiet);
  const projectCreated = async (body: ProjectBody, action: "project_created" | "project_submitted" = "project_created") => {
    const { projectId } = await run(track(createProject(body), action, { itemType: "project", itemId: (d) => d.projectId }), quiet);
    setFreshProjectId(projectId);
    return projectId;
  };
  const projectSaved = (id: string, body: ProjectBody, action: "project_updated" | "project_submitted" | "website_added" = "project_updated") =>
    run(track(updateProject(id, body), action, { itemType: "project", itemId: id }), quiet);
  /** A step's save, then its next screen. */
  const submit = async <V,>(save: () => Promise<V>, next: (value: V) => void) => {
    const done = advance();
    const value = await save();
    done();
    next(value);
  };

  /** Makes a key, keeping the loader up long enough, then goes on with it marked as new. A failure opens the form again. */
  const makeKey = async (project: DeveloperProject, label: string, { restrict, websiteUrl }: KeyOptions, next: () => void) => {
    const form = view;
    const done = advance(); // once the key comes back, not when the loader ends
    const minimum = new Promise((resolve) => setTimeout(resolve, KEY_SETUP_MS));
    setView({ screen: "wait", projectId: project.id, inSetup: form?.inSetup, withConfirm: confirmStep });
    try {
      // a website typed in the key form is saved to the project first, so the key can be limited to it
      if (websiteUrl) await projectSaved(project.id, withWebsite(project, websiteUrl), "website_added");
      const { keyId, keyValue } = await run(track(createKey(project.id, label), "key_created", { itemType: "key", itemId: (d) => d.keyId, attributes: { limited_to_website: restrict } }), quiet);
      if (restrict) await run(track(setKeyRestriction(keyId, true), "key_restricted", { itemType: "key", itemId: keyId }), quiet);
      done();
      await minimum;
      setFreshKey({ id: keyId, value: keyValue ?? null });
      next();
    } catch (err) {
      if (form) setView({ ...form, keyFailure: keyFailure(err, lang), keyLabel: label });
    }
  };

  // Email sign-ups keep "Confirm your email" as step 1 after confirming, so About you reads "Step 2 of 4". Google and Apple skip it.
  const confirmStep = needConfirm || !!view?.withConfirm || !state.ssoConnected;
  const dots = (step: 0 | 1 | 2) => ({ at: step + (confirmStep ? 1 : 0), of: confirmStep ? 4 : 3 });
  const setup = (screen: View["screen"], projectId?: string, extra?: Partial<View>): View => ({ screen, projectId, inSetup: true, withConfirm: confirmStep, ...extra });
  const project = view?.projectId ? state.projects.find((p) => p.id === view.projectId) : undefined;

  /** The step on screen and its name in analytics. */
  const screen = (): [step: string | null, body: ReactNode] => {
    if (!settledIn) {
      if (!started) {
        const start = () => {
          clicked("get_started");
          stepCompleted("submitted");
          go({ started: true });
          toTop();
        };
        return ["welcome", <Welcome key="welcome" withConfirm={needConfirm} confirmDone={!needConfirm && confirmStep} share={arrived.share} onStart={start} />];
      }
      if (needConfirm) {
        const sent = sentHere || linkLive(state.confirmationSentAt);
        const onSent = () => {
          if (!sent) stepCompleted("submitted", "confirm_email");
          setSentHere(true);
        };
        return [sent ? "confirm_email_sent" : "confirm_email", <ConfirmEmail key="confirm" sentAt={state.confirmationSentAt} sent={sent} run={run} dots={{ at: 0, of: 4 }} onSent={onSent} onBack={back(toWelcome)} />];
      }
      const save = async (profile: DeveloperProfile) => {
        if (!developerOn) await run(track(enableDeveloper(), "developer_enabled"), quiet);
        await profileSaved(profile);
      };
      return ["about_you", <AboutYou key="first" dots={dots(0)} onCancel={cancel(toWelcome)} onSave={(p) => submit(() => save(p), () => setView(setup("setupProject")))} />];
    }
    if (view?.screen === "profile") {
      return ["edit_profile", <AboutYou key="edit" edit initial={state.profile} onCancel={cancel(home)} onSave={(p) => submit(() => profileSaved(p), home)} />];
    }
    if (view?.screen === "setupProfile") {
      // with a project already made, setup goes on to editing it, never to creating another
      const next = () => setView(view.projectId ? setup("setupProjectEdit", view.projectId) : setup("setupProject"));
      return ["about_you", <AboutYou key="again" dots={dots(0)} initial={state.profile} onSave={(p) => submit(() => profileSaved(p), next)} />];
    }
    if (view?.screen === "setupProject") {
      return [
        "project",
        <NewProject
          key="setup"
          dots={dots(1)}
          inFlow
          drafts={drafts}
          second={<T k="developer.common.skip.button" />}
          onBack={back(() => setView(setup("setupProfile")))}
          onSecond={skip(() => (arrived.share ? open({ screen: "share", fromLink: true }) : home()))}
          // from the Powered by link there is no key step: straight to sharing
          onCreate={(body) => submit(() => projectCreated(body), (id) => setView(arrived.share ? setup("share", id, { fromLink: true }) : setup("setupKey", id)))}
        />,
      ];
    }
    if (view?.screen === "newproj" || view?.screen === "firstkey") {
      return [
        "new_project",
        <NewProject
          key="new"
          title={<T k="developer.home.new_project.button" />}
          second={<T k="developer.common.cancel.button" />}
          onBack={back(home)}
          onSecond={cancel(home)}
          onCreate={(body) => submit(() => projectCreated(body), (id) => setView({ screen: "projectKey", projectId: id }))}
        />,
      ];
    }
    if (view?.screen === "wait") return [null, <Waiting key="wait" dots={view.inSetup ? dots(2) : null} />];
    if (view?.screen === "share" && (project || view.fromLink)) {
      const leave = () => (view.inSetup && project ? setView(setup("setupProjectEdit", project.id)) : home());
      const send = async (profile: DeveloperProfile, body: ProjectBody, isNew: boolean) => {
        await profileSaved(profile);
        // a project new to this form is created and submitted in one call, reported as submitted
        if (isNew || !project) return projectCreated(body, "project_submitted");
        await projectSaved(project.id, body, "project_submitted");
        return project.id;
      };
      return [
        "publish_form",
        <PublishForm
          key="share"
          project={project ?? null}
          projects={state.projects}
          canAddNew={canAddProject(state)}
          onPickProject={(id) => setView({ screen: "share", projectId: id ?? undefined, fromLink: true })}
          profile={state.profile}
          dots={view.inSetup ? dots(2) : null}
          onBack={back(leave)}
          onCancel={cancel(leave)}
          onSubmit={(profile, body, isNew) => submit(() => send(profile, body, isNew), (id) => setView({ screen: "submitted", projectId: id }))}
        />,
      ];
    }
    if (view && project) {
      const { id } = project;
      const { keyFailure: failure, keyLabel: initialLabel } = view;
      switch (view.screen) {
        case "setupProjectEdit":
          return [
            "project",
            <EditProject
              key={`setup-${id}`}
              project={project}
              dots={dots(1)}
              inSetup
              onBack={back(() => setView(setup("setupProfile", id)))}
              onSave={(body) => submit(() => projectSaved(id, body), () => setView(arrived.share ? setup("share", id, { fromLink: true }) : setup("setupKey", id)))}
            />,
          ];
        case "setupKey": {
          const next = () => (arrived.share ? open({ screen: "share", projectId: id, fromLink: true }) : home());
          return [
            "create_key",
            <KeyForm
              key={`setup-key-${id}`}
              project={project}
              dots={dots(2)}
              inFlow
              drafts={drafts}
              failure={failure}
              initialLabel={initialLabel}
              onBack={back(() => setView(setup("setupProjectEdit", id)))}
              onSkip={skip(next)}
              onCreate={(label, options) => void makeKey(project, label, options, next)}
            />,
          ];
        }
        case "projectKey":
        case "newkey":
          return [
            "new_key",
            <KeyForm
              key={`key-${id}`}
              project={project}
              failure={failure}
              initialLabel={initialLabel}
              onBack={back(home)}
              onSkip={view.screen === "projectKey" ? skip(home) : undefined}
              onCreate={(label, options) => void makeKey(project, label, options, home)}
            />,
          ];
        case "submitted":
          return ["publish_submitted", <Submitted key="submitted" project={project} onDone={home} />];
        case "editproj":
          return [
            "edit_project",
            <EditProject
              key={`edit-${id}`}
              project={project}
              onBack={back(home)}
              onSave={(body) => submit(() => projectSaved(id, body), home)}
              onDelete={async () => {
                await run(track(deleteProject(id), "project_deleted", { itemType: "project", itemId: id }), quiet);
                home();
              }}
            />,
          ];
      }
    }
    return ["developer_home", <Home key="home" {...store} freshKey={freshKey} freshProjectId={freshProjectId} open={open} />];
  };
  const [step, body] = screen();
  useStepStarted(flowId, step);

  const atHome = settledIn && !view;
  const links = (where: "head" | "resources") => (
    <>
      <PublishLink where={where} off={!accountVerified(state)} onOpen={() => open({ screen: "share", fromLink: true })} />
      <ResourceLinks />
    </>
  );
  return (
    <div className={styles.page} ref={pageRef}>
      <header className={styles.pageHeader}>
        <h1><T k="developer.frame.developer_tab.label" /></h1>
        {atHome ? <p className={styles.headLinks}>{links("head")}</p> : null}
      </header>
      {body}
      {atHome ? (
        // phones: the links beside the title move to a list at the bottom of the home
        <section className={styles.resources} aria-labelledby="devEResourcesTitle">
          <h2 className={styles.resourcesTitle} id="devEResourcesTitle"><T k="developer.home.resources.header" /></h2>
          <p className={styles.resourcesLinks}>{links("resources")}</p>
        </section>
      ) : null}
    </div>
  );
}

/** Off while the email needs confirming: a tooltip beside the title, a line under it in the phones' list. In the page twice, so each has its own id. */
function PublishLink({ where, off, onOpen }: { where: string; off: boolean; onOpen: () => void }) {
  const isPhone = useIsPhone();
  const id = `devEPubLinkTip-${where}`;
  const reason = <T k="developer.common.confirm_email_to_publish" />;
  const link = (
    <button
      type="button"
      className={`${styles.docsMinor} ${styles.linkBtn}`}
      aria-disabled={off ? "true" : undefined}
      aria-describedby={off ? id : undefined}
      onClick={() => {
        if (off) return;
        developerAnalytics.clicked("publish_project");
        onOpen();
      }}
    >
      <PublishIcon size={12} />
      <T k="developer.frame.publish_project.button" />
    </button>
  );
  if (!off) return link;
  if (isPhone) return <span className={styles.pubOff}>{link}<span className={styles.btnNote} id={id}>{reason}</span></span>;
  return <TipWrap>{link}<Tip id={id}>{reason}</Tip></TipWrap>;
}
