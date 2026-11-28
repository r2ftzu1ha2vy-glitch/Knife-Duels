Knife Duels prototype (Three.js r147, single self-contained HTML)

Open knife_duels.html in a browser (needs internet for the two jsDelivr script tags).
Rebuild after editing game.template.html:
  python3 build.py assets/Knife_Duels_Player_v2.glb assets/Lobby.glb assets/Sands.glb

Controls: WASD move, Space jump, Shift/C slide, click stab, F or right-click throw.
Gameplay numbers live in the CFG block of game.template.html and are uncalibrated guesses.
tools/ holds the Walk/Run retarget script and its before/after preview.
