// Knife Duels prototype. Three.js r147 (global build, loaded in index.html).
'use strict';
const PATH={player:'assets/characters/Knife_Duels_Player.glb',lobby:'assets/maps/Lobby.glb',sands:'assets/maps/Sands.glb'};
// Weapons are cosmetic only: no per-weapon stats were given, so damage/cooldowns are shared (CFG).
const WEAPONS=[{name:'Default Knife',file:'assets/weapons/Default_Knife.glb'},{name:'Dagger',file:'assets/weapons/Dagger.glb'},{name:'Scale Knife',file:'assets/weapons/Scale_Knife.glb'}];
let WGLTF=[],wIdx=0;
try{wIdx=Math.max(0,Math.min(2,+localStorage.getItem('kd.weapon')||0))}catch(e){}
// Game-design constants. Nothing below was read from your Roblox game: UNCALIBRATED unless noted.
const CFG={
  RUN:4.0,            // derived from the old Knife_Duels Run clip ground speed (~3.96), not measured in-game
  JUMP:6.5,GRAV:20,SLIDE_T:0.6,SLIDE_SPEED:7,SLIDE_CD:1.2,
  HP:100,STAB_DMG:34,STAB_RANGE:2.2,STAB_CD:0.6,THROW_DMG:50,THROW_CD:2,THROW_SPEED:35,
  ROUND_S:60,FIRST_TO:6,COUNTDOWN:3,BETWEEN:3,QUEUE_S:2,       // timer 0:59 and "first to 6" seen in your video
  BOT:{RUN:3.4,DMG:20,CD:1.1,THROW_CD:5,THROW_RANGE:14},
  RADIUS:0.35,STEP:0.6,EYE:1.45,PAD_R:2.6
};
const $=id=>document.getElementById(id);
const V=(x,y,z)=>new THREE.Vector3(x,y,z), DOWN=V(0,-1,0);
const DIRS=[V(1,0,0),V(-1,0,0),V(0,0,1),V(0,0,-1)];
const renderer=new THREE.WebGLRenderer({antialias:true});
renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.setSize(innerWidth,innerHeight);
renderer.outputEncoding=THREE.sRGBEncoding;document.body.prepend(renderer.domElement);
const scene=new THREE.Scene();scene.background=new THREE.Color(0x8fc1ee);
const cam=new THREE.PerspectiveCamera(75,innerWidth/innerHeight,0.05,400);scene.add(cam);
scene.add(new THREE.HemisphereLight(0xdfeeff,0xa89060,1.25));
const sun=new THREE.DirectionalLight(0xffffff,1.1);sun.position.set(30,60,20);scene.add(sun);
addEventListener('resize',()=>{renderer.setSize(innerWidth,innerHeight);cam.aspect=innerWidth/innerHeight;cam.updateProjectionMatrix()});

const loader=new THREE.GLTFLoader();
const load=u=>loader.loadAsync(u);   // paths are relative to index.html (serve over http, not file://)
const say=(m,s='')=>{$('msg').textContent=m;$('sub').textContent=s};

// ---------- maps
function prepMap(g){const root=g.scene,col=[];
  root.traverse(o=>{if(!o.isMesh)return;for(let a=o;a;a=a.parent)if(a.userData&&a.userData.collision){o.material.side=THREE.DoubleSide;col.push(o);break}});
  root.updateMatrixWorld(true);return{root,col}}
const rc=new THREE.Raycaster();
function cast(list,o,d,far){rc.set(o,d);rc.near=0;rc.far=far;const h=rc.intersectObjects(list,false);return h.length?h[0]:null}
function clearAround(col,x,y,z,r){for(let i=0;i<8;i++){const a=i*Math.PI/4;if(cast(col,V(x,y+0.9,z),V(Math.cos(a),0,Math.sin(a)),r))return false}return true}
function floorSpots(col,fromY,step,half,minY,maxY){const out=[];
  for(let x=-half;x<=half;x+=step)for(let z=-half;z<=half;z+=step){const g=cast(col,V(x,fromY,z),DOWN,fromY+5);
    if(g&&g.point.y>=minY&&g.point.y<=maxY&&clearAround(col,x,g.point.y,z,2.5))out.push(V(x,g.point.y,z))}return out}

let PLAYER,LOBBY,SANDS,PADS=[],LSPAWN,SPAWNS;
// ---------- weapons (all three GLBs: grip near y=0, tip toward +Y)
function mkKnife(i,len,tipRot){const o=WGLTF[i].scene.clone(true),b=new THREE.Box3().setFromObject(o),s=len/(b.max.y-b.min.y);
  o.scale.setScalar(s);o.position.set(-(b.min.x+b.max.x)/2*s,-b.min.y*s,-(b.min.z+b.max.z)/2*s);
  const w=new THREE.Group();w.add(o);w.rotation.x=tipRot;const g=new THREE.Group();g.add(w);return g}
function setWeapon(i){wIdx=i;try{localStorage.setItem('kd.weapon',i)}catch(e){}
  viewmodel.userData.holder.clear();viewmodel.userData.holder.add(mkKnife(i,0.55,-Math.PI/2));
  const s=M.model.getObjectByName('HandSocketR');if(s){if(M.wep)s.remove(M.wep);M.wep=mkKnife(i,0.6,Math.PI/2);s.add(M.wep)}
  if(S.mode==='lobby')say('LOBBY','Step on a green pad to queue · Knife: '+WEAPONS[i].name+' (keys 1-3)')}
// ---------- actors
function makeActor(tint){const model=PLAYER.scene.clone(true);
  model.traverse(o=>{if(o.isMesh){o.material=o.material.clone();if(tint)o.material.color.offsetHSL(0.5,0,0)}});
  const mixer=new THREE.AnimationMixer(model),acts={};
  PLAYER.animations.forEach(c=>{const a=mixer.clipAction(c);if(['Stab','Throw','Death','Victory'].includes(c.name)){a.setLoop(THREE.LoopOnce,1);a.clampWhenFinished=true}acts[c.name]=a});
  scene.add(model);
  return{pos:V(0,0,0),vy:0,on:false,hp:CFG.HP,yaw:0,pitch:0,model,mixer,acts,cur:null,lock:0,dead:false,slide:0,scd:0,acd:0,tcd:0,sv:V(0,0,0),speed:0}}
function play(a,n,f=0.12,force=false){const nx=a.acts[n];if(!nx||(a.cur===n&&!force))return;
  const pv=a.acts[a.cur];nx.reset().fadeIn(f).play();if(pv&&pv!==nx)pv.fadeOut(f);a.cur=n}
function oneShot(a,n){if(!a.acts[n])return;play(a,n,0.05,true);a.lock=a.acts[n].getClip().duration}
function animate(a,dt){a.mixer.update(dt);if(a.lock>0)a.lock-=dt;
  if(a.lock<=0&&!a.dead)play(a,a.slide>0&&a.acts.Slide?'Slide':!a.on?'Jump':a.speed>0.3?'Run':'Idle')}

function moveActor(a,wish,speed,dt,col){
  const mv=wish.clone().multiplyScalar(speed*dt),len=mv.length();a.speed=speed*(wish.lengthSq()>0?1:0);
  if(len>1e-5){const dir=mv.clone().normalize();
    for(const h of[0.7,1.2]){const hit=cast(col,V(a.pos.x,a.pos.y+h,a.pos.z),dir,CFG.RADIUS+len);
      if(hit&&hit.face){const n=hit.face.normal.clone().transformDirection(hit.object.matrixWorld);n.y=0;
        if(n.lengthSq()>1e-4){n.normalize();const k=mv.dot(n);if(k<0)mv.addScaledVector(n,-k)}}}}
  a.pos.add(mv);
  for(const d of DIRS){const hit=cast(col,V(a.pos.x,a.pos.y+0.8,a.pos.z),d,CFG.RADIUS);if(hit)a.pos.addScaledVector(d,-(CFG.RADIUS-hit.distance))}
  a.vy-=CFG.GRAV*dt;a.pos.y+=a.vy*dt;
  const g=cast(col,V(a.pos.x,a.pos.y+CFG.STEP,a.pos.z),DOWN,CFG.STEP+Math.max(0.2,-a.vy*dt)+0.05);
  if(g&&a.vy<=0&&a.pos.y<=g.point.y+0.02){a.pos.y=g.point.y;a.vy=0;a.on=true}else a.on=false}

// ---------- state
const me=()=>M, S={mode:'boot',score:[0,0],t:0,cd:0,q:0,end:0};
let M,B,map=null,projectiles=[],viewmodel;
const keys={};let yaw=0,pitch=0,locked=false;
const typing=e=>document.body.classList.contains('authing')||(e.target&&e.target.closest&&e.target.closest('#auth'));   // sign-in form open: game ignores keys
addEventListener('keydown',e=>{if(typing(e))return;keys[e.code]=1;if(e.code==='Space')e.preventDefault()});
addEventListener('keyup',e=>{keys[e.code]=0});
document.addEventListener('pointerlockchange',()=>locked=document.pointerLockElement===renderer.domElement);
addEventListener('mousemove',e=>{if(locked||(e.buttons&1&&S.mode==='lobby')){yaw-=e.movementX*0.0022;pitch=Math.max(-1.3,Math.min(1.3,pitch-e.movementY*0.0022))}});
addEventListener('contextmenu',e=>e.preventDefault());
renderer.domElement.addEventListener('mousedown',e=>{
  if(!locked&&S.mode!=='lobby'){renderer.domElement.requestPointerLock();return}
  if(S.mode==='duel'){e.button===2?doThrow(M,true):doStab(M,B,CFG.STAB_DMG,true)}});
addEventListener('keydown',e=>{if(typing(e))return;if(e.code==='KeyF'&&S.mode==='duel')doThrow(M,true);if(S.mode==='lobby'&&/^Digit[1-3]$/.test(e.code))setWeapon(+e.code[5]-1)});
function setMap(m){if(map)scene.remove(map.root);map=m;scene.add(m.root)}
const fwd=(y,p=0)=>V(-Math.sin(y)*Math.cos(p),Math.sin(p),-Math.cos(y)*Math.cos(p));
function hud(on){for(const id of['top','hp','hpt'])$(id).style.display=on?'block':'none';$('cross').style.display=on?'block':'none'}
function popup(t){const d=document.createElement('div');d.className='d';d.textContent=t;document.body.appendChild(d);setTimeout(()=>d.remove(),800)}
function updHud(){$('top').innerHTML=`<b>${S.score[0]}</b> &nbsp;${Math.max(0,Math.ceil(S.t)).toString()}s&nbsp; <i>${S.score[1]}</i>`;
  const p=Math.max(0,M.hp)/CFG.HP;$('hpf').style.width=p*100+'%';$('hpt').textContent=Math.max(0,Math.ceil(M.hp))+' HP';$('vig').style.opacity=(1-p)*0.55}

// ---------- lobby
function toLobby(){S.mode='lobby';setMap(LOBBY);hud(false);viewmodel.visible=false;B.model.visible=false;M.model.visible=true;
  M.pos.copy(LSPAWN);M.vy=0;M.hp=CFG.HP;M.dead=false;M.lock=0;M.cur=null;B.dead=false;projectiles.forEach(p=>scene.remove(p.mesh));projectiles=[];
  $('vig').style.opacity=0;S.q=0;say('LOBBY','Step on a green pad to queue · Knife: '+WEAPONS[wIdx].name+' (keys 1-3)');$('feed').textContent=''}
function lobbyStep(dt){const w=wishDir();moveActor(M,w,CFG.RUN,dt,LOBBY.col);
  if(w.lengthSq()>0)M.model.rotation.y=Math.atan2(w.x,w.z);if(keys.Space&&M.on)M.vy=CFG.JUMP;
  const t=M.pos.clone();t.y+=1.4;cam.position.copy(t).addScaledVector(fwd(yaw,pitch),-5);cam.lookAt(t);
  const on=PADS.find(p=>Math.hypot(p.c.x-M.pos.x,p.c.z-M.pos.z)<CFG.PAD_R&&M.pos.y>p.top-0.4);
  if(on){S.q+=dt;say('QUEUEING 1v1',`Finding opponent… ${Math.max(0,Math.ceil(CFG.QUEUE_S-S.q))}`);if(S.q>=CFG.QUEUE_S)startMatch()}
  else if(S.q>0){S.q=0;say('LOBBY','Step on a green pad to queue · Knife: '+WEAPONS[wIdx].name+' (keys 1-3)')}}
function wishDir(){const f=(keys.KeyW||keys.ArrowUp?1:0)-(keys.KeyS||keys.ArrowDown?1:0),r=(keys.KeyD||keys.ArrowRight?1:0)-(keys.KeyA||keys.ArrowLeft?1:0);
  const a=fwd(yaw),b=V(Math.cos(yaw),0,-Math.sin(yaw));const w=a.multiplyScalar(f).addScaledVector(b,r);w.y=0;return w.lengthSq()>0?w.normalize():w}

// ---------- duel
function startMatch(){S.score=[0,0];setMap(SANDS);M.model.visible=false;B.model.visible=true;viewmodel.visible=true;hud(true);$('help').style.display='block';startRound()}
function startRound(){M.hp=B.hp=CFG.HP;M.dead=B.dead=false;M.lock=B.lock=0;M.cur=B.cur=null;M.slide=0;M.vy=B.vy=0;
  M.pos.copy(SPAWNS[0]);B.pos.copy(SPAWNS[1]);const d=B.pos.clone().sub(M.pos);yaw=Math.atan2(-d.x,-d.z);pitch=0;
  B.yaw=Math.atan2(-d.x*-1,-d.z*-1);M.acd=M.tcd=B.acd=B.tcd=1;B.tcd=CFG.BOT.THROW_CD;
  projectiles.forEach(p=>scene.remove(p.mesh));projectiles=[];S.mode='count';S.cd=CFG.COUNTDOWN;S.t=CFG.ROUND_S;$('vig').style.opacity=0;
  say('FIRST TO '+CFG.FIRST_TO,'');$('feed').textContent=''}
function endRound(w,why){if(S.mode!=='duel')return;S.mode='between';S.cd=CFG.BETWEEN;
  if(w>=0){S.score[w]++;(w===0?B:M).dead=true;oneShot(w===0?B:M,'Death');(w===0?B:M).lock=1e9;oneShot(w===0?M:B,'Victory');$('feed').textContent=w===0?'Eliminated Bot':'Eliminated by Bot'}
  else $('feed').textContent='Time up';
  if(S.score[0]>=CFG.FIRST_TO||S.score[1]>=CFG.FIRST_TO){S.mode='end';S.end=4;say(S.score[0]>S.score[1]?'VICTORY':'DEFEAT',S.score[0]+' - '+S.score[1])}
  else say(w===0?'POINT!':w===1?'POINT LOST':'DRAW',why||'')}
function damage(t,n,by){if(t.dead||S.mode!=='duel')return;t.hp-=n;if(t===B)popup(Math.round(n));if(t.hp<=0)endRound(by===M?0:1)}
const flatDist=(a,b)=>Math.hypot(a.pos.x-b.pos.x,a.pos.z-b.pos.z);
function doStab(a,t,dmg,isMe){if(a.acd>0||a.dead||S.mode!=='duel')return;a.acd=isMe?CFG.STAB_CD:CFG.BOT.CD;
  if(isMe)viewmodel.userData.t=0;else oneShot(a,'Stab');
  const to=t.pos.clone().sub(a.pos);const f=isMe?fwd(yaw):V(Math.sin(a.model.rotation.y),0,Math.cos(a.model.rotation.y));
  const d=Math.hypot(to.x,to.z);if(d<CFG.STAB_RANGE&&Math.abs(to.y)<1.5&&(d<0.01||(f.x*to.x+f.z*to.z)/d>0.4))damage(t,dmg,a)}
function doThrow(a,isMe){if(a.tcd>0||a.dead||S.mode!=='duel')return;a.tcd=isMe?CFG.THROW_CD:CFG.BOT.THROW_CD;
  const o=a.pos.clone();o.y+=CFG.EYE;const t=isMe?o.clone():null;let dir;
  if(isMe){dir=fwd(yaw,pitch)}else{dir=M.pos.clone();dir.y+=1.0;dir.sub(o).normalize();oneShot(a,'Throw')}
  const mesh=mkKnife(isMe?wIdx:0,0.5,Math.PI/2);scene.add(mesh);
  projectiles.push({mesh,pos:o.addScaledVector(dir,0.6),vel:dir.multiplyScalar(CFG.THROW_SPEED),owner:a,life:3})}
function projStep(dt){for(const p of projectiles){const step=p.vel.clone().multiplyScalar(dt),l=step.length();p.life-=dt;
    const h=cast(map.col,p.pos,step.clone().normalize(),l);if(h){p.life=0;continue}
    p.pos.add(step);p.mesh.position.copy(p.pos);p.mesh.lookAt(p.pos.clone().add(p.vel));
    const t=p.owner===M?B:M;if(!t.dead&&p.pos.distanceTo(V(t.pos.x,t.pos.y+1,t.pos.z))<0.7){p.life=0;damage(t,CFG.THROW_DMG,p.owner)}}
  projectiles=projectiles.filter(p=>{if(p.life<=0)scene.remove(p.mesh);return p.life>0})}
function botStep(dt){const t=M.pos,to=t.clone().sub(B.pos);to.y=0;const d=to.length();let w=V(0,0,0);
  if(S.mode==='duel'&&!B.dead&&!M.dead){B.model.rotation.y=Math.atan2(to.x,to.z);
    if(d>1.4){w=to.clone().normalize();if(B.stuck>0){w.applyAxisAngle(V(0,1,0),B.sdir);B.stuck-=dt}}
    const before=B.pos.clone();moveActor(B,w,CFG.BOT.RUN,dt,map.col);
    B.prog=(B.prog||0)+(B.pos.distanceTo(before)<CFG.BOT.RUN*dt*0.3&&w.lengthSq()>0?dt:-B.prog*0.2);
    if(B.prog>0.6){B.stuck=1;B.sdir=(Math.random()<0.5?1:-1)*1.2;B.prog=0;if(B.on)B.vy=CFG.JUMP}
    if(d<CFG.STAB_RANGE-0.3)doStab(B,M,CFG.BOT.DMG,false);
    else if(d>6&&d<CFG.BOT.THROW_RANGE&&Math.random()<dt*0.6)doThrow(B,false)}
  else moveActor(B,w,0,dt,map.col)}

function duelStep(dt){
  if(S.mode==='count'){S.cd-=dt;say(Math.ceil(S.cd)+'','FIRST TO '+CFG.FIRST_TO+' POINTS');if(S.cd<=0){S.mode='duel';say('','')}}
  else if(S.mode==='duel'){S.t-=dt;if(S.t<=0)endRound(M.hp>B.hp?0:B.hp>M.hp?1:-1,'')}
  else if(S.mode==='between'||S.mode==='end'){S.cd-=dt;if(S.mode==='end'){S.end-=dt;if(S.end<=0){document.exitPointerLock();toLobby()}}else if(S.cd<=0)startRound()}
  const live=S.mode==='duel';
  M.acd-=dt;M.tcd-=dt;B.acd-=dt;B.tcd-=dt;M.scd-=dt;
  let w=live&&!M.dead?wishDir():V(0,0,0),sp=CFG.RUN;
  if(live&&(keys.ShiftLeft||keys.KeyC)&&M.on&&M.scd<=0&&M.slide<=0){M.slide=CFG.SLIDE_T;M.scd=CFG.SLIDE_CD;M.sv=(w.lengthSq()>0?w.clone():fwd(yaw).setY(0).normalize())}
  if(M.slide>0){M.slide-=dt;w=M.sv;sp=CFG.SLIDE_SPEED}
  if(live&&keys.Space&&M.on&&!M.dead)M.vy=CFG.JUMP;
  moveActor(M,w,sp,dt,map.col);botStep(dt);projStep(dt);
  cam.position.set(M.pos.x,M.pos.y+(M.slide>0?CFG.EYE*0.55:CFG.EYE),M.pos.z);
  cam.rotation.set(M.dead?-0.6:pitch,yaw,0,'YXZ');
  const vt=viewmodel.userData.t;viewmodel.userData.t=vt+dt*4;
  const k=vt<1?Math.sin(vt*Math.PI):0;const kn=viewmodel.userData.holder;kn.position.set(0.3,-0.25+0.1*k,-0.8-0.55*k);kn.rotation.x=-0.4+1.2*k;
  if(M.pos.y<-30){M.pos.copy(SPAWNS[0]);M.vy=0}if(B.pos.y<-30){B.pos.copy(SPAWNS[1]);B.vy=0}
  B.model.position.copy(B.pos);updHud()}

// ---------- main
let last=performance.now();
function frame(now){requestAnimationFrame(frame);const dt=Math.min(0.05,(now-last)/1000);last=now;
  if(S.mode==='lobby')lobbyStep(dt);else if(S.mode!=='boot')duelStep(dt);
  if(M){M.model.position.copy(M.pos);animate(M,dt);animate(B,dt);B.model.position.copy(B.pos)}
  renderer.render(scene,cam)}
function buildViewmodel(){viewmodel=new THREE.Group();const y=new THREE.MeshLambertMaterial({color:0xffe600});
  const arm=(x)=>{const m=new THREE.Mesh(new THREE.BoxGeometry(0.18,0.18,0.9),y);m.position.set(x,-0.38,-0.7);m.rotation.set(-0.25,x>0?-0.15:0.15,0);return m};
  const kn=new THREE.Group();viewmodel.userData.holder=kn;
  viewmodel.add(arm(0.3),arm(-0.3),kn);viewmodel.userData.t=2;cam.add(viewmodel);viewmodel.visible=false}
say('LOADING…');   // opened from file://? fetch is blocked: run `python3 -m http.server`
Promise.all([load(PATH.player),load(PATH.lobby),load(PATH.sands),...WEAPONS.map(w=>load(w.file))]).then(([p,l,s,...w])=>{
  PLAYER=p;WGLTF=w;LOBBY=prepMap(l);SANDS=prepMap(s);
  LOBBY.root.traverse(o=>{const m=/^PlayerStart1_\d+$/.exec(o.name);if(m){const b=new THREE.Box3().setFromObject(o),c=new THREE.Vector3();b.getCenter(c);PADS.push({c,top:b.max.y,name:o.name})}});
  const ls=floorSpots(LOBBY.col,8,5,60,0,3).filter(v=>!PADS.some(p=>Math.hypot(p.c.x-v.x,p.c.z-v.z)<CFG.PAD_R+1));
  const sp=floorSpots(SANDS.col,3,3,24,0.3,1.3);
  if(!ls.length||sp.length<2||!PADS.length)throw new Error(`setup failed: lobby spots ${ls.length}, pads ${PADS.length}, sands spots ${sp.length}`);
  LSPAWN=ls.reduce((a,b)=>Math.hypot(a.x,a.z)<Math.hypot(b.x,b.z)?a:b);   // spawns derived from geometry; Sands.glb has no spawn nodes
  let best=-1;for(const a of sp)for(const b of sp){const d=a.distanceTo(b);if(d>best){best=d;SPAWNS=[a,b]}}
  M=makeActor(false);B=makeActor(true);buildViewmodel();setWeapon(wIdx);
  {const hs=B.model.getObjectByName('HandSocketR');if(hs)hs.add(mkKnife(0,0.6,Math.PI/2))}   // bot always carries the default knife
  toLobby();S.mode='lobby';requestAnimationFrame(frame);
}).catch(e=>{console.error(e);say('LOAD ERROR',String(e.message||e))});
