/** Analytics: the only module that talks to GA4 / GTM / Simple Analytics. See core.ts. */
export { analyticsLog, bothEvent, gtagEvent, oncePerSession, saEvent, setAnalyticsDimension, uaEvent, type AnalyticsParams, type LoggedEvent } from "./core";
export { attachDeclarativeAnalytics, collectAnalytics, DEFAULT_EVENT_TYPES } from "./declarative";
export { analyticsHeadScripts, saMetadataScript, simpleAnalyticsScript } from "./scripts";
export { copyEvents, setAnalyticsUser, setSaMetadata, useAppAnalytics, useOnceFullyVisible, visitor } from "./session";
export { searchBoxAnalytics } from "./search-box";
export { readerAnalytics } from "./reader";
export { searchFlow, tabLabel, type SearchApi } from "./search-flow";
export { startWebVitals, vitalsEnabled } from "./web-vitals";
export { readerChoiceAnalytics, type ReaderChoiceSource } from "./reader-choice";
export { experimentAnalytics, type EntryVia, type ExitVia } from "./experiments";
export { sendBeaconEvent, trackNavClick, useMessageTracking, type MessageTracking } from "./messages";
export { MY_SIDDUR, mySiddurAnalytics } from "./my-siddur";
