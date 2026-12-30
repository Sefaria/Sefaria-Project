/**
 * The script an asset inlines to talk to the reader (LINKED_PANELS_AND_ASSETS_PLAN.md §5.4). This copy is the reference: keep the MCP skill
 * in sync (ai-chatbot server/skills_catalog/skills/sefaria-linked-asset/references/shim.js), and the sample asset inlines it
 * (a test keeps them equal).
 *
 *   SefariaLink.onPlace(function (place) { … })   place = { ref, segments, cause } (cause "link" | "replay"; none on arrival)
 *   SefariaLink.setPlace("Genesis 1:6")            only on the viewer's own scroll or click
 *   SefariaLink.open("Psalms 104:19")              take the linked text panel to another text
 *   SefariaLink.highlight("Genesis 1:1", "בראשית ברא", 1)   exact source segment, phrase, optional zero-based word and occurrence
 *   SefariaLink.clearHighlight()                    remove this asset’s marks
 *   SefariaLink.info                               the init message (theme, dir, context…), or null
 *
 * Shared state in a room (SHL-109, docs/ASSET_STATE_SYNC.md), all opt-in:
 *   SefariaLink.shareState({ slide: 3 })           this page's own state (plain JSON, at most 4 kB): sent at most 4 times a second
 *   SefariaLink.onState(function (state, cause) {…})  the followed person's state (cause "follow" | "replay"); show it
 *   SefariaLink.syncMedia(videoOrAudio, "main", onBlocked?)  share a <video>/<audio>'s play, pause, time and rate, and follow
 *                                                  another's with drift correction (onBlocked: the browser refused to start playback)
 *
 * Outside the reader (Claude's preview, a plain tab) no one answers, and the asset works on its own. setPlace calls made while a place
 * is handled and for half a second after (a smooth scroll the handler started), or repeating the last place, are not sent, so the two
 * sides never chase each other. The same holds for state: nothing is sent while a received state is handled and for half a second after.
 *
 * The state on the wire is {app?: <shareState's value>, media?: {<key>: {playing, time, rate, at}}}; the reader treats it as opaque.
 *
 * @feature SHL-094 Asset protocol
 */
export const SHIM_SOURCE = `/* SefariaLink v1.1: links this page to the Sefaria reader. Paste it, unchanged, in a <script>
   before your own code. Outside the reader it does nothing and the page works on its own. */
(function (w) {
  var port = null, handlers = [], quietUntil = 0, tries = 0, last = null;
  var stateHandlers = [], subscribed = false, app, hasApp = false, media = {}, els = Object.create(null), nominal = {}, nudging = {}, blocked = {};
  var stateQuiet = 0, lastSent = null, sendTimer = null, sentAt = 0, remote = null;
  var parent = w.parent !== w ? w.parent : null;
  function deliver(place) {
    // Moves caused by the reader must not be sent back: quiet while handling, and for
    // half a second after, so a smooth scroll the handler starts is not echoed.
    quietUntil = Date.now() + 500;
    for (var i = 0; i < handlers.length; i++) {
      try { handlers[i](place); } catch (e) { console.error(e); }
    }
    quietUntil = Date.now() + 500;
  }
  function wire() {
    var v = {}, k;
    if (hasApp) v.app = app;
    for (k in media) { v.media = media; break; }
    return v;
  }
  function publish() {
    if (!port || sendTimer || Date.now() < stateQuiet) return;
    sendTimer = setTimeout(function () {
      sendTimer = null;
      if (!port || Date.now() < stateQuiet) return;
      var v = wire(), t = JSON.stringify(v);
      if (t === lastSent || t === "{}") return;
      lastSent = t;
      sentAt = Date.now();
      port.postMessage({ type: "state", v: 1, state: v });
    }, Math.max(0, sentAt + 250 - Date.now()));
  }
  function record(key) {
    var el = els[key];
    if (!el) return;
    media[key] = { playing: !el.paused && !el.ended, time: Math.round(el.currentTime * 1000) / 1000, rate: nominal[key] || 1, at: Date.now() };
  }
  function follow(key, r, onBlocked) {
    var el = els[key];
    if (!el || !r || typeof r.time !== "number" || !isFinite(r.time)) return;
    var rate = typeof r.rate === "number" && r.rate > 0 && r.rate <= 4 ? r.rate : 1;
    var elapsed = r.playing && typeof r.at === "number" ? Math.min(30, Math.max(0, (Date.now() - r.at) / 1000)) : 0;
    var expected = Math.max(0, r.time + elapsed * rate);
    if (el.duration && isFinite(el.duration)) expected = Math.min(expected, el.duration);
    var drift = el.currentTime - expected;
    nominal[key] = rate;
    clearTimeout(nudging[key]);
    nudging[key] = null;
    if (Math.abs(drift) > 1 || !r.playing) {
      // far off, or paused: jump there
      if (Math.abs(drift) > 0.05) el.currentTime = expected;
      el.playbackRate = rate;
    } else if (Math.abs(drift) > 0.15) {
      // close: run 10% fast or slow until caught up, so the sound does not skip
      el.playbackRate = rate * (drift > 0 ? 0.9 : 1.1);
      nudging[key] = setTimeout(function () { nudging[key] = null; el.playbackRate = rate; }, Math.min(5000, (Math.abs(drift) / (0.1 * rate)) * 1000));
    } else el.playbackRate = rate;
    if (r.playing && el.paused) {
      var p = el.play();
      if (p && p.catch) p.catch(function (err) { if (onBlocked && !(err && err.name === "AbortError")) { try { onBlocked(); } catch (e) { console.error(e); } } });
    } else if (!r.playing && !el.paused) el.pause();
  }
  function receive(st, cause) {
    st = st && typeof st === "object" ? st : {};
    remote = { st: st, cause: cause };
    stateQuiet = Date.now() + 500;
    hasApp = "app" in st;
    app = st.app;
    var k, m = st.media && typeof st.media === "object" ? st.media : {};
    for (k in m) if (els[k]) { follow(k, m[k], blocked[k]); media[k] = m[k]; }
    lastSent = JSON.stringify(wire());
    for (var i = 0; i < stateHandlers.length; i++) {
      try { stateHandlers[i](st.app, cause); } catch (e) { console.error(e); }
    }
    stateQuiet = Date.now() + 500;
  }
  function onPort(e) {
    var m = e.data || {};
    if (m.type === "init") {
      w.SefariaLink.info = m;
      if (m.place && m.place.ref) deliver(m.place);
    } else if (m.type === "place" && m.ref) {
      last = m.ref;
      deliver({ ref: m.ref, segments: m.segments || [], cause: m.cause });
    } else if (m.type === "state" && m.v === 1) {
      receive(m.state, m.cause);
    }
  }
  function send(type, ref) {
    if (port && typeof ref === "string" && ref) port.postMessage({ type: type, ref: ref });
  }
  function subscribe() {
    if (subscribed) return;
    subscribed = true;
    if (port) port.postMessage({ type: "state-subscribe", v: 1 });
  }
  w.SefariaLink = {
    info: null,
    highlight: function (ref, quote, word, occurrence) {
      if (port) port.postMessage({ type: "highlight", ref: ref, quote: quote, word: word, occurrence: occurrence });
    },
    clearHighlight: function () {
      if (port) port.postMessage({ type: "clear-highlight" });
    },
    connected: function () { return !!port; },
    onPlace: function (fn) { if (typeof fn === "function") handlers.push(fn); },
    setPlace: function (ref) {
      if (Date.now() < quietUntil || ref === last) return;
      last = ref;
      send("place", ref);
    },
    open: function (ref) { send("open", ref); },
    shareState: function (value) {
      hasApp = true;
      app = value;
      publish();
    },
    onState: function (fn) {
      if (typeof fn !== "function") return;
      stateHandlers.push(fn);
      subscribe();
      if (remote) { try { fn(remote.st.app, remote.cause); } catch (e) { console.error(e); } }
    },
    syncMedia: function (el, key, onBlocked) {
      key = String(key || "main");
      if (!el || els[key]) return;
      els[key] = el;
      blocked[key] = onBlocked;
      nominal[key] = el.playbackRate || 1;
      function changed(ev) {
        if (ev && ev.type === "ratechange") { if (nudging[key]) return; nominal[key] = el.playbackRate; }
        record(key);
        publish();
      }
      ["play", "pause", "seeked", "ratechange", "ended"].forEach(function (t) { el.addEventListener(t, changed); });
      setInterval(function () { if (!el.paused) changed(); }, 2000);
      subscribe();
      record(key);
      publish();
    }
  };
  if (!parent) return;
  w.addEventListener("message", function (e) {
    var m = e.data;
    if (port || e.source !== parent || !m || m.type !== "sefaria:connect" || !e.ports || !e.ports[0]) return;
    port = e.ports[0];
    port.onmessage = onPort;
    if (subscribed) port.postMessage({ type: "state-subscribe", v: 1 });
    publish();
  });
  (function ready() {
    if (port || tries++ > 3) return;
    parent.postMessage({ type: "sefaria:ready", v: 1 }, "*");
    setTimeout(ready, 400 * tries);
  })();
})(window);`;
