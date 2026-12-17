// Runs in the RC5 render closure so Logo changes use its existing mesh and texture path.
(() => {
  const hall = JSON.parse(W("hallState").textContent);
  const status = W("saveStatus"), pick = W("pickLogo"), file = W("logoFile"), publish = W("publishHall");
  let busy = false, baseline, failedSnapshot, blocked=false;
  const refs = new Map(), files = new Map(hall.assets.map(a=>[a.id,a]));
  const envInputs = () => [...document.querySelectorAll("#environment-manager-panel [data-k]")];
  let building;
  const snapshot = () => {
    const cfg=buildConfig();
    const plan=building.snapshot();
    if(plan!==undefined && plan!==null)cfg.architecture=plan;
    cfg.removedParts=[...originalIds].filter(uid=>!Oc[uid]);
    const v3=window.ShowroomV3?.config();
    if(v3!==undefined)cfg.v3=v3;
    cfg.environment=Object.fromEntries(envInputs().map(e=>[e.dataset.k,e.value]));
    cfg.roam=JSON.parse(v2Local.getItem("roam_settings") || "null");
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
    if(hall.logo)for(const obj of Di){
      const m=ad(obj).find(x=>x.name==="logo_surface");
      if(m)cfg.display[obj.userData.uid]={fit:m.userData.fit||"contain"};
    }
    return JSON.stringify(cfg);
  };
  const accepts=(obj,kind)=>Fa(obj)?kind==="model"||kind==="image":ad(obj).length>0&&(kind==="image"||!!Oa(obj)&&kind==="video");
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
  }
  async function mount(uid,id,cfg) {
    const obj=Oc[uid],a=files.get(id);
    if(uid==="badge" && a?.kind==="image"){
      const img=new Image();img.src=`/media/${id}`;await img.decode();
      window.ShowroomGuide.apply({logo:img.src,followLogo:cfg.guide?.followLogo??false});refs.set(uid,id);return;
    }
    if(!obj||!a||!accepts(obj,a.kind))throw Error(`素材与位置不匹配：${uid}`);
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
      group.userData={kind:"3d",file:a.name,fit:ex.fit==="real"?"real":"fit",rotY:ex.rotY||0,unit:max>50?.001:max>8?.01:1,unitNote:"",tris:Math.round(tris),mb:(a.size/1048576).toFixed(1)};
      Hm(slot,group);Wm(slot);inner.rotation.y=gt.degToRad(group.userData.rotY);
    } else if(a.kind==="video") {
      const mesh=Oa(obj),v=document.createElement("video");
      v.muted=true;v.loop=true;v.playsInline=true;v.preload="auto";
      await new Promise((ok,no)=>{v.onloadeddata=ok;v.onerror=()=>no(Error("无法播放该视频，请使用 H.264 MP4 或 WebM"));v.src=url;});
      Zu(mesh);const tex=new Wo(v);tex.colorSpace=ht;
      Object.assign(mesh.userData,{video:v,vtex:tex,videoName:a.name,fit:options.fit||"contain",origMat:mesh.material});
      mesh.material=new Hn({color:328966,roughness:.25});km(mesh);
      v.play().catch(e=>{if(e.name!=="NotAllowedError")status.textContent=`视频播放失败：${e.message}`;});
    } else {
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
    for(const [uid,id] of Object.entries(hall.config.resources||{})){
      try{await mount(uid,id,hall.config);}
      catch(e){refs.set(uid,id);failures.push(`${uid}：${e.message}`);}
    }
    status.textContent = {edit:hall.studio?"模板草稿已载入":"草稿已载入",preview:hall.studio?"模板预览 · 尚未发布本次修改":"草稿预览 · 会员不可见",live:"已发布",history:"发布快照 · 只读预览",model:"模型预览 · 拖动环绕"}[hall.mode];
    if(hall.mode==="model")Ua(Oc["C1-1"],true);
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
        busy=true;status.textContent="正在载入素材…";
        try{await mount(uid,id,{});W("v2resources").hidden=true;}
        catch(e){status.textContent=`素材未应用：${e.message}`;return;}
        finally{busy=false;}
        await flush();
      };
      W("clearResource").onclick=async()=>{
        if(busy||blocked)return;
        const uid=W("position").value,prev=refs.get(uid);refs.delete(uid);
        if(await flush())location.reload();else refs.set(uid,prev);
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
  init().catch(e => {status.textContent = `展厅载入失败：${e.message}`;});
})();
