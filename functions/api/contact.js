// Contact form endpoint for the static site. Replaces the old server's form API,
// so the public form no longer touches the old server.
// POST /api/contact with fields: department, name, email, message (+ honeypot "website").
// Sending goes through Resend; the API key lives in the Pages project's environment
// variables (RESEND_API_KEY), never in this repo.
const DEPTS = {
  info: 'Info',
  administration: 'Administration',
  recordings: 'Recordings',
  ianmylett: 'Schott Music',
};
// Where each department's message goes. Provisional until Alexandra confirms the
// mapping; departments without a confirmed address land in info@ with the
// department named in the subject, so nothing is ever lost.
const TO = {
  info: 'info@gavinbryars.com',
  administration: 'info@gavinbryars.com',
  recordings: 'gbrecords@gavinbryars.com',
  ianmylett: 'info@gavinbryars.com',
};
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function page(title, body, ok) {
  return new Response('<!doctype html><html lang="en"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width,initial-scale=1">'
    + '<title>' + title + ' - Gavin Bryars</title>'
    + '<style>body{font-family:Georgia,serif;max-width:34rem;margin:18vh auto;padding:0 1.2rem;color:#1c1a17;line-height:1.55}a{color:inherit}</style>'
    + '</head><body><h1 style="font-size:1.5rem">' + title + '</h1><p>' + body + '</p>'
    + '<p><a href="/about/contacts/">Back to the contact page</a></p></body></html>',
    { status: ok ? 200 : 400, headers: { 'content-type': 'text/html; charset=utf-8' } });
}

export async function onRequestPost({ request, env }) {
  let f;
  try { f = await request.formData(); } catch {
    return page('Something went wrong', 'The message could not be read. Please try again.', false);
  }
  const dept = String(f.get('department') || '');
  const name = String(f.get('name') || '').trim();
  const email = String(f.get('email') || '').trim();
  const message = String(f.get('message') || '').trim();
  if (String(f.get('website') || '')) {
    // Honeypot filled: pretend success and send nothing.
    return page('Thank you!', 'We received your message, we will contact you as soon as possible.', true);
  }
  if (!DEPTS[dept] || !name || !EMAIL.test(email) || !message) {
    return page('Something is missing', 'Please choose a department and fill in your name, a valid email address and your message.', false);
  }
  if (!env.RESEND_API_KEY) {
    return page('Not configured yet', 'This form is still being set up. Please write to info@gavinbryars.com for now.', false);
  }
  let map = TO;
  if (env.CONTACT_MAP) { try { map = JSON.parse(env.CONTACT_MAP); } catch {} }
  const to = map[dept] || 'info@gavinbryars.com';
  const r = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: { authorization: 'Bearer ' + env.RESEND_API_KEY, 'content-type': 'application/json' },
    body: JSON.stringify({
      from: 'Gavin Bryars website <website@gavinbryars.com>',
      to: [to],
      reply_to: email,
      subject: '[Website: ' + DEPTS[dept] + '] Message from ' + name,
      text: 'Department: ' + DEPTS[dept] + '\nName: ' + name + '\nEmail: ' + email + '\n\n' + message + '\n',
    }),
  });
  if (!r.ok) {
    return page('Something went wrong', 'The message could not be sent just now. Please try again in a moment, or write to info@gavinbryars.com.', false);
  }
  return page('Thank you!', 'We received your message, we will contact you as soon as possible.', true);
}

export async function onRequestGet() {
  return new Response('Method not allowed', { status: 405 });
}
