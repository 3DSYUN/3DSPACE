// Runs in the RC5 render closure so Logo changes use its existing mesh and texture path.
(() => {
  const hall = JSON.parse(W("hallState").textContent);
  const status = W("saveStatus"), pick = W("pickLogo"), file = W("logoFile"), publish = W("publishHall");
  let busy = false, baseline, failedSnapshot, blocked=false;
  const refs = new Map(), files = new Map(hall.assets.map(a=>[a.id,a]));
  const envInputs = () => [...document.querySelectorAll("#environment-manager-panel [data-k]")];
  let building;

  // ---- 手机端手动横屏（微信等不能随系统旋转时，用小图标把画面自动旋转 90°）----
  const orientation = { forced: false, active: false, installed: false };
  let origGetRect = null;
  const realViewportW = () => document.documentElement.clientWidth || window.innerWidth || 0;
  const realViewportH = () => document.documentElement.clientHeight || window.innerHeight || 0;
  function installViewportOverrides() {
    if (orientation.installed) return;
    orientation.installed = true;
    try {
      Object.defineProperty(window, "innerWidth", { configurable: true, enumerable: true,
        get() { return orientation.active ? realViewportH() : realViewportW(); } });
      Object.defineProperty(window, "innerHeight", { configurable: true, enumerable: true,
        get() { return orientation.active ? realViewportW() : realViewportH(); } });
    } catch (e) {}
    try {
      const mx = Object.getOwnPropertyDescriptor(MouseEvent.prototype, "clientX");
      const my = Object.getOwnPropertyDescriptor(MouseEvent.prototype, "clientY");
      if (mx && my && mx.get && my.get) {
        const gx = mx.get, gy = my.get;
        Object.defineProperty(MouseEvent.prototype, "clientX", { configurable: true, enumerable: mx.enumerable,
          get() { const x = gx.call(this), y = gy.call(this); return orientation.active ? y : x; } });
        Object.defineProperty(MouseEvent.prototype, "clientY", { configurable: true, enumerable: my.enumerable,
          get() { const x = gx.call(this), y = gy.call(this); return orientation.active ? realViewportW() - x : y; } });
      }
    } catch (e) {}
    try {
      if (!origGetRect && typeof Element !== "undefined") {
        origGetRect = Element.prototype.getBoundingClientRect;
        Element.prototype.getBoundingClientRect = function () {
          const r = origGetRect.call(this);
          if (!orientation.active) return r;
          const rw = realViewportW();
          const x = r.top, y = rw - (r.left + r.width), w = r.height, h = r.width;
          return { x, y, left: x, top: y, right: x + w, bottom: y + h, width: w, height: h,
                   toJSON() { return { x, y, left: x, top: y, right: x + w, bottom: y + h, width: w, height: h }; } };
        };
      }
    } catch (e) {}
  }
  function applyOrientation() {
    const rw = realViewportW(), rh = realViewportH();
    const active = orientation.forced && rw < rh;
    const changed = orientation.active !== active;
    orientation.active = active;
    installViewportOverrides();
    const b = document.body;
    b.classList.toggle("forceLandscape", active);
    b.style.width = active ? rh + "px" : "";
    b.style.height = active ? rw + "px" : "";
    const btn = document.getElementById("mRotate");
    if (btn) {
      btn.textContent = active ? "↺" : "↻";
      const label = active ? "恢复竖屏" : "横屏查看";
      btn.title = label;
      btn.setAttribute("aria-label", label);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    }
    if (changed) {
      try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    }
  }
  function initOrientation() {
    const btn = document.getElementById("mRotate");
    if (btn && !btn.dataset.ready) {
      btn.dataset.ready = "1";
      btn.addEventListener("click", async e => {
        e.preventDefault(); e.stopPropagation();
        try { window.ShowroomUnlockAudio && window.ShowroomUnlockAudio(); } catch (err) {}
        const rw = realViewportW(), rh = realViewportH();
        if (rw >= rh && !orientation.active) {   // 设备本身已横屏时先尝试回到竖屏锁定状态
          try { await (document.documentElement.requestFullscreen && document.documentElement.requestFullscreen()); } catch (err) {}
          if (screen.orientation && screen.orientation.lock) {
            try { await screen.orientation.lock("portrait"); } catch (err) {}
          }
          orientation.forced = true;
          applyOrientation();
          return;
        }
        const next = !orientation.forced;
        orientation.forced = next;
        if (next && screen.orientation && screen.orientation.lock && document.fullscreenElement) {
          try { await screen.orientation.lock("landscape"); } catch (err) {}
        }
        applyOrientation();
      });
    }
    const sync = () => {
      const rw = realViewportW(), rh = realViewportH();
      if (orientation.forced && rw >= rh) orientation.forced = false;
      applyOrientation();
    };
    window.addEventListener("resize", sync);
    window.addEventListener("orientationchange", () => setTimeout(sync, 120));
    applyOrientation();
  }

  // ---- 展厅视频声音开关（客户端默认静音自动播放，点小喇叭可打开声音）----
  const videos = [];
  let videoSoundOn = false;
  function updateVideoSoundButton() {
    const btn = document.getElementById("videoSoundBtn");
    if (!btn) return;
    const label = videoSoundOn ? "关闭视频声音" : "打开视频声音";
    btn.textContent = videoSoundOn ? "🔊" : "🔇";
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.style.background = videoSoundOn ? "#145581" : "rgba(255,255,255,.92)";
    btn.style.color = videoSoundOn ? "#fff" : "#1d1d1f";
  }
  function ensureVideoSoundButton() {
    if (!videos.length || document.getElementById("videoSoundBtn")) { updateVideoSoundButton(); return; }
    const btn = document.createElement("button");
    btn.id = "videoSoundBtn"; btn.type = "button";
    btn.setAttribute("aria-label", "打开视频声音"); btn.title = "打开视频声音";
    btn.style.cssText = "position:fixed;z-index:32;right:calc(12px + var(--sar,0px));bottom:calc(132px + var(--sab,0px));width:46px;height:46px;border:0;border-radius:50%;background:rgba(255,255,255,.92);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);box-shadow:0 6px 20px rgba(0,0,0,.14);font-size:19px;cursor:pointer;display:flex;align-items:center;justify-content:center;color:#1d1d1f";
    btn.addEventListener("click", e => {
      e.preventDefault(); e.stopPropagation();
      videoSoundOn = !videoSoundOn;
      for (const v of videos) {
        try { v.muted = !videoSoundOn; v.volume = 1; if (videoSoundOn) v.play().catch(() => {}); } catch (err) {}
      }
      try { window.ShowroomUnlockAudio && window.ShowroomUnlockAudio(); } catch (err) {}
      updateVideoSoundButton();
    });
    document.body.appendChild(btn);
    updateVideoSoundButton();
  }

  // ---- 电视频道：多视频挂接、画面下方切换图标、5m 近距播放 / 3 分钟复位 ----
  const screenChannels = new Map();   // uid -> [mediaId, ...] 第 1 个为片头
  const screenStates = new Map();     // uid -> 屏幕播放状态
  const SCREEN_NEAR = 5;              // 距离电视 5 米内播放
  const SCREEN_RESET_MS = 180000;     // 离开 3 分钟复位到片头
  function createScreenVideo() {
    const v=document.createElement("video");
    v.muted=!videoSoundOn;v.loop=true;v.playsInline=true;v.preload="auto";
    v.setAttribute("playsinline","");v.setAttribute("webkit-playsinline","");v.setAttribute("x5-playsinline","");
    v.style.cssText="position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0;pointer-events:none";
    document.body.appendChild(v);
    return v;
  }
  function activeCamera() {
    try { return (typeof At !== "undefined" && At) || (typeof Be !== "undefined" && Be) || null; } catch (e) { return null; }
  }
  function screenDistance(st) {
    const cam=activeCamera();
    if(!cam || !st || !st.mesh) return Infinity;
    try {
      st.mesh.updateWorldMatrix(true,false);
      cam.updateWorldMatrix(true,false);
      const p=new T(); st.mesh.getWorldPosition(p);
      const c=new T(); cam.getWorldPosition(c);
      return p.distanceTo(c);
    } catch (e) { return Infinity; }
  }
  function isScreenNear(st) { return screenDistance(st) <= SCREEN_NEAR; }
  function proximityEnabled() { return hall.mode !== "edit"; }
  function updateScreenOverlayLabel(st) {
    if(!st || !st.overlay) return;
    const n=st.channels.length, i=st.current+1;
    const tip=`切换电视频道（${i}/${n}）`;
    st.overlay.textContent="⇄"; st.overlay.title=tip; st.overlay.setAttribute("aria-label",tip);
  }
  function ensureScreenOverlay(st) {
    if(!st.overlay) {
      const b=document.createElement("button");
      b.type="button"; b.className="screenChannelBtn";
      b.style.cssText="position:fixed;z-index:34;width:32px;height:32px;border-radius:50%;border:1px solid rgba(255,255,255,.88);background:rgba(15,23,42,.72);color:#fff;font:700 16px/1 system-ui;display:none;align-items:center;justify-content:center;cursor:pointer;box-shadow:0 4px 14px rgba(0,0,0,.28);padding:0;touch-action:manipulation";
      b.addEventListener("click", e => {
        e.preventDefault(); e.stopPropagation();
        try { window.ShowroomUnlockAudio && window.ShowroomUnlockAudio(); } catch (err) {}
        if (st.switching || st.channels.length < 2) return;
        switchScreenChannel(st, (st.current + 1) % st.channels.length);
      });
      document.body.appendChild(b);
      st.overlay=b;
    }
    updateScreenOverlayLabel(st);
  }
  function positionScreenOverlay(st) {
    const b=st.overlay; if(!b) return;
    if(!st.mesh || st.channels.length < 2 || st.hidden) { b.style.display="none"; return; }
    const cam=activeCamera();
    if(!cam) { b.style.display="none"; return; }
    try {
      const m=st.mesh, geo=m.geometry;
      m.updateWorldMatrix(true,false); cam.updateWorldMatrix(true,false);
      if(!geo.boundingBox) geo.computeBoundingBox();
      const bb=geo.boundingBox;
      const worldCenter=new T((bb.min.x+bb.max.x)/2,(bb.min.y+bb.max.y)/2,(bb.min.z+bb.max.z)/2).applyMatrix4(m.matrixWorld);
      const view=worldCenter.clone().applyMatrix4(cam.matrixWorldInverse);
      if(view.z >= 0) { b.style.display="none"; return; }
      const pts=[[bb.min.x,bb.min.y,bb.min.z],[bb.max.x,bb.min.y,bb.min.z],[bb.max.x,bb.max.y,bb.max.z],[bb.min.x,bb.max.y,bb.max.z]];
      let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
      for(const [x,y,z] of pts) {
        const p=new T(x,y,z).applyMatrix4(m.matrixWorld).project(cam);
        if(!isFinite(p.x)||!isFinite(p.y)) { b.style.display="none"; return; }
        const sx=(p.x+1)/2*innerWidth, sy=(1-p.y)/2*innerHeight;
        minX=Math.min(minX,sx); maxX=Math.max(maxX,sx); minY=Math.min(minY,sy); maxY=Math.max(maxY,sy);
      }
      const w=maxX-minX, h=maxY-minY;
      if(w<20 || h<20 || maxX<0 || minX>innerWidth || maxY<0 || minY>innerHeight) { b.style.display="none"; return; }
      let x=(minX+maxX)/2, y=maxY-16;
      x=Math.max(18,Math.min(innerWidth-18,x));
      y=Math.max(18,Math.min(innerHeight-18,y));
      b.style.left=x+"px"; b.style.top=y+"px"; b.style.transform="translate(-50%,-50%)"; b.style.display="flex";
    } catch (e) { b.style.display="none"; }
  }
  async function switchScreenChannel(st, index, opts={}) {
    if(!st || st.switching || !st.video || !st.channels.length) return;
    const n=st.channels.length;
    index=((index%n)+n)%n;
    if(!opts.force && index===st.current) return;
    const aid=st.channels[index], a=files.get(aid);
    if(!a) return;
    st.switching=true;
    try {
      const v=st.video;
      v.pause();
      await new Promise((ok,no)=>{
        const done=()=>{v.removeEventListener("loadeddata",onload);v.removeEventListener("error",onerr);};
        const onload=()=>{done();ok();};
        const onerr=()=>{done();no(Error("无法播放该视频，请使用 H.264 MP4 或 WebM"));};
        v.addEventListener("loadeddata",onload); v.addEventListener("error",onerr);
        v.src=`/media/${aid}`; v.load();
      });
      st.current=index;
      try { v.currentTime=0; } catch (e) {}
      if(st.mesh && st.mesh.userData) st.mesh.userData.videoName=a.name||"";
      if(st.mesh) km(st.mesh);
      updateScreenOverlayLabel(st);
      if(proximityEnabled()) {
        const near=isScreenNear(st);
        st.inside=near;
        st.leaveSince=near?null:Date.now();
        if(near && !opts.pauseOnly) v.play().catch(()=>{}); else v.pause();
      } else if(!opts.pauseOnly) {
        v.play().catch(()=>{});
      }
    } catch (e) {
      status.textContent=`视频切换失败：${e.message}`;
    } finally { st.switching=false; }
  }
  function updateScreenPlayback(st, now) {
    if(!st || !st.video || !st.mesh || st.switching) return;
    if(!proximityEnabled()) {
      st.inside=false; st.leaveSince=null;
      if(st.video.paused) st.video.play().catch(()=>{});
      return;
    }
    const near=isScreenNear(st);
    if(near) {
      st.inside=true; st.leaveSince=null;
      if(st.video.paused) st.video.play().catch(()=>{});
    } else {
      if(!st.video.paused) st.video.pause();
      if(st.inside || st.leaveSince==null) { st.inside=false; st.leaveSince=now; }
      if(st.leaveSince!=null && now-st.leaveSince>=SCREEN_RESET_MS) {
        st.leaveSince=null;
        if(st.current!==0 || (st.video.currentTime||0)>0.05) {
          if(st.current===0) {
            try { st.video.pause(); st.video.currentTime=0; } catch (e) {}
            updateScreenOverlayLabel(st);
          } else {
            switchScreenChannel(st, 0, {pauseOnly:true, force:true});
          }
        }
      }
    }
  }
  let screenFrameLast=0;
  function screenFrame(ts) {
    requestAnimationFrame(screenFrame);
    if(ts-screenFrameLast < 80) return;
    screenFrameLast=ts;
    const now=Date.now();
    for(const st of screenStates.values()) {
      updateScreenPlayback(st, now);
      positionScreenOverlay(st);
    }
  }
  function initScreenChannels() {
    for(const [uid,ids] of Object.entries(hall.config.screenChannels||{})) {
      const obj=Oc[uid];
      if(!obj || !Oa(obj) || !Array.isArray(ids)) continue;
      const list=ids.map(Number).filter(id=>files.get(id)?.kind==="video");
      if(list.length) screenChannels.set(uid,list);
    }
    for(const [uid,id] of Object.entries(hall.config.resources||{})) {
      const obj=Oc[uid];
      if(!obj || !Oa(obj) || files.get(id)?.kind!=="video") continue;
      let list=screenChannels.get(uid)||[];
      if(!list.length) list=[id];
      else if(list[0]!==id && !list.includes(id)) list.unshift(id);
      screenChannels.set(uid,list);
    }
  }
  function refreshChannelEditor() {
    const box=W("v2channelBox"); if(!box) return;
    const uid=W("position")?.value, obj=Oc[uid], isScreen=!!(obj && Oa(obj));
    box.hidden=!isScreen; if(!isScreen) return;
    const list=screenChannels.get(uid)||[];
    const holder=W("v2channelList"); holder.replaceChildren();
    if(!list.length) {
      const p=document.createElement("p"); p.style.cssText="margin:2px 0;font-size:12px;color:#6b7280"; p.textContent="还没有视频频道"; holder.append(p);
    }
    list.forEach((id,i)=>{
      const a=files.get(id)||{name:"#"+id};
      const row=document.createElement("div"); row.style.cssText="display:flex;align-items:center;gap:4px;margin:3px 0;font-size:12px";
      const label=document.createElement("span"); label.style.cssText="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
      label.textContent=(i===0?"片头 · ":"")+(a.name||("#"+id));
      row.append(label);
      if(i>0) {
        const up=document.createElement("button"); up.type="button"; up.textContent="↑"; up.title="上移频道";
        up.onclick=()=>moveScreenChannel(uid,i,-1); row.append(up);
      }
      if(list.length>1) {
        const rm=document.createElement("button"); rm.type="button"; rm.textContent="×"; rm.title="移除频道";
        rm.onclick=()=>removeScreenChannel(uid,i); row.append(rm);
      }
      holder.append(row);
    });
    const sel=W("v2channelAsset");
    if(sel) {
      const used=new Set(list);
      const avail=hall.assets.filter(a=>a.kind==="video" && !used.has(a.id));
      sel.replaceChildren(new Option(avail.length?"选择视频素材":"（暂无其他视频素材）",""));
      for(const a of avail) sel.append(new Option(`${a.name} · ${(a.size/1048576).toFixed(1)} MB`,String(a.id)));
      sel.disabled=!avail.length;
    }
    const add=W("v2channelAdd");
    if(add) add.disabled=!(sel && sel.value);
    const hint=W("v2channelHint");
    if(hint) hint.textContent=list.length>1?"浏览器端电视画面下方有 ⇄ 图标可切换频道；5 米内播放，离开暂停，3 分钟不回来复位到第 1 个片头。":"添加多个视频后可切换频道；只挂 1 个视频时行为与原电视一致。";
  }
  async function persistChannels(uid, activeId) {
    const list=(screenChannels.get(uid)||[]).slice();
    if(list.length) refs.set(uid,list[0]);
    const st=screenStates.get(uid);
    if(st) {
      st.channels=list.slice();
      if(list.length) {
        ensureScreenOverlay(st); updateScreenOverlayLabel(st);
        let idx=activeId!=null?list.indexOf(activeId):st.current;
        if(idx<0) idx=0;
        await switchScreenChannel(st, idx, {force:true});
      }
    } else if(list.length) {
      await mount(uid, list[0], {});
    }
    refreshChannelEditor();
    if(Rt && Rt.userData && Rt.userData.uid===uid) jt();
    await flush();
  }
  async function addScreenChannel(uid, id) {
    if(!id) return;
    const list=(screenChannels.get(uid)||[]).slice();
    if(!list.includes(id)) list.push(id);
    screenChannels.set(uid,list);
    const st=screenStates.get(uid);
    const activeId=st ? st.channels[st.current] : list[0];
    await persistChannels(uid, activeId);
  }
  async function removeScreenChannel(uid, index) {
    const list=(screenChannels.get(uid)||[]).slice();
    if(list.length<=1 || index<0 || index>=list.length) return;
    const st=screenStates.get(uid);
    const activeId=st ? st.channels[st.current] : list[0];
    const removed=list.splice(index,1)[0];
    screenChannels.set(uid,list);
    await persistChannels(uid, activeId===removed?list[0]:activeId);
  }
  async function moveScreenChannel(uid, index, delta) {
    const list=(screenChannels.get(uid)||[]).slice();
    const j=index+delta; if(j<0||j>=list.length) return;
    const st=screenStates.get(uid);
    const activeId=st ? st.channels[st.current] : list[0];
    [list[index],list[j]]=[list[j],list[index]];
    screenChannels.set(uid,list);
    await persistChannels(uid, activeId);
  }
  function disposeScreenState(uid) {
    const st=screenStates.get(uid);
    if(!st) return;
    try { if(st.video) { st.video.pause(); st.video.remove(); const i=videos.indexOf(st.video); if(i>=0)videos.splice(i,1); } } catch (e) {}
    if(st.overlay) st.overlay.remove();
    screenStates.delete(uid);
  }
  const snapshot = () => {
    const cfg=buildConfig();
    const plan=building.snapshot();
    if(plan!==undefined && plan!==null)cfg.architecture=plan;
    cfg.removedParts=[...originalIds].filter(uid=>!Oc[uid]);
    const v3=window.ShowroomV3?.config();
    if(v3!==undefined)cfg.v3=v3;
    cfg.environment=Object.fromEntries(envInputs().map(e=>[e.dataset.k,e.value]));
    cfg.roam=JSON.parse(v2Local.getItem("roam_settings") || "null");
    for (const [uid,list] of screenChannels) if(list.length) refs.set(uid,list[0]);
    cfg.resources={};
    cfg.display={};
    if(cfg.guide)cfg.guide.logo=null;
    for (const [uid,id] of refs) {
      if(uid==="badge"){if(window.ShowroomGuide.config.logo)cfg.resources.badge=id;continue;}
      const obj=Oc[uid];
      if (!obj || !Di.includes(obj)) continue;
      cfg.resources[uid]=id;
      const surf=ad(obj)[0], ex=kc(obj)?.userData;
      cfg.display[uid]={fit:surf?.userData.fit||ex?.fit||"contain",keyed:ex?.keyed};
    }
    cfg.screenChannels={};
    for (const [uid,list] of screenChannels) {
      const obj=Oc[uid];
      if(!obj || !Di.includes(obj) || !list.length) continue;
      if(list.length>1) cfg.screenChannels[uid]=list.slice();
    }
    if(hall.logo)for(const obj of Di){
      const m=ad(obj).find(x=>x.name==="logo_surface");
      if(m)cfg.display[obj.userData.uid]={fit:m.userData.fit||"contain"};
    }
    return JSON.stringify(cfg);
  };
  const accepts=(obj,kind)=>Fa(obj)?kind==="model"||kind==="image":obj.userData.code==="F6"?(kind==="model"||(ad(obj).length>0&&kind==="image")):ad(obj).length>0&&(kind==="image"||!!Oa(obj)&&kind==="video");
  SandBridge.remember=function(uid,asset){
    if(hall.assets&&!hall.assets.some(a=>a.id===asset.id))hall.assets.push(asset);
    files.set(asset.id,asset);refs.set(uid,asset.id);
  };
  SandBridge.forget=function(uid){
    const id=refs.get(uid);
    if(id!==undefined){refs.delete(uid);files.delete(id);}
  };
  function targets(uid) {
    const positions=W("position");
    positions.replaceChildren(...Di.filter(o=>Fa(o)||ad(o).length)
      .map(o=>new Option(`${o.userData.uid} · ${Cr[o.userData.code].name}`,o.userData.uid)),new Option("导购胸牌","badge"));
    if(uid && [...positions.options].some(o=>o.value===uid))positions.value=uid;
    choices();
  }
  function choices() {
    const uid=W("position").value, obj=Oc[uid], select=W("resource");
    select.replaceChildren(...hall.assets.filter(a=>uid==="badge"?a.kind==="image":obj && accepts(obj,a.kind)).map(a=>new Option(a.name,a.id)));
    if(refs.has(uid))select.value=refs.get(uid);
    W("bindResource").disabled=!select.options.length;
    W("clearResource").disabled=!refs.has(uid);
    refreshChannelEditor();
  }
  async function mount(uid,id,cfg) {
    const obj=Oc[uid],a=files.get(id);
    if(uid==="badge" && a?.kind==="image"){
      const img=new Image();img.src=`/media/${id}`;await img.decode();
      window.ShowroomGuide.apply({logo:img.src,followLogo:cfg.guide?.followLogo??false});refs.set(uid,id);return;
    }
    if(!obj)return;   // 旧配置里已不存在的部件（如 case1）直接忽略，避免编辑区报错
    if(!a||!accepts(obj,a.kind))throw Error(`素材与位置不匹配：${uid}`);
    if(obj.userData.code==="F6" && a.kind==="model"){
      await sandLoadModel(obj,a,cfg!==hall.config);
      refs.set(uid,id);if(Rt)jt();return;
    }
    const url=`/media/${id}`, slot=Fa(obj), options=cfg.display?.[uid]||{};
    const ex=cfg.exhibits?.find(e=>e.instance===uid)||{};
    if(a.kind==="model") {
      const loader=await window.ShowroomCreateAvatarLoader();
      loader.setDRACOLoader(ld);
      const model=(await loader.loadAsync(url)).scene, group=new Xe(), inner=new Xe();
      let tris=0;
      model.traverse(o=>{if(o.isMesh){o.castShadow=o.receiveShadow=true;tris+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;}});
      const size=new Ht().setFromObject(model).getSize(new T()), max=Math.max(size.x,size.y,size.z);
      if(!(max>0))throw Error("模型没有可显示的网格");
      inner.add(model);group.add(inner);group.name="exhibit";
      group.userData={kind:"3d",file:a.name,fit:ex.fit==="real"?"real":"fit",rotY:ex.rotY||0,unit:max>50?.001:max>8?.01:1,unitNote:"",tris:Math.round(tris),mb:(a.size/1048576).toFixed(1),spinSpeed:ex.spin===true?0.32:0,rigOff:ex.rig===false};
      Hm(slot,group);Wm(slot);inner.rotation.y=gt.degToRad(group.userData.rotY);
    } else if(a.kind==="video") {
      const mesh=Oa(obj);
      let channels=(screenChannels.get(uid)||[id]).slice();
      if(channels[0]!==id) channels=[id,...channels.filter(x=>x!==id)];
      screenChannels.set(uid,channels);
      disposeScreenState(uid);
      const v=createScreenVideo();
      v.muted=!videoSoundOn;
      await new Promise((ok,no)=>{v.onloadeddata=ok;v.onerror=()=>no(Error("无法播放该视频，请使用 H.264 MP4 或 WebM"));v.src=url;});
      Zu(mesh);const tex=new Wo(v);tex.colorSpace=ht;
      Object.assign(mesh.userData,{video:v,vtex:tex,videoName:a.name,fit:options.fit||"contain",origMat:mesh.material});
      mesh.material=new Hn({color:328966,roughness:.25});km(mesh);
      videos.push(v);ensureVideoSoundButton();
      const st={uid,obj,mesh,video:v,channels,current:0,inside:false,leaveSince:null,switching:false,overlay:null};
      screenStates.set(uid,st);
      ensureScreenOverlay(st);
      if(proximityEnabled()) {
        const near=isScreenNear(st);
        st.inside=near; st.leaveSince=near?null:Date.now();
        if(near) v.play().catch(()=>{}); else v.pause();
      } else {
        v.play().catch(e=>{if(e.name!=="NotAllowedError")status.textContent=`视频播放失败：${e.message}`;});
      }
    } else {
      if(Oa(obj)) { disposeScreenState(uid); screenChannels.delete(uid); }
      const img=new Image();img.src=url;await img.decode();
      if(slot){
        const group=new Xe(),board=new We(new Mn(1,1),new Gt({transparent:true,alphaTest:.04,side:Kt,toneMapped:false}));
        board.name="exhibit_2d";const shadow=new We(new Mn(1,1).rotateX(-Math.PI/2),new Gt({map:JM,transparent:true,depthWrite:false}));
        shadow.name="exhibit_shadow";shadow.position.y=.004;group.add(board,shadow);
        group.userData={kind:"2d",file:a.name,img,keyed:!!options.keyed,height:ex.height||Math.min(slot.userData.size.h,1.6),billboard:board};
        Hm(slot,group);Gm(slot);Vm(slot);zc.push(slot);
      }else for(const mesh of ad(obj)){
        if(mesh.userData.video)Zu(mesh);
        Object.assign(mesh.userData,{img,imgBg:HM(img),fit:options.fit||"contain"});$c(mesh);
      }
    }
    if(slot){
      slot.userData.exhibit.scale.setScalar(Dn(ex.scale,1,.1,3));
      rebuildCad();
    }
    refs.set(uid,id);mi();if(Rt)jt();
  }
  async function flush() {
    if (!pick||baseline===undefined||busy||blocked)return false;
    const cfg=snapshot();
    if(cfg===baseline)return true;
    busy=true;status.textContent="正在保存草稿…";
    try {const saved=await write("config",cfg);hall.rev=saved.rev;baseline=cfg;failedSnapshot=undefined;status.textContent="已自动保存 · 尚未发布";return true;}
    catch(e){failedSnapshot=cfg;status.textContent=`未保存：${e.message}`;return false;}
    finally{busy=false;}
  }
  async function applyLogo(src) {
    const img = new Image();
    img.src = src;
    await img.decode();
    const bg = HM(img);
    let count = 0;
    hn.traverse(mesh => {
      if (!mesh.isMesh || mesh.name !== "logo_surface") return;
      Object.assign(mesh.userData, {img, imgBg:bg, fit:"contain"});
      $c(mesh);
      count++;
    });
    if (!count) throw Error("当前模板没有 Logo 展位");
    refreshBrand();
  }
  const hasLogoSurface=()=>Di.some(obj=>ad(obj).some(m=>m.name==="logo_surface"));
  async function write(action, body) {
    const res = await fetch(`/scene/${hall.id}-${action}`, {
      method:"POST", headers:{"If-Match":String(hall.rev)}, body,signal:AbortSignal.timeout(60000)
    });
    if (!res.ok) {
      if(res.status===409 && action!=="logo")blocked=true;
      const doc = new DOMParser().parseFromString(await res.text(),"text/html");
      throw Error(doc.querySelector("section")?.textContent || `请求失败 (${res.status})`);
    }
    return res.json();
  }
  function beforeLeave(e) { if (busy || baseline!==undefined && snapshot()!==baseline) { e.preventDefault(); e.returnValue = ""; } }
  addEventListener("beforeunload", beforeLeave);
  async function init() {
    document.title = `${hall.name} · 企业展厅`;
    W("panel").classList.add("folded");
    aS(hall.config);
    for(const uid of hall.config.removedParts||[]){
      if(originalIds.has(uid)&&Oc[uid])deleteInstance(Oc[uid],true);
    }
    if(hall.config.removedParts?.length)mi();
    initScreenChannels();
    building=v2Architecture(hall);
    window.ShowroomV3?.init(hall.config.v3,hall.mode);
    const failures=[];
    if(hall.config.environment){
      for(const e of envInputs())if(Object.hasOwn(hall.config.environment,e.dataset.k))e.value=hall.config.environment[e.dataset.k];
      if(hall.config.environment.mode==="real")await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
      const result=await window.ShowroomEnvironmentManager.set(hall.config.environment);
      if(result.error)failures.push(`环境贴图：${result.error}（已恢复简约环境，请检查贴图后重试）`);
    }
    if (hall.logo && hasLogoSurface()) {
      await applyLogo(hall.logo);
      for(const obj of Di)for(const m of ad(obj))if(m.name==="logo_surface" && hall.config.display?.[obj.userData.uid]?.fit==="cover"){
        m.userData.fit="cover";$c(m);
      }
    }
    // 素材并行挂载：图片、模型（展品 / 沙盘自定义模型）同时下载，页面不用干等最后一个
    await Promise.all(Object.entries(hall.config.resources||{}).map(async ([uid,id])=>{
      try{await mount(uid,id,hall.config);}
      catch(e){refs.set(uid,id);failures.push(`${uid}：${e.message}`);}
    }));
    status.textContent = {edit:hall.studio?"模板草稿已载入":"草稿已载入",preview:hall.studio?"模板预览 · 尚未发布本次修改":"草稿预览 · 会员不可见",live:"已发布",history:"发布快照 · 只读预览",model:"模型预览 · 拖动环绕"}[hall.mode];
    if(hall.mode==="model"){const target=Oc["C4-1"]||Object.values(Oc).find(o=>o&&o.userData?.exhibit);if(target)Ua(target,true);}
    if(failures.length)status.textContent=`素材载入失败：${failures.join("；")}`;
    // Exhibits mount asynchronously above; give them the live reflection probe too.
    window.ShowroomV3?.refresh();
    const walk=W("walkHall");
    if(walk){
      walk.disabled=false;
      walk.onclick=()=>window.ShowroomRoam.enter();
    }
    if (pick) {
      // RC5 copies the poster texture on clone, but not the enterprise asset ID.
      const createInstance=makeInstance,removeInstance=deleteInstance;
      makeInstance=function(code,uid,x,z,r,y,poster,source){
        const obj=createInstance(code,uid,x,z,r,y,poster,source);
        const asset=refs.get(source?.userData.uid);
        if(files.get(asset)?.kind==="image" && ad(obj).some(m=>m.userData.img))refs.set(uid,asset);
        return obj;
      };
      deleteInstance=function(obj,quiet){
        const result=removeInstance(obj,quiet);
        if(obj && !Di.includes(obj))refs.delete(obj.userData.uid);
        pick.disabled=!hasLogoSurface();
        if(!W("v2resources").hidden)targets();
        return result;
      };
      baseline=snapshot();
      setInterval(()=>{if(!busy&&!blocked && snapshot()!==failedSnapshot)flush();},1000);
      const openPanel=(uid)=>{targets(uid);W("v2resources").hidden=false;};
      W("openResources").disabled=W("design").disabled=false;
      W("openResources").onclick=()=>W("v2resources").hidden?openPanel(Rt?.userData.uid):W("v2resources").hidden=true;
      W("position").onchange=choices;
      W("design").onclick=()=>{const edit=document.body.classList.toggle("v2editing");Jm(edit?"edit":"view");W("panel").classList.toggle("folded",!edit);W("design").textContent=edit?"收起编辑":"场景编辑";};
      W("bindResource").onclick=async()=>{
        if(busy||blocked)return;
        const uid=W("position").value,id=Number(W("resource").value);
        const obj=Oc[uid];
        if(obj && Oa(obj)) {
          const a=files.get(id);
          if(a && a.kind==="video") screenChannels.set(uid,[id]); else screenChannels.delete(uid);
        }
        busy=true;status.textContent="正在载入素材…";
        try{await mount(uid,id,{});W("v2resources").hidden=true;refreshChannelEditor();}
        catch(e){status.textContent=`素材未应用：${e.message}`;return;}
        finally{busy=false;}
        await flush();
      };
      W("clearResource").onclick=async()=>{
        if(busy||blocked)return;
        const uid=W("position").value,prev=refs.get(uid),prevCh=screenChannels.get(uid);
        refs.delete(uid);screenChannels.delete(uid);
        if(await flush())location.reload();else {refs.set(uid,prev);if(prevCh)screenChannels.set(uid,prevCh);}
      };
      W("v2channelAdd") && (W("v2channelAdd").onclick=async()=>{
        if(busy||blocked)return;
        const uid=W("position").value,id=Number(W("v2channelAsset")?.value||0);
        if(!uid||!id)return;
        busy=true;
        try{await addScreenChannel(uid,id);}finally{busy=false;}
      });
      W("v2channelAsset") && (W("v2channelAsset").onchange=()=>{
        if(W("v2channelAdd")) W("v2channelAdd").disabled=!W("v2channelAsset").value;
      });
      // 直接从本地上传素材（不再强制先传素材库）：传完自动加入素材列表，并落到当前所选位置。
      const rfile=W("resourceFile"),rout=W("resourceUpload");
      if(rfile)rfile.onchange=async()=>{
        const chosen=rfile.files[0];rfile.value="";
        if(!chosen||busy||blocked)return;
        if(chosen.size>64*1024*1024){rout.textContent="上传失败：单文件上限为 64 MiB";return;}
        busy=true;rout.textContent="正在上传…";
        try{
          const res=await fetch("/library/upload",{method:"POST",headers:{"X-Filename":encodeURIComponent(chosen.name)},body:chosen,signal:AbortSignal.timeout(180000)});
          if(!res.ok)throw Error(new DOMParser().parseFromString(await res.text(),"text/html").querySelector("section")?.textContent||`请求失败 (${res.status})`);
          const got=await res.json();
          const ext=(chosen.name.split(".").pop()||"").toLowerCase();
          const kind=["png","jpg","jpeg","webp"].includes(ext)?"image":(["mp4","webm"].includes(ext)?"video":"model");
          const asset={id:Number(got.id),name:chosen.name,kind,size:chosen.size};
          hall.assets.unshift(asset);files.set(asset.id,asset);
          const upUid=W("position").value, upObj=Oc[upUid];
          if(upObj && Oa(upObj) && kind==="video") {
            const list=(screenChannels.get(upUid)||[]).slice();
            if(!list.includes(asset.id)) list.push(asset.id);
            screenChannels.set(upUid,list);
            choices();
            const st=screenStates.get(upUid);
            if(st && st.video) {
              const activeId=st.channels[st.current];
              await persistChannels(upUid,activeId);
            } else {
              refs.set(upUid,list[0]);
              await mount(upUid,list[0],{});
              await flush();
            }
            rout.textContent=`已上传并加入电视频道：${asset.name}`;
          } else {
            choices();
            const opt=[...W("resource").options].find(o=>Number(o.value)===asset.id);
            if(opt){W("resource").value=String(asset.id);if(upObj && Oa(upObj)){screenChannels.delete(upUid);}await mount(upUid,asset.id,{});await flush();rout.textContent=`已上传：${asset.name}`;}
            else rout.textContent=`已上传：${asset.name}（与当前位置类型不匹配，可在合适的位置使用）`;
          }
        }catch(e){rout.textContent=`上传失败：${e.message}`;}
        finally{busy=false;}
      };
      document.addEventListener("click",e=>{
        const key=e.target.closest("button")?.id;
        if(["rep","ex2dBtn","ex3dBtn","vUp","vClear","exClear"].includes(key)&&Rt){
          e.preventDefault();e.stopImmediatePropagation();openPanel(Rt.userData.uid);
        }
      },true);
      pick.disabled = !hasLogoSurface();
      pick.onclick = () => file.click();
      file.onchange = async () => {
        const selected = file.files[0];
        file.value = "";
        if (!selected || busy) return;
        if (selected.size > 4 * 1024 * 1024) { status.textContent = "未保存：Logo 上限为 4 MB"; return; }
        busy = pick.disabled = true;
        status.textContent = "正在保存 Logo…";
        try {
          const saved = await write("logo", selected);
          hall.rev = saved.rev;
          hall.logo=saved.logo;
          for(const uid of refs.keys())if(/^(A4|B2)-/.test(uid))refs.delete(uid);
          status.textContent = "已保存，正在更新画面…";
          await applyLogo(saved.logo);
          status.textContent = "已自动保存 · 尚未发布";
        } catch (e) { status.textContent = `请核对草稿：${e.message}`; }
        finally { busy = pick.disabled = false; }
      };
      W("previewLink").onclick = async e => {
        e.preventDefault();
        while(busy)await new Promise(r=>setTimeout(r,80));
        if(await flush())location.assign(W("previewLink").href);
      };
    }
    if (publish && !failures.length) {
      publish.disabled = false;
      publish.onclick = async () => {
        busy = publish.disabled = true;
        status.textContent = "正在发布…";
        try {
          await write("publish", null);
          status.textContent = hall.studio?"模板已发布 · 返回工作台分配授权":"发布成功 · 企业会员可见";
          publish.hidden = true;
        } catch (e) { status.textContent = e.message; publish.disabled = false; }
        finally { busy = false; }
      };
    }
  }
  initOrientation();
  requestAnimationFrame(screenFrame);
  init().catch(e => {status.textContent = `展厅载入失败：${e.message}`;});
})();
