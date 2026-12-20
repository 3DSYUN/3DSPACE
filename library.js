const file = document.querySelector("#upload");
file.onchange = async () => {
  const f=file.files[0], out=document.querySelector("output");
  if (!f) return;
  file.disabled=true;
  try {
    out.textContent="正在上传…";
    const r=await fetch("/library/upload",{method:"POST",headers:{"X-Filename":encodeURIComponent(f.name)},body:f});
    if (!r.ok) throw Error(new DOMParser().parseFromString(await r.text(),"text/html").querySelector("section")?.textContent || `HTTP ${r.status}`);
    location.reload();
  } catch(e) {out.textContent=`未上传：${e.message}`;file.disabled=false;file.value="";}
};
for(const id of ["kind","grp","sort","unused"])document.getElementById(id).onchange=()=>{
  const k=document.querySelector("#kind").value,g=document.querySelector("#grp").value;
  const sort=document.querySelector("#sort").value,unused=document.querySelector("#unused").checked;
  for(const d of [...document.querySelectorAll("details[data-kind]")].sort((a,b)=>+b.dataset[sort]-a.dataset[sort])){
    d.hidden=!!((k&&k!==d.dataset.kind)||(g&&!d.dataset.groups.split(" ").includes(g))||(unused&&d.dataset.used==="1"));
    document.querySelector("#files").append(d);
  }
};
for(const d of document.querySelectorAll("details[data-kind]")){
  d.ontoggle=()=>{
    if(!d.open){d.querySelector("video")?.pause();return;}
    if(d.dataset.kind==="model"||d.querySelector("figure"))return;
    const video=d.dataset.kind==="video", el=document.createElement(video?"video":"img");
    const figure=document.createElement("figure"),caption=document.createElement("figcaption");
    el.style.maxWidth="100%";el.style.maxHeight="140px";
    if(video){el.controls=true;el.preload="metadata";el.onloadedmetadata=()=>{caption.textContent=`${el.videoWidth} × ${el.videoHeight} · ${Number.isFinite(el.duration)?el.duration.toFixed(1)+" 秒":"时长未知"}`;};}
    else {el.alt=d.querySelector("summary").textContent;el.onload=()=>caption.textContent=`${el.naturalWidth} × ${el.naturalHeight}`;}
    el.onerror=()=>caption.textContent="浏览器无法预览此文件，请检查文件或编码。";
    el.src=`/media/${d.dataset.id}`;figure.append(el,caption);d.querySelector("summary").after(figure);
  };
}
