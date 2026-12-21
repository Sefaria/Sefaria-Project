import { useCallback, useEffect, useRef } from 'react';
import Sefaria from '../sefaria/sefaria';
import { whenReady } from '../auth/utils.js';

const RECAPTCHA_SCRIPT = 'https://www.google.com/recaptcha/api.js';

/* base.html loads the reCAPTCHA script only for logged-out visitors (the sign-in pages). A form for logged-in
   people, such as the Powered by publish form, loads it here, once. Returns the script element while it may still
   be loading (ours or base.html's), or null once grecaptcha is there. */
const ensureRecaptchaScript = () => {
  if (typeof document === 'undefined' || window.grecaptcha) {
    return null;
  }
  const existing = document.querySelector(`script[src^="${RECAPTCHA_SCRIPT}"]`);
  if (existing) {
    return existing;
  }
  const script = document.createElement('script');
  script.src = `${RECAPTCHA_SCRIPT}?render=explicit&hl=${Sefaria.interfaceLang === 'hebrew' ? 'he' : 'en'}`;
  script.async = true;
  script.defer = true;
  document.head.appendChild(script);
  return script;
};

/**
 * Renders the reCAPTCHA v2 checkbox into the element with id `slotId` (put it inside <Captcha>) and keeps it
 * scaled to fill its box. Renders nothing without a site key. Returns:
 *   getToken()  the current response token, or '' before the box is ticked and after it expires
 *   reset()     a fresh, unticked widget; call it after every submit that fails, since a token is single-use
 *
 * @param siteKey   Sefaria.recaptchaSiteKey
 * @param slotId    the slot element's id, unique on the page
 * @param onChange  optional; called with the new token when the box is ticked, and with '' when it expires
 */
const useRecaptcha = (siteKey, slotId, onChange) => {
  const token = useRef('');
  const widgetId = useRef(null);
  const observer = useRef(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  useEffect(() => {
    if (!siteKey) {
      widgetId.current = null;
      token.current = '';
      return undefined;
    }
    const script = ensureRecaptchaScript();

    // reCAPTCHA always renders a 304×78 px widget; scale the slot itself to fill its
    // container. Scaling the slot (not an inner div) guarantees the origin is always
    // at x=0 of the container, avoiding any offset introduced by Google's markup.
    const scaleWidget = () => {
      const slot = document.getElementById(slotId);
      if (!slot?.firstElementChild) return;
      const box = slot.parentElement;
      if (!box) return;
      const scale = box.offsetWidth / 304;
      // Use physical margins so the slot is always anchored to the physical left,
      // regardless of whether the page or the reCAPTCHA script sets direction:rtl/ltr.
      // On narrow (mobile) RTL layouts the gap is visible — anchor to the correct physical edge.
      const isRtl = getComputedStyle(slot).direction === 'rtl';
      slot.style.display = 'block';
      slot.style.width = '304px';
      slot.style.height = '78px';
      slot.style.marginLeft = isRtl ? 'auto' : '1px';
      slot.style.marginRight = isRtl ? '1px' : 'auto';
      slot.style.marginTop = '1px';
      slot.style.transform = `scale(${scale})`;
      slot.style.transformOrigin = isRtl ? 'right top' : 'left top';
      box.style.height = `${Math.round(78 * scale)}px`;
    };

    const setToken = (t) => {
      token.current = t;
      onChangeRef.current?.(t);
    };

    const renderWidget = () => {
      const slot = document.getElementById(slotId);
      if (!slot || widgetId.current !== null || !window.grecaptcha.render) return;
      try {
        widgetId.current = window.grecaptcha.render(slot, {
          sitekey: siteKey,
          callback: setToken,
          'expired-callback': () => setToken(''),
        });
        scaleWidget();
        const box = slot.parentElement;
        if (box) {
          observer.current = new ResizeObserver(scaleWidget);
          observer.current.observe(box);
        }
      } catch (e) {
        /* not ready / already rendered */
      }
    };

    const startRender = () => {
      if (window.grecaptcha?.ready) window.grecaptcha.ready(renderWidget);
      else if (window.grecaptcha?.render) renderWidget();
    };
    // The poll covers a script that is already there; the load event covers one that takes longer than the poll
    // waits (whenReady stops after about 8 seconds), so a slow network still gets its widget.
    const cancel = whenReady(() => window.grecaptcha?.render, startRender);
    script?.addEventListener('load', startRender);

    return () => {
      cancel();
      script?.removeEventListener('load', startRender);
      observer.current?.disconnect();
      observer.current = null;
      // The slot goes with the component, so a remount renders a new widget into the new slot.
      widgetId.current = null;
      token.current = '';
    };
  }, [siteKey, slotId]);

  const getToken = useCallback(() => token.current || '', []);
  const reset = useCallback(() => {
    if (window.grecaptcha && widgetId.current !== null) {
      try {
        window.grecaptcha.reset(widgetId.current);
      } catch (e) {
        /* noop */
      }
    }
    token.current = '';
  }, []);

  return { getToken, reset };
};

export default useRecaptcha;
