/**
 * A page that Varnish shares between readers has no CSRF token and nothing that depends on the reader's country.
 * base.html asks for them (visitor_details_api in reader/views.py), and this adds them to the page before it starts.
 * They are requested before the bundle loads, so they are usually here. If not, the page starts without them, and they are added when they arrive.
 */
export function addVisitorDetails(request, props, timeout = 500) {
  const added = request
    .then(({ csrfToken, ...details }) => {
      document.querySelector('meta[name="csrf-token"]').content = csrfToken;
      Object.assign(props, details);
      Object.assign(Sefaria, details);
    })
    .catch((error) => console.warn("Couldn't load the visitor's details:", error));
  return Promise.race([added, new Promise((resolve) => setTimeout(resolve, timeout))]);
}
