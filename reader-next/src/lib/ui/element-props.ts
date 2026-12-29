/**
 * What a tracked click is, declared on the control (sefaria.org's uiAnalytics `elementProps`); the message tracking in
 * src/lib/analytics/messages.ts reads it. `elementType`: what a person would call it (button, link, radio_button). `elementValue`:
 * which one, a fixed value (its English label in snake_case), never the text on screen, so Hebrew sends the same. `keepsOpen`: the
 * message stays up after the click (choosing an option in a form).
 */
export const elementProps = (elementType: string, elementValue: string, { keepsOpen = false }: { keepsOpen?: boolean } = {}) => ({
  "data-element-type": elementType,
  "data-element-value": elementValue,
  "data-element-keeps-open": keepsOpen || undefined,
});
