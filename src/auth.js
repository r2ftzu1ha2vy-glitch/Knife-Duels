// Email/password sign-in, sign-up and Google sign-in (Firebase Auth, compat SDK). Exposes window.KDAuth.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const KDAuth = window.KDAuth = { user: null, name: '' };
  const msg = (t, ok) => { const e = $('auth-msg'); e.textContent = t || ''; e.className = ok ? 'ok' : ''; };
  if (!window.firebase || !window.FIREBASE_CONFIG) { msg('Firebase SDK failed to load (check your connection / ad-blocker).'); return; }
  firebase.initializeApp(window.FIREBASE_CONFIG);
  const auth = firebase.auth();

  const ERR = {
    'auth/invalid-email': 'That email address looks invalid.',
    'auth/missing-password': 'Enter a password.',
    'auth/weak-password': 'Password must be at least 6 characters.',
    'auth/email-already-in-use': 'That email already has an account. Try signing in.',
    'auth/invalid-credential': 'Wrong email or password.',
    'auth/user-not-found': 'No account with that email.',
    'auth/wrong-password': 'Wrong email or password.',
    'auth/too-many-requests': 'Too many attempts. Wait a bit and try again.',
    'auth/network-request-failed': 'Network error. Check your connection.',
    'auth/operation-not-allowed': 'This sign-in method is not enabled in the Firebase console.',
    'auth/unauthorized-domain': 'This domain is not in Firebase Auth → Authorized domains.',
    'auth/popup-closed-by-user': '', 'auth/cancelled-popup-request': ''
  };
  const fail = e => msg(e.code in ERR ? ERR[e.code] : (e.message || 'Something went wrong.'));
  let mode = 'in', pending = false;

  function setMode(m) {
    mode = m; msg('');
    $('tab-in').classList.toggle('on', m === 'in'); $('tab-up').classList.toggle('on', m === 'up');
    $('f-name').hidden = m !== 'up'; $('f-go').textContent = m === 'in' ? 'Sign in' : 'Create account';
    $('f-pw').autocomplete = m === 'in' ? 'current-password' : 'new-password';
    $('f-reset').hidden = m !== 'in';
  }
  function busy(b) { pending = b; for (const el of $('auth').querySelectorAll('button,input')) el.disabled = b; }
  async function run(fn) { if (pending) return; busy(true); msg(''); try { await fn(); } catch (e) { fail(e); } finally { busy(false); } }

  $('tab-in').onclick = () => setMode('in');
  $('tab-up').onclick = () => setMode('up');
  $('auth-form').onsubmit = e => {
    e.preventDefault();
    const email = $('f-email').value.trim(), pw = $('f-pw').value, name = $('f-name').value.trim();
    run(async () => {
      if (mode === 'in') await auth.signInWithEmailAndPassword(email, pw);
      else {
        const c = await auth.createUserWithEmailAndPassword(email, pw);
        if (name) { await c.user.updateProfile({ displayName: name }); await c.user.reload(); render(auth.currentUser); }
      }
    });
  };
  $('f-google').onclick = () => run(async () => {
    const p = new firebase.auth.GoogleAuthProvider();
    try { await auth.signInWithPopup(p); }
    catch (e) { if (e.code === 'auth/popup-blocked') await auth.signInWithRedirect(p); else throw e; }
  });
  $('f-reset').onclick = () => run(async () => {
    const email = $('f-email').value.trim();
    if (!email) { msg('Type your email above first.'); return; }
    await auth.sendPasswordResetEmail(email); msg('Password reset email sent (check spam).', true);
  });
  $('who-out').onclick = () => { document.exitPointerLock && document.exitPointerLock(); auth.signOut(); };

  function render(u) {
    KDAuth.user = u; KDAuth.name = u ? (u.displayName || (u.email || 'player').split('@')[0]) : '';
    document.body.classList.toggle('authing', !u);
    $('auth').hidden = !!u; $('who').hidden = !u; $('who-name').textContent = KDAuth.name;
    if (u) { $('f-pw').value = ''; msg(''); } else document.exitPointerLock && document.exitPointerLock();
  }
  auth.onAuthStateChanged(render);
  setMode('in');
})();
