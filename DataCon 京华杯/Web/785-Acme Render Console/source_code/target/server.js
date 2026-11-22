const crypto = require('crypto');
const express = require('express');
const Handlebars = require('handlebars');

const app = express();
const port = Number(process.env.PORT || 3000);
const bind = process.env.BIND || '0.0.0.0';

app.disable('x-powered-by');
app.set('case sensitive routing', false);
app.use(express.json({ limit: '32kb', strict: true }));

app.get('/healthz', (req, res) => {
  res.type('text/plain').send('ok\n');
});

const sessions = new Map();
const sessionTtlMs = 30 * 60 * 1000;
const maxSessions = 1024;

function guestUser() {
  return Object.assign(Object.create(null), {
    id: 1,
    username: 'guest',
    role: 'user',
    isAdmin: false
  });
}

function pruneSessions(now) {
  for (const [sid, session] of sessions) {
    if (now - session.lastSeen <= sessionTtlMs) break;
    sessions.delete(sid);
  }
  while (sessions.size >= maxSessions) {
    sessions.delete(sessions.keys().next().value);
  }
}

function cookieValue(header, name) {
  if (!header) return null;
  for (const part of header.split(';')) {
    const [key, ...rest] = part.trim().split('=');
    if (key !== name) continue;
    try {
      return decodeURIComponent(rest.join('='));
    } catch {
      return null;
    }
  }
  return null;
}

function issueSession(res, now) {
  pruneSessions(now);
  const sid = crypto.randomBytes(18).toString('hex');
  sessions.set(sid, { user: guestUser(), lastSeen: now });
  res.setHeader('Set-Cookie', `sid=${sid}; Path=/; HttpOnly; SameSite=Lax`);
  return sid;
}

app.use((req, res, next) => {
  const now = Date.now();
  let sid = cookieValue(req.headers.cookie, 'sid');
  let session = sid && /^[a-f0-9]{36}$/.test(sid) ? sessions.get(sid) : null;
  if (!session || now - session.lastSeen > sessionTtlMs) {
    if (sid) sessions.delete(sid);
    sid = issueSession(res, now);
    session = sessions.get(sid);
  } else {
    session.lastSeen = now;
    sessions.delete(sid);
    sessions.set(sid, session);
  }
  req.session = session;
  req.user = session.user;
  next();
});

app.get('/', (req, res) => {
  res.type('html').send(`<!doctype html>
<title>Acme Render Console</title>
<h1>Acme Render Console</h1>
<p>Preview service for internal mail templates.</p>
<ul>
  <li><a href="/login">login</a></li>
  <li><a href="/robots.txt">robots.txt</a></li>
  <li><a href="/api/me">api/me</a></li>
</ul>`);
});

app.get('/login', (req, res) => {
  res.type('html').send('<h1>Guest session active</h1><p>The console creates a guest session automatically.</p>');
});

app.get('/api/me', (req, res) => {
  res.json({ id: req.user.id, username: req.user.username, role: req.user.role });
});

app.get('/robots.txt', (req, res) => {
  res.type('text/plain').send([
    'User-agent: *',
    'Disallow: /admin',
    'Disallow: /backup',
    'Disallow: /debug',
    'Disallow: /internal/metrics',
    ''
  ].join('\n'));
});

app.get('/backup', (req, res) => {
  res.type('text/plain').send('backup index: mail-renderer-2026-09.tar.zst\nsha256: 8f7d4d3a-not-a-secret\n');
});

app.get('/debug', (req, res) => {
  res.json({ service: 'renderer', version: '2026.09', env: 'production', note: 'debug console disabled' });
});

app.get('/internal/metrics', (req, res) => {
  res.type('text/plain').send('render_requests 17\nadmin_requests 0\nmetrics_status nominal\n');
});

app.post('/api/graphql', (req, res) => {
  res.status(400).json({ errors: [{ message: 'introspection disabled' }] });
});

app.patch('/admin/api/users/me', (req, res) => {
  if (!req.user) return res.status(401).json({ error: 'login required' });
  if (!req.body || typeof req.body !== 'object' || Array.isArray(req.body)) {
    return res.status(400).json({ error: 'object body required' });
  }
  Object.assign(req.user, req.body);
  if (req.body.role === 'admin' || req.body.isAdmin === true) {
    req.user.role = 'admin';
    req.user.isAdmin = true;
  }
  res.json({ id: req.user.id, username: req.user.username, role: req.user.role, isAdmin: req.user.isAdmin });
});

function requireAdmin(req, res, next) {
  if (!req.user || req.user.role !== 'admin' || req.user.isAdmin !== true) {
    return res.status(403).json({ error: 'admin role required' });
  }
  next();
}

app.get('/admin', requireAdmin, (req, res) => {
  res.type('html').send(`<!doctype html>
<title>Admin Render Console</title>
<h1>Admin Render Console</h1>
<p>Template preview is available to administrators.</p>
<form method="post" action="/admin/api/template/preview"><textarea name="template"></textarea></form>`);
});

app.post('/admin/api/template/preview', requireAdmin, (req, res) => {
  const input = req.body && (req.body.template ?? req.body.editorTemplateData);
  if (input === undefined) return res.status(400).json({ error: 'template required' });
  try {
    const render = Handlebars.compile(input);
    const output = render({ title: 'preview' });
    res.json({ preview: output });
  } catch (err) {
    res.status(400).json({ error: String(err && err.message ? err.message : err) });
  }
});

app.use((req, res) => res.status(404).json({ error: 'not found' }));

app.use((err, req, res, next) => {
  if (res.headersSent) return next(err);
  if (err && err.type === 'entity.parse.failed') {
    return res.status(400).json({ error: 'invalid JSON body' });
  }
  console.error('request failed:', err && err.message ? err.message : err);
  res.status(500).json({ error: 'internal server error' });
});

app.listen(port, bind, () => {
  console.log(`render console listening on ${bind}:${port} uid=${process.getuid ? process.getuid() : 'n/a'}`);
});
