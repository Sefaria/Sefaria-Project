/* global require */
import 'core-js/stable';
import 'regenerator-runtime/runtime';
import $ from './sefaria/sefariaJquery';
import React from 'react';
import ReactDOM from 'react-dom';
import DjangoCSRF from './lib/django-csrf';
const SefariaReact = require('./ReaderApp');
import * as Sentry from '@sentry/react';
import { addVisitorDetails } from './sefaria/visitorDetails';

$(async function () {
  // no_applink (see sefaria/utils/views_utils.py) is a one-hop marker; strip it so a
  // bookmarked/shared copy of this URL doesn't keep it forever.
  const url = new URL(window.location.href);
  if (url.searchParams.has('no_applink')) {
    url.searchParams.delete('no_applink');
    history.replaceState(null, '', url.toString());
  }

  const remoteConfig = DJANGO_VARS.props?.remoteConfig || {};
  // Initialize Sentry, sentryDSN is defined in base.html
  if (sentryDSN) {
    Sentry.init({
      dsn: sentryDSN,
      release: DJANGO_VARS.props?.appVersion || undefined,
      integrations: [new Sentry.BrowserTracing(), new Sentry.Replay()],
      tracesSampleRate: remoteConfig?.sentry?.tracesSampleRate || 0.0,
      sampleRate: remoteConfig?.sentry?.sampleRate || 0.0,
      replaysSessionSampleRate: remoteConfig?.sentry?.replaysSessionSampleRate || 0.0,
      replaysOnErrorSampleRate: remoteConfig?.sentry?.replaysOnErrorSampleRate || 0.0,
    });
  }

  if (window.visitorDetails) {
    await addVisitorDetails(window.visitorDetails, DJANGO_VARS.props);
  }

  let container = document.getElementById('s2');
  const loadingPlaceholder = document.getElementById('appLoading');
  let component = null;
  DjangoCSRF.init();
  var renderFunc = ReactDOM.hydrate;
  if (loadingPlaceholder) {
    renderFunc = ReactDOM.render;
  }
  // A full ReaderApp experience, or only the Header on top of a static page
  const props = DJANGO_VARS.inReaderApp
    ? DJANGO_VARS.props
    : { ...DJANGO_VARS.props, multiPanel: $(window).width() > 600, headerMode: true };
  Sefaria.unpackDataFromProps(props);
  Sefaria.carryAnonPrompts(); // after the CSRF setup and the server's settings
  component = React.createElement(SefariaReact.ReaderApp, props);
  renderFunc(component, container);

  // Handle template-specific component rendering (for pages that don't use ReaderApp)
  if (DJANGO_VARS.containerId && DJANGO_VARS.reactComponentName) {
    // Render a specific component to a container
    container = document.getElementById(DJANGO_VARS.containerId);
    component = React.createElement(SefariaReact[DJANGO_VARS.reactComponentName], DJANGO_VARS.props);
    renderFunc(component, container);
  }
});
