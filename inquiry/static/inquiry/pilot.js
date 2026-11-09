/* No learner text is placed in HTML. Private requests are same-origin and CSRF protected. */
(() => {
  'use strict';
  let state = null;
  let previewCondition = '';
  const $ = id => document.getElementById(id);
  const show = (id, visible) => { $(id).hidden = !visible; };
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  function notice(text, error = false) {
    $('status').textContent = text;
    $('status').className = error ? 'error' : '';
  }
  async function api(route, data) {
    const csrf = document.cookie.split('; ').find(c => c.startsWith('csrftoken='));
    const response = await fetch(`/inquiry/api/${route}/`, {
      method: data === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf ? decodeURIComponent(csrf.slice(10)) : ''},
      body: data === undefined ? undefined : JSON.stringify(data),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error + (result.issues ? `\n${result.issues.join('\n')}` : ''));
    return result;
  }
  async function action(fn) {
    try { await fn(); } catch (error) { notice(error.message || 'Something went wrong. Please retry.', true); }
  }
  function observe(kind, target) {
    if (!state?.profile?.consented || !state.profile.baseline_complete) return;
    const eventId = window.crypto?.randomUUID ? window.crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    action(() => api('events', {event_id: eventId, kind, target}));
  }
  const topic = tag => ({mechanism: 'Legal mechanism', textual: 'Close reading', historical: 'Historical evidence'}[tag] || tag);
  function sourceLinks(card) {
    const links = node('div', undefined, 'source-links');
    card.sources.forEach(s => {
      const link = node('a', `${s.ref} ↗`);
      link.href = s.url; link.target = '_blank'; link.rel = 'noopener'; link.title = s.version;
      link.addEventListener('click', () => observe('exposure', s.ref));
      links.append(link);
    });
    return links;
  }
  function renderCard(card, index) {
    const condition = state.condition;
    const article = node('article', undefined, 'question-card');
    article.dataset.question = card.id;
    const top = node('div', undefined, 'card-top');
    top.append(node('span', condition === 'B' ? `SOURCE ${String(index + 1).padStart(2, '0')}` : topic(card.tags[0]).toUpperCase()));
    top.append(node('span', state.preview ? 'DRAFT · REVIEW PENDING' : 'REVIEWED RELEASE'));
    article.append(top, node('h3', condition === 'A' ? topic(card.tags[0]) : card.title), node('p', card.body), sourceLinks(card));
    if (condition === 'A') return article;
    const details = node('details');
    const summary = node('summary', condition === 'B' ? 'Study notes and guiding prompt' : 'Explore the question');
    details.append(summary, node('p', card.title));
    if (card.answers.length) {
      card.answers.forEach(a => {
        const answer = node('section', undefined, 'answer');
        answer.append(node('h4', a.title), node('p', a.body), node('small', `${a.attribution} · Evidence: ${a.sources.join(', ')}`));
        details.append(answer);
      });
    } else {
      details.append(node('p', 'This is an open inquiry. Examine the cited passage and separate its statements from your interpretation. Historical questions require further evidence.'));
    }
    details.addEventListener('toggle', () => { if (details.open) observe('question_open', card.id); });
    article.append(details);
    const bridge = node('details');
    bridge.append(node('summary', 'A bridge into this question'), node('div', card.bridge, 'bridge'));
    bridge.addEventListener('toggle', () => { if (bridge.open) observe('bridge_open', card.id); });
    article.append(bridge);
    if (condition === 'C') {
      article.append(node('div', card.reasons.join(' '), 'reason'));
      const actions = node('div', undefined, 'card-actions');
      const explore = node('button', 'Follow this inquiry →', 'explore');
      explore.type = 'button'; explore.addEventListener('click', () => { details.open = true; });
      const save = node('button', card.saved ? 'Saved to your interests' : 'Save this question');
      save.type = 'button'; save.disabled = !state.profile.consented || !state.profile.baseline_complete || card.saved;
      save.addEventListener('click', () => action(async () => {
        await api('events', {event_id: `save-${card.id}`, kind: 'interest', target: card.id});
        save.textContent = 'Saved to your interests'; save.disabled = true;
        notice('Interest recorded. Saving a question does not establish comprehension.');
      }));
      actions.append(explore, save); article.append(actions);
    }
    return article;
  }
  function renderWorkspace() {
    const c = state.catalog;
    const titles = {A: ['TOPICS TO EXPLORE', 'Sources around a shared theme'], B: ['A CURATED STUDY PATH', 'Read the argument in sequence'], C: ['YOUR NEXT INQUIRY', 'Questions worth following']};
    $('condition-kicker').textContent = titles[state.condition][0];
    $('condition-title').textContent = titles[state.condition][1];
    let cards = c.cards;
    if (state.condition === 'A') {
      cards = ['mechanism', 'textual', 'historical'].map(tag => {
        const group = c.cards.filter(card => card.tags.includes(tag));
        const sources = [...new Map(group.flatMap(card => card.sources).map(source => [source.key, source])).values()];
        return {id: tag, title: topic(tag), tags: [tag], sources, body: {
          mechanism: 'Read the passages on the relationship between a get, betrothal and the legal explanation offered in the argument.',
          textual: 'Examine the attributed positions, the objection and response, and the way each claim is supported by the passage.',
          historical: 'Use the passage as a starting point for distinguishing textual positions from evidence of later practice and reception.'
        }[tag]};
      });
    }
    $('cards').replaceChildren(...cards.map(renderCard));
    if ($('condition')) $('condition').value = state.condition;
    $('sidebar').hidden = state.condition !== 'C';
    $('evidence-summary').textContent = `Readiness: unknown. ${c.exposure?.length || 0} source encounters; ${c.assessment_count || 0} submitted assessments. A submitted response awaits human scoring and does not automatically establish comprehension.`;
    $('exposure-list').replaceChildren(...(c.exposure || []).slice(-8).map(e => {
      const item = node('div', e.ref, 'exposure-item'); item.append(node('span', `${e.origin} · ${e.coverage.replaceAll('_', ' ')}`)); return item;
    }));
    const names = Object.fromEntries((c.nodes || []).map(n => [n.id, n.title]));
    $('graph').replaceChildren(...(c.edges || []).map(e => {
      const item = node('div', undefined, 'graph-edge');
      item.append(node('strong', names[e.subject] || e.subject), node('span', ` → ${e.predicate.replaceAll('_', ' ')} → `), node('strong', names[e.object] || e.object));
      item.title = e.rationale; return item;
    }));
  }
  async function refresh() {
    const url = '/inquiry/api/state/' + (previewCondition ? `?condition=${previewCondition}` : '');
    const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
    if (!response.ok) throw new Error('The pilot is unavailable or you need to sign in again.');
    state = await response.json();
    show('onboarding', !state.profile.consented && !state.can_preview);
    show('baseline-section', state.profile.consented && !state.profile.baseline_complete);
    show('workspace', !!state.catalog);
    show('privacy-tools', state.profile.consented);
    if (state.catalog) renderWorkspace();
  }
  $('start-rehearsal')?.addEventListener('click', () => {
    if (state.profile.consented) { notice('Your rehearsal is already enrolled. Continue with the baseline or study materials.'); return; }
    show('onboarding', true); $('onboarding').scrollIntoView({behavior: 'smooth'});
  });
  $('consent-form').addEventListener('submit', e => {
    e.preventDefault();
    action(async () => { const f = new FormData(e.target); await api('consent', {adult: f.has('adult'), agree: f.has('agree')}); await refresh(); notice('Consent recorded. Complete the short baseline to begin.'); });
  });
  $('baseline-form').addEventListener('submit', e => {
    e.preventDefault();
    action(async () => { const f = new FormData(e.target); await api('baseline', {answers: {validity: f.get('validity'), attribution: f.get('attribution'), evidence: f.get('evidence')}, interest: f.get('interest')}); await refresh(); notice('Starting point recorded. Your study condition is now assigned.'); });
  });
  $('condition')?.addEventListener('change', e => action(async () => { previewCondition = e.target.value; await refresh(); }));
  $('import-history').addEventListener('click', () => action(async () => {
    const file = $('history-file').files[0];
    if (!file) throw new Error('Choose a JSON history file first.');
    if (file.size > 500000) throw new Error('Keep the history file below 500 KB.');
    const report = await api('history', {records: JSON.parse(await file.text())});
    $('import-report').textContent = JSON.stringify(report, null, 2);
    await refresh(); notice('History reconciled. No comprehension evidence was inferred.');
  }));
  function openAssessment() {
    show('assessment-section', true); $('assessment-section').scrollIntoView({behavior: 'smooth'});
  }
  $('import-native-history')?.addEventListener('click', () => action(async () => {
    if (!window.confirm('Import up to 1000 of your own Sefaria history records into this private pilot as exposure only?')) return;
    const report = await api('native-history', {confirm: true});
    $('import-report').textContent = JSON.stringify(report, null, 2); await refresh();
  }));
  $('show-assessment').addEventListener('click', openAssessment);
  $('show-assessment-all').addEventListener('click', openAssessment);
  const transferPrompts = {
    immediate: 'A summary says “because an act is prohibited, it must have no legal effect.” What would you examine before accepting that inference? Explain the limits of transferring the passage’s reasoning.',
    delayed: 'A new argument treats the invalidation of a document and a change to the underlying legal bond as the same operation. Which distinction from your study would you examine, and what further source evidence would you need?'
  };
  $('assessment-phase').addEventListener('change', e => { $('transfer-prompt').textContent = transferPrompts[e.target.value]; });
  $('assessment-form').addEventListener('submit', e => {
    e.preventDefault();
    action(async () => {
      const f = new FormData(e.target);
      const r = await api('assessment', {phase: f.get('phase'), responses: {explanation: f.get('explanation'), mechanism: f.get('mechanism'), transfer: f.get('transfer')}});
      notice(r.duplicate ? 'This assessment was already submitted. The original response has been preserved.' : r.scoring);
      await refresh();
    });
  });
  $('withdraw').addEventListener('click', () => {
    if (!window.confirm('Withdraw and permanently delete your active pilot observations and assessment responses?')) return;
    action(async () => { const r = await api('withdraw', {}); show('assessment-section', false); await refresh(); notice(r.note); });
  });
  function approveButton(type, obj) {
    const button = node('button', obj.reviewed_at ? 'Reviewed' : 'Confirm scholarly review');
    button.type = 'button'; button.disabled = !!obj.reviewed_at || !state.preview;
    button.addEventListener('click', () => action(async () => {
      const payload = {type, id: obj.id, confirm: true};
      if (type === 'source') {
        payload.text_hash = $(`hash-${obj.id}`).value.trim();
        payload.rights = $(`rights-${obj.id}`).value;
      }
      if (!window.confirm('Confirm that you checked the exact source, attribution and scope of this item?')) return;
      await api('review', payload); await loadReview(); notice('Review recorded with your account and timestamp.');
    }));
    return button;
  }
  async function loadReview() {
    const data = await api('review-queue');
    const root = $('review-queue'); root.replaceChildren();
    const gate = node('details'); gate.open = true;
    gate.append(node('summary', `${data.errors.length} publication checks remain`));
    const list = node('ul'); data.errors.forEach(error => list.append(node('li', error))); gate.append(list); root.append(gate);
    data.sources.forEach(s => {
      const item = node('div', undefined, 'review-item'); item.append(node('h4', `${s.key} · ${s.ref}`), node('p', s.version));
      const a = node('a', 'Inspect source ↗'); a.href = s.url; a.target = '_blank'; a.rel = 'noopener'; item.append(a);
      const label = node('label', 'Verified snapshot SHA256');
      const hash = node('input'); hash.type = 'text'; hash.id = `hash-${s.id}`; hash.value = s.text_hash; hash.maxLength = 64; label.append(hash); item.append(label);
      const rightsLabel = node('label', 'Rights decision'); const rights = node('select'); rights.id = `rights-${s.id}`;
      ['pending', 'link_only', 'permitted'].forEach(r => { const o = node('option', r.replaceAll('_', ' ')); o.value = r; o.selected = r === s.rights; rights.append(o); });
      rightsLabel.append(rights); item.append(rightsLabel, approveButton('source', s)); root.append(item);
    });
    const nodes = node('details'); nodes.append(node('summary', `${data.nodes.length} domain nodes`));
    data.nodes.forEach(n => { const item = node('div', undefined, 'review-item'); item.append(node('h4', `${n.key} · ${n.title}`), node('p', n.body), node('p', `${n.attribution || 'Editorial content'} · Sources: ${n.source_keys.join(', ') || 'Pedagogical assertion'}`), approveButton('node', n)); nodes.append(item); }); root.append(nodes);
    const edges = node('details'); edges.append(node('summary', `${data.edges.length} relationships`));
    data.edges.forEach(e => { const item = node('div', undefined, 'review-item'); item.append(node('h4', `${e.subject__key} → ${e.predicate} → ${e.object__key}`), node('p', e.rationale), node('p', `Sources: ${e.source_keys.join(', ') || 'Pedagogical assertion'}`), approveButton('edge', e)); edges.append(item); }); root.append(edges);
    const ratings = node('details'); ratings.append(node('summary', `${data.assessments.length} responses awaiting your independent score`));
    data.assessments.forEach(a => {
      const form = node('form', undefined, 'review-item'); form.append(node('h4', `Response ${a.id} · ${a.phase} · ${a.rubric_version}`));
      Object.entries(a.responses).forEach(([k,v]) => { form.append(node('strong', k), node('p', v)); });
      const row = node('div', undefined, 'rating-scores');
      ['Question', 'Evidence', 'Competing positions', 'Mechanism and limits', 'Transfer'].forEach((title, i) => {
        const label = node('label', title); const select = node('select'); select.name = `score-${i}`;
        for (let v = 0; v <= 3; v++) { const o = node('option', String(v)); o.value = v; select.append(o); } label.append(select); row.append(label);
      });
      form.append(row);
      const misconceptionLabel = node('label', ' Critical misconception present'); const check = node('input'); check.type = 'checkbox'; check.name = 'misconception'; misconceptionLabel.prepend(check); form.append(misconceptionLabel);
      const label = node('label', 'Scoring rationale'); const text = node('textarea'); text.name = 'rationale'; text.required = true; text.minLength = 10; text.maxLength = 3000; label.append(text); form.append(label);
      const button = node('button', 'Record independent rating'); button.type = 'submit'; form.append(button);
      form.addEventListener('submit', e => { e.preventDefault(); action(async () => { const f = new FormData(form); await api('rate', {assessment_id: a.id, scores: [0,1,2,3,4].map(i => Number(f.get(`score-${i}`))), misconception: f.has('misconception'), rationale: f.get('rationale')}); await loadReview(); notice('Independent rating recorded.'); }); });
      ratings.append(form);
    }); root.append(ratings);
  }
  $('load-review')?.addEventListener('click', () => action(loadReview));
  $('publish')?.addEventListener('click', () => action(async () => {
    if (!window.confirm('Validate and publish this release? Published content will be frozen.')) return;
    await api('publish', {}); window.location.reload();
  }));
  action(refresh);
})();
