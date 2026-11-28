# Knife Duels (prototype)

First-person knife duels against a bot: a lobby with start pads, one map (Sands), first to 6 points, 60 s rounds.
Plain HTML + Three.js r147 (CDN, pinned). No build step, no npm.

## Run locally
GLBs are fetched at runtime, so serve over http (not `file://`):

    python3 -m http.server 8000      # then open http://localhost:8000

## Accounts (Firebase Auth)
Sign in / sign up with email+password or Google (`src/auth.js`, config in `src/firebase-config.js`).
In the Firebase console you must: enable **Email/Password** and **Google** under Authentication → Sign-in method,
and add your GitHub Pages domain (`<user>.github.io`) under Authentication → Settings → Authorized domains
(`localhost` is there by default). The web config is public by design; restrict the API key by HTTP referrer.

## Controls
WASD move · Space jump · Shift/C slide · click stab · F or right-click throw · Esc frees the mouse.
In the lobby, keys 1/2/3 pick the knife (Default, Dagger, Scale). Knives are cosmetic; damage is shared.

## Layout
    index.html            page shell
    src/main.js           all game code (tunable numbers: the CFG block)
    src/style.css         HUD styling
    assets/maps/          Lobby.glb, Sands.glb
    assets/characters/    Knife_Duels_Player.glb (Walk/Run retargeted, see tools/)
    assets/weapons/       Default_Knife.glb, Dagger.glb, Scale_Knife.glb (2.4 MB, embedded texture)
    tools/                retarget_walk_run.py (rebuilds Walk/Run from a reference clip file)
    docs/                 old-vs-new Walk/Run preview
    .github/workflows/    GitHub Pages deploy

## Deploy
Settings → Pages → Source: **GitHub Actions**, then push to `main`.

## Status / known gaps
- Not yet verified in a browser: spawn search at load, pointer lock, lobby textures, stair collision,
  knife orientation in the character's hand socket, the Pages workflow.
- Spawns are derived from map geometry at load (Sands.glb has no spawn nodes). Combat numbers are guesses.
- Bot only; no networking, no touch controls, no map vote.
- No LICENSE file yet: add one before making the repo public. Asset licenses are not recorded here.
