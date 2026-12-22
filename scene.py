"""Stage-two showroom pages. All hall data is selected through the current tenant."""
import base64
import gzip
import hashlib
import bases
import functools
import html
import io
import json
import re
import secrets
from pathlib import Path
import library
import plans
import releases
import floorplan
import i18n

from PIL import Image, UnidentifiedImageError

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
STATE = """create table if not exists hall_state(
 hall integer primary key references halls, revision integer not null default 0,
 logo blob, live_revision integer, live_config text, live_logo blob
);"""
ASSETS = {"/assets/" + p.relative_to(RUNTIME).as_posix(): p
          for name in ("hdri", "rocketbox", "ktx2") for p in (RUNTIME / name).rglob("*") if p.is_file()}
MAX_UPLOAD = 4 * 1024 * 1024
# KTX2Loader imports Three.js as an ES module. Instead of shipping a second 1.2 MB copy of the
# library, it gets a tiny module that re-exports the classes the renderer already contains.
KTX2_THREE = "/assets/ktx2/build/three-bridge.js"
KTX2_CONSTANTS = {"FloatType":1015,"HalfFloatType":1016,"UnsignedByteType":1009,"NoColorSpace":"",
    "SRGBColorSpace":"srgb","LinearSRGBColorSpace":"srgb-linear","DisplayP3ColorSpace":"display-p3",
    "LinearDisplayP3ColorSpace":"display-p3-linear","LinearFilter":1006,"LinearMipmapLinearFilter":1008,
    "RedFormat":1028,"RGFormat":1030,"RGBAFormat":1023,"RGB_ETC1_Format":36196,"RGB_ETC2_Format":37492,
    "RGB_PVRTC_4BPPV1_Format":35840,"RGB_S3TC_DXT1_Format":33776,"RGBA_ASTC_4x4_Format":37808,
    "RGBA_ASTC_6x6_Format":37812,"RGBA_BPTC_Format":36492,"RGBA_ETC2_EAC_Format":37496,
    "RGBA_PVRTC_4BPPV1_Format":35842,"RGBA_S3TC_DXT5_Format":33779}


def ktx2_three_bridge():
    consts = "".join(f"export const {k}={json.dumps(v)};" for k, v in KTX2_CONSTANTS.items())
    return ("const T=globalThis.__V3_THREE;if(!T)throw Error('renderer classes not ready');"
            "export const {CompressedTexture,DataTexture,Data3DTexture,FileLoader,Loader}=T;"
            "export class CompressedArrayTexture extends T.CompressedTexture{constructor(m,w,h,d,f,t){super(m,w,h,f,t);"
            "this.isCompressedArrayTexture=true;this.image.depth=d;this.wrapR=1001}}"
            "export class CompressedCubeTexture extends T.CompressedTexture{constructor(i,f,t){super(undefined,i[0].width,"
            "i[0].height,f,t,301);this.isCompressedCubeTexture=true;this.isCubeTexture=true;this.image=i}}" + consts).encode()
BRIDGE = ("arc_geometry.js","architecture.js","poster_geometry.js","v3_render.js","surface_panel.js","scene.js")
V3_ENUMS = {"quality":("clean","real","auto"),"floor":(
    "keep","marble_white","marble_dark","granite_dark","terrazzo","microcement","screed",
    "epoxy_gray","epoxy_blue","epoxy_green","oak","walnut","carpet_gray","carpet_blue","polish_tile"),
    "wall":("theme","paint_white","paint_warm","paint_gray","paint_deep","paint_black",
    "art_clay","art_green","art_blue","microcement","wood_oak","wood_walnut","wood_gray",
    "stone_white","stone_gray","terrazzo_wall","metal_brush","metal_black",
    "fabric_gray","fabric_blue","brick_white","gloss_panel"),
    "glass":("default","clear","ultra","frosted","gray","bronze","blue","reeded","mirror")}
V3_RANGES = {"reflect":(0,2),"gloss":(.02,1),"metal":(0,2),"wallOpacity":(.1,.8),"tileU":(.1,10),"tileV":(.1,10),
    "tileRotation":(-180,180),"grilleGlow":(0,2),"wallTile":(.1,10),"wallGloss":(0,1),"glassOpacity":(0,1)}
V3_LIGHTS = {"level":(0,2),"cct":(2700,6500),"spacing":(2,6)}


def check_v3(v3):
    """Lighting/realism settings are tenant-editable content, so keep them strictly typed."""
    def num(v,lo,hi):
        return type(v) in (int,float) and lo<=v<=hi
    if not isinstance(v3,dict) or set(v3)-set(V3_ENUMS)-set(V3_RANGES)-{"lights","wallFade","grilleVisible","planar","dynamicShadows","materialOverrides","floorTint","wallTint","glassTint"}:
        raise ValueError()
    import re
    overrides=v3.get("materialOverrides",{})
    if not isinstance(overrides,dict) or len(overrides)>512 or any(not re.fullmatch(r"m[0-9a-f]{8}",k) or not isinstance(v,str) or v not in ("mirror","glass","steel","copper","aluminum","plastic","paint","matte") for k,v in overrides.items()):
        raise ValueError("Invalid material overrides")
    for k in ("planar","dynamicShadows"):
        if k in v3 and type(v3[k]) is not bool: raise ValueError()
    for key in ("floorTint", "wallTint", "glassTint"):
        if key in v3 and (type(v3[key]) is not int or not 0 <= v3[key] <= 0xFFFFFF):
            raise ValueError("Invalid tint")
    if "grilleVisible" in v3 and type(v3["grilleVisible"]) is not bool:
        raise ValueError("Invalid grille visibility")
    if "wallFade" in v3 and type(v3["wallFade"]) is not bool:
        raise ValueError()
    for k,allowed in V3_ENUMS.items():
        if k in v3 and v3[k] not in allowed:
            raise ValueError()
    for k,(lo,hi) in V3_RANGES.items():
        if k in v3 and not num(v3[k],lo,hi):
            raise ValueError()
    lights=v3.get("lights",{})
    if not isinstance(lights,dict) or set(lights)-set(V3_LIGHTS)-{"on","main"}:
        raise ValueError()
    for k in ("on","main"):
        if k in lights and type(lights[k]) is not bool:
            raise ValueError()
    for k,(lo,hi) in V3_LIGHTS.items():
        if k in lights and not num(lights[k],lo,hi):
            raise ValueError()


class SceneError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def png_logo(data):
    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as img:
            if img.width * img.height > 8_000_000 or getattr(img, "is_animated", False):
                raise SceneError(400, "请使用不超过 800 万像素的静态图片。")
            img.thumbnail((1536, 1536))
            buf = io.BytesIO()
            img.convert("RGBA").save(buf, format="PNG")
            return buf.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise SceneError(400, "无法解码 Logo，请选择有效的 PNG、JPEG 或 WebP 图片。") from None


@functools.lru_cache(maxsize=1)
def runtime():
    raw = (RUNTIME / "scene.html").read_text("utf-8")
    head, tail = '<script id="__main">', "\n})();</script></body></html>"
    if raw.count(head) != 1 or raw.count(tail) != 1:
        raise RuntimeError("RC5 scene build mismatch")
    before, script = raw.split(head)
    script, end = script.split(tail)
    # RC5 kept visitor/guide settings in ambient browser storage. Each V2 scene starts
    # with a private in-memory store; only the authenticated draft is authoritative.
    script=script.replace("localStorage.getItem(", "v2Local.getItem(").replace("localStorage.setItem(", "v2Local.setItem(")
    bridge="\n".join((ROOT / name).read_text("utf-8") for name in BRIDGE)
    return before, script, end, bridge


def scene_html(h, row, mode, assets=(), *, studio=False, portal=False, nav=None, boot=None,
               guest=False, base_guide=None, base_floor=None, company="", base_entrance=None):
    """Build the read-only hall document (bytes) plus its CSP.

    `nav` overrides the top-left link: portal pages return to the portal, the
    workbench links back to /workbench, and a tenant's own domain returns to the
    enterprise home (or omits the link entirely for an offline package).
    """
    live = mode == "live"
    logo = row["live_logo"] if live else row["logo"]
    config = json.loads(row["live_config"] if live else row["draft"])
    # 数字人胸牌装配以「基础库」为准：企业/模板只继承，改基础库即全平台生效。
    # （编辑模式保留各自草稿，方便平台在模板里试；访客/预览一律用基础库的规格。）
    if base_guide and mode != "edit":
        try:
            g = config.get("guide")
            if not isinstance(g, dict):
                g = {}
            for key in ("rig", "strap"):
                if key in base_guide:
                    g[key] = base_guide[key]
            config["guide"] = g
        except Exception:
            pass
    state = {"id":row["id"], "name":row["name"], "mode":mode,"templateDesign":studio and mode=="edit","studio":studio,
             "company":company,
             "config":config,
             "rev":row["live_revision"] if live else row["revision"], "assets":assets,
             "logo":("data:image/png;base64," + base64.b64encode(logo).decode()) if logo else None}
    nonce = secrets.token_urlsafe(24)
    before, script, end, bridge = runtime()
    payload = json.dumps(state, ensure_ascii=True).replace("<", "\\u003c")
    company_json = json.dumps(company or "", ensure_ascii=True).replace("<", "\\u003c")
    entrance = config.get("entrance") if isinstance(config.get("entrance"), dict) else {}
    if not entrance and isinstance(base_entrance, dict):
        entrance = base_entrance      # 展厅没配时回落到基础库（平台统一设定）
    entrance_json = json.dumps(entrance, ensure_ascii=True).replace("<", "\\u003c")
    bootmode = ',"mode":"edit"' if boot == "edit" else ""
    visitor = guest or mode in ("live", "history") or portal
    explicit_nav = nav is not None
    if nav is None:
        if visitor:
            nav = '<a href="/portal">返回门户</a>' if portal else ""   # 访客：不要工作台
        else:
            nav = '<a href="/workbench">工作台</a>'
    if not visitor:
        nav += i18n.button(None)          # 语言切换只给设计室/工作台，不到位访客页面
    bar = ('<style>#views,#modeTip,#qinfo{display:none!important}#v2bar{position:fixed;z-index:3000;left:50%;'
           'transform:translateX(-50%);top:8px;background:#fff;color:#152f43;padding:8px 12px;border-radius:12px;'
           'box-shadow:0 2px 12px #0002;display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:8px;'
           'max-width:96vw;width:max-content;font:14px/1.3 system-ui}#v2bar button,#v2bar a{font:inherit;color:#145581;cursor:pointer;min-height:44px;display:inline-flex;align-items:center;padding:0 6px}'
           'body.roaming #v2bar{display:none}@media(max-width:700px){#v2bar{top:auto;bottom:calc(80px + env(safe-area-inset-bottom,0px));font-size:13px;padding:6px 10px;gap:6px}}</style>'
           '<nav id="v2bar">' + nav + '<b>'+html.escape(row["name"])+'</b>')
    if mode == "edit":
        bar += ('<style>body.v2editing #views{display:flex!important;top:64px}#views>:not([data-v]):not(#roamBtn),#expCfg,#impCfg,#expAll,#exp,#gdLogoFile,[data-gd=logo]{display:none!important}'
                '#v2resources{max-width:min(360px,92vw);position:absolute;top:100%;background:white;padding:12px;border-radius:8px}#v2resources select{max-width:100%;display:block;margin:6px 0}#v2channelBox{margin-top:8px;padding-top:6px;border-top:1px solid #e5e7eb}#v2channelList{max-height:110px;overflow:auto;margin:4px 0}#v2channelBox button{padding:4px 8px;font-size:12px;cursor:pointer}</style>'
                '<button id="design" disabled>场景编辑</button><button id="pickLogo" disabled>更换 Logo</button><input id="logoFile" type="file" hidden accept="image/png,image/jpeg,image/webp">'
                '<button id="openResources" disabled>布置素材</button><div id="v2resources" hidden><label>位置<select id="position"></select></label>'
                '<label>企业素材<select id="resource"></select></label><button id="bindResource">使用所选素材</button> <button id="clearResource">移除此处素材</button>'
                '<label>直接上传<input type="file" id="resourceFile" accept=".png,.jpg,.jpeg,.webp,.mp4,.webm,.glb"></label><output id="resourceUpload" role="status"></output>'
                '<div id="v2channelBox" hidden><label>电视频道（按顺序切换，第 1 个为片头）</label><div id="v2channelList"></div>'
                '<label>添加视频频道<select id="v2channelAsset"></select></label><button type="button" id="v2channelAdd">添加到频道</button>'
                '<p id="v2channelHint" style="font-size:11px;color:#6b7280;margin:4px 0 0"></p></div></div>'
                f'<a id="previewLink" href="/scene/{row["id"]}-preview">预览草稿</a>')
    elif mode == "preview" and not guest:
        label = "发布模板" if studio else "发布给会员"
        bar += f'<a href="/scene/{row["id"]}-edit">返回编辑</a><button id="publishHall" disabled>{label}</button>'
    if mode in ("preview","live","history"):
        bar += '<button type="button" id="walkHall" disabled>进入漫游</button>'
    bar += '<output id="saveStatus" aria-live="polite">正在载入展厅…</output></nav>'
    if visitor:
        # 访客页面保持干净：隐藏设计室的「导览/部件库」面板、视图与画质按钮、保存状态等；
        # 右侧留一个很小的三角，点开以横向弹出「风格 / 灯光 / 画质」等访客可用的设置。
        bar += ('<style>#mZones{display:none!important}#panel,#saveStatus,#qinfo,#views,#modeTip,#rpanel,#cadTitle,#cadBar,#pipFrame,#labels,#style,#v2resources,#v2bar [data-v3q]{display:n'
                'one!important}#visToolsBtn{position:fixed;z-index:3001;right:10px;top:50%;width:32px;height:48px;border-radius:16px;border:1px solid rgba(25'
                '5,255,255,.7);background:rgba(255,255,255,.42);backdrop-filter:blur(14px) saturate(1.7);-webkit-backdrop-filter:blur(14px) saturate(1.7);col'
                'or:#152f43;box-shadow:0 4px 18px rgba(0,0,0,.18);cursor:pointer;display:flex;align-items:center;justify-content:center;padding:0;transform:t'
                'ranslateY(-50%);transition:transform .38s cubic-bezier(.4,0,.2,1),opacity .38s,background .2s}#visToolsBtn:hover{background:rgba(255,255,255'
                ',.6)}#visToolsBtn svg{width:16px;height:16px;transition:transform .2s;display:block}#visToolsBtn.open svg{transform:rotate(180deg)}#visTools'
                'Btn.tucked{transform:translateY(-50%) translateX(21px);opacity:.5}#visToolsBtn.tucked:hover{opacity:.85}#visToolsBtn.tucked::before{content:'
                "'';position:absolute;left:-30px;top:-6px;width:64px;height:60px}#visTools{position:fixed;z-index:3001;right:46px;top:50%;transform:translate"
                'Y(-50%);display:flex;flex-direction:column;gap:6px;padding:9px;border-radius:16px;background:rgba(255,255,255,.5);backdrop-filter:blur(22px)'
                ' saturate(1.8);-webkit-backdrop-filter:blur(22px) saturate(1.8);border:1px solid rgba(255,255,255,.62);box-shadow:0 12px 36px rgba(0,0,0,.22'
                ');font:13px/1.3 system-ui;color:#152f43;width:min(78vw,300px);max-height:min(72vh,560px);overflow:auto}#visTools[hidden]{display:none}#visTo'
                'ols .vtGroup{display:flex;flex-direction:column}#visTools .vtParent{display:flex;align-items:center;justify-content:space-between;gap:8px;wi'
                'dth:100%;border:0;background:rgba(255,255,255,.5);color:#152f43;border-radius:10px;padding:8px 10px;font:inherit;font-weight:600;cursor:poin'
                'ter;min-height:0}#visTools .vtParent .vtArrow{font-size:11px;color:#6a6a75;transition:transform .2s}#visTools .vtGroup.open .vtParent{backgr'
                'ound:rgba(21,47,67,.86);color:#fff}#visTools .vtGroup.open .vtParent .vtArrow{transform:rotate(90deg);color:#fff}#visTools .vtKids{display:f'
                'lex;flex-wrap:wrap;gap:6px;padding:7px 4px 9px 10px}#visTools .vtKids[hidden]{display:none}#visTools .vtChip{border:1px solid rgba(255,255,2'
                '55,.75);background:rgba(255,255,255,.62);color:#152f43;border-radius:999px;padding:5px 10px;font:inherit;cursor:pointer;white-space:nowrap;m'
                'in-height:0}#visTools .vtChip.on{background:rgba(21,47,67,.86);border-color:rgba(21,47,67,.86);color:#fff}@media(max-width:700px){#visTools{'
                'right:48px;max-width:calc(100vw - 66px)}}</style><button type="button" id="visToolsBtn" aria-label="设置" aria-expanded="false"><svg viewBox="'
                '0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 8.4 18 15H6z"/></svg></button><div id="visTools" hidden></div>')
        # 场景页不加载 /app.js：访客工具条的逻辑内联（nonce 由 CSP 放行）
        bar += ('<script nonce="' + nonce + '">' +
                "(function(){\nvar btn=document.getElementById('visToolsBtn'),tools=document.getElementById('visTools');\nif(!btn||!tools)return;\nvar built=fal"
                "se,timer=0,last=0;\n// The phone chrome still carried the stock 「3D 数字展厅」 title; use the hall's own name.\nfunction brandMobile(){try{\n  var h"
                "s=JSON.parse(document.getElementById('hallState').textContent);\n  var tb=document.querySelector('#mTop .mTitle b'),ts=document.querySelector"
                "('#mTop .mTitle small');\n  if(tb&&hs&&hs.name)tb.textContent=hs.name;\n  if(ts)ts.textContent='\\u4f01\\u4e1a\\u5c55\\u5385';\n  if(hs&&hs.name&&d"
                'ocument.title.indexOf(hs.name)<0)document.title=hs.name;\n}catch(e){}}\n// After 6 s without any pointer or key interaction the panel closes a'
                "nd the tab\n// tucks itself flat against the right edge; tapping or hovering it brings it back.\nfunction tuck(){btn.classList.add('tucked')}\n"
                "function untuck(){btn.classList.remove('tucked')}\nfunction hide(){clearTimeout(timer);tools.hidden=true;btn.classList.remove('open');btn.set"
                "Attribute('aria-expanded','false')}\nfunction rest(){hide();tuck()}\nfunction arm(){var now=Date.now();if(now-last<400)return;last=now;clearTi"
                "meout(timer);timer=setTimeout(rest,6000)}\nfunction kidsOf(g){return g.querySelector('.vtKids')}\nfunction closeGroups(){[].slice.call(tools.q"
                "uerySelectorAll('.vtGroup')).forEach(function(x){\n  x.classList.remove('open');var k=kidsOf(x);if(k)k.hidden=true})}\nfunction makeParent(g,l"
                "abel){var head=document.createElement('button');head.type='button';head.className='vtParent';\n  head.appendChild(document.createTextNode(lab"
                "el));var ar=document.createElement('span');ar.className='vtArrow';\n  ar.textContent='\\u25B8';head.appendChild(ar);\n  head.addEventListener('"
                "click',function(){var k=kidsOf(g);if(!k)return;var was=k.hidden;closeGroups();\n    if(was){g.classList.add('open');k.hidden=false}arm()});g."
                "appendChild(head)}\nfunction newGroup(label){var g=document.createElement('div');g.className='vtGroup';makeParent(g,label);\n  var kids=docume"
                "nt.createElement('div');kids.className='vtKids';kids.hidden=true;g.appendChild(kids);\n  tools.appendChild(g);return kids}\n// Proxy group: mi"
                'rrors the hidden studio controls of the same name.\nfunction group(sel,label){var src=[].slice.call(document.querySelectorAll(sel));if(!src.l'
                "ength)return;\n  var kids=newGroup(label);\n  src.forEach(function(s){var b=document.createElement('button');b.type='button';b.className='vtCh"
                "ip';\n    b.textContent=(s.textContent||s.getAttribute('aria-label')||'').trim();b._src=s;\n    b.addEventListener('click',function(){try{s.cl"
                "ick()}catch(e){}setTimeout(sync,80);arm()});kids.appendChild(b)})}\n// Realism quality (the platform admin's visitor default): this screen on"
                'ly, never saved.\nfunction v3Api(){return window.ShowroomV3&&window.ShowroomV3.state&&window.ShowroomV3.view?window.ShowroomV3:null}\nfunction'
                ' v3StateNow(){var a=v3Api();if(!a)return null;try{return a.state()}catch(e){return null}}\nfunction v3Now(){var st=v3StateNow();return st?(st'
                '.local||st.quality):null}\nfunction qualityGroup(label,items){var a=v3Api();if(!a)return;var kids=newGroup(label);\n  items.forEach(function(i'
                "t){var b=document.createElement('button');b.type='button';b.className='vtChip';\n    b.textContent=it[0];b.dataset.v3v=it[1];\n    b.addEventL"
                "istener('click',function(){try{a.view(it[1])}catch(e){}setTimeout(sync,80);arm()});kids.appendChild(b)})}\nfunction sync(){var st=v3StateNow("
                ");[].slice.call(tools.querySelectorAll('.vtChip')).forEach(function(b){\n  if(b.dataset.v3v){b.classList.toggle('on',v3Now()===b.dataset.v3v)"
                ";return}\n  b.classList.toggle('on',!!(b._src&&b._src.classList&&b._src.classList.contains('on')))})}\nfunction build(){group('#themes .theme'"
                ",'\\u98ce\\u683c');\n  qualityGroup('\\u753b\\u8d28',[['\\u6e05\\u723d','clean'],['\\u771f\\u5b9e','real'],['\\u81ea\\u52a8','auto']]);\n  group('#style"
                " [data-lp]','\\u706f\\u5149');\n  built=true;sync();var f=tools.querySelector('.vtGroup .vtParent');if(f)f.click()}\nbtn.addEventListener('click"
                "',function(){untuck();var open=tools.hidden;if(open&&!built)build();\n  tools.hidden=!open;btn.classList.toggle('open',open);btn.setAttribute"
                "('aria-expanded',String(open));\n  if(open){last=0;sync();arm()}else{arm()}});\n['pointerdown','pointermove','keydown'].forEach(function(ev){\n"
                "  tools.addEventListener(ev,function(){arm()},true)});\nbtn.addEventListener('pointerenter',function(){untuck();arm()});\nwindow.__visTools={g"
                "et open(){return !tools.hidden},get tucked(){return btn.classList.contains('tucked')},\n  hide:hide,tuck:tuck,arm:arm,brand:brandMobile,build"
                ':build,sync:sync};\nbrandMobile();arm();\nsetTimeout(brandMobile,1200);setTimeout(brandMobile,3000);})();' + "</" + "script>")

    bar += '<script src="/lang.js"></script>'
    data = (before + bar + f'<script type="application/json" id="hallState">{payload}</script>'
            + f'<script nonce="{nonce}" id="__main">window.__PRESET={{locked:{str(mode!="edit").lower()}{bootmode}}};window.__SCENE_MODE={json.dumps(mode)};window.__PV_NO_GUIDE={"true" if "previewSpot" in config else "false"};window.__HALL_COMPANY={company_json};window.__ENTRANCE={entrance_json};\n'
            + 'const v2Local={data:new Map(),getItem(k){return this.data.get(k)??null},setItem(k,v){this.data.set(k,v)}};\n'
            + 'const startRoam=JSON.parse(document.getElementById("hallState").textContent).config.roam;if(startRoam)v2Local.setItem("roam_settings",JSON.stringify(startRoam));\n'
            + 'const startGuide=JSON.parse(document.getElementById("hallState").textContent).config.guide;if(startGuide)v2Local.setItem("guide_cfg_v1",JSON.stringify(startGuide));\n'
            + script + "\n" + bridge + "\n})();</script></body></html>" + end).encode()
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}' 'self' blob: 'wasm-unsafe-eval'; "
           "style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self' blob: data:; "
           "worker-src 'self' blob:; media-src 'self' blob:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
    if i18n.lang() == "en":
        data = i18n.render(data.decode("utf-8")).encode()
    return data, csp


def scene_page(h, row, mode, assets=(), *, studio=False, portal=False, nav=None, boot=None,
                guest=False, base_guide=None, base_floor=None, company="", base_entrance=None):
    data, csp = scene_html(h, row, mode, assets, studio=studio, portal=portal, nav=nav, boot=boot,
                           guest=guest, base_guide=base_guide, base_floor=base_floor, company=company,
                           base_entrance=base_entrance)
    send(h, data, "text/html; charset=utf-8", csp)


def hall_live(db, hid, company=None):
    """(row, assets) for a live hall.

    `company is None` follows the industry portal rule (must be published to the
    portal). With a company id it is that enterprise's own site (subdomain /
    custom domain / offline package), so publishing to the portal is not required.
    """
    if company is None:
        row = db.execute("""select h.id,h.name,h.draft,coalesce(s.revision,0) as revision,
                            s.live_revision,s.live_config,
                            (select m.data from placements p join media m on m.id=p.asset
                             where p.hall=h.id and p.slot='logo' and p.version='live') live_logo
                            from halls h join hall_portal hp on hp.hall=h.id
                            left join hall_state s on s.hall=h.id
                            where h.id=? and hp.published=1 and s.live_revision is not null""", (hid,)).fetchone()
    else:
        row = db.execute("""select h.id,h.name,h.draft,coalesce(s.revision,0) as revision,
                            s.live_revision,s.live_config,
                            (select m.data from placements p join media m on m.id=p.asset
                             where p.hall=h.id and p.slot='logo' and p.version='live') live_logo
                            from halls h left join hall_state s on s.hall=h.id
                            where h.id=? and h.company=? and s.live_revision is not null""", (hid, company)).fetchone()
    if not row:
        raise SceneError(404, "展厅未公开或不存在。")
    assets = [dict(x) for x in db.execute("""select distinct m.id,m.name,m.kind,m.size from media m
                       join placements p on p.asset=m.id
                       where p.hall=? and p.version='live' and p.slot!='logo'""", (hid,))]
    return row, assets


def hall_company_name(db, hid):
    """展厅所属企业的名称（入口门头「公司名称立体字」用）；查不到返回空。"""
    r = db.execute("select c.name from halls h join companies c on c.id=h.company where h.id=?", (hid,)).fetchone()
    return r["name"] if r else ""


def public_hall(h, db, hid, *, company=None, nav=None):
    """Read-only view of a live hall.

    Portal visits require the hall to be published to the portal; a tenant's own
    domain (company id given) may open its own live hall even when it is not
    listed in the industry portal, and gets a link back to the enterprise home.
    """
    row, assets = hall_live(db, hid, company=company)
    return scene_page(h, row, "live", assets, portal=True, nav=nav, base_guide=bases.guide(db),
                      company=hall_company_name(db, hid), base_entrance=bases.entrance(db))


def asset_preview(h, db, aid, name=None, guest=False):
    """单件素材预览（素材库 / 素材市场共用）：只留"地面 + 正中旋转舞台"，展示时干净、不挡视线、加载更快。"""
    a = db.execute("select id,name,size,kind from media where id=?", (aid,)).fetchone()
    if not a:
        raise SceneError(404, "素材不存在。")
    cfg = json.loads((ROOT / "standard.json").read_text("utf-8"))
    keep = {"C4-1"}                            # 只留正中的圆形展台
    removed = [str(it.get("instance")) for it in (cfg.get("layout") or [])
               if isinstance(it, dict) and str(it.get("instance", "")) not in keep]
    cfg["layout"] = [it for it in (cfg.get("layout") or [])
                     if isinstance(it, dict) and str(it.get("instance", "")) in keep]
    # 让引擎在加载时就移除这些部件（而不是先全建出来再隐藏）：更省性能，也不会先闪一下背景展厅。
    cfg["removedParts"] = removed
    cfg["resources"] = {"C4-1": aid}           # 展品挂在中间那个会转的圆台上
    for item in cfg["layout"]:
        if item.get("instance") == "C4-1":
            cfg["previewSpot"] = [item.get("x", 0), item.get("z", 0)]
            break
    g = cfg.get("guide") if isinstance(cfg.get("guide"), dict) else {}
    g["show"] = False                          # 展示时不显示展厅自带导购
    cfg["guide"] = g
    # 不用访客模式：访客页会关掉鼠标旋转/缩放；单件展示要保持可自由查看。
    scene_page(h, {"id": 0, "name": name or a["name"], "draft": json.dumps(cfg), "revision": 0, "logo": None},
               "model", [dict(a)], guest=False)


def model_preview(h, db, user, aid):
    a = db.execute("select id,name,size,kind from media where id=? and company=? and kind='model'",
                   (aid, user["company"])).fetchone()
    if not a:
        raise SceneError(404, "模型不存在。")
    asset_preview(h, db, aid, a["name"])

def checked_config(raw):
    def check(v):
        if isinstance(v,str):
            if re.search(r'''[<>"'`&]|(?:javascript|data|blob):''',v,re.I) or v in ("__proto__","prototype","constructor"):
                raise ValueError()
        elif isinstance(v,dict):
            for k,x in v.items():
                check(k)
                check(x)
        elif isinstance(v,list):
            for x in v: check(x)
    try:
        cfg=json.loads(raw,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(cfg,dict) or cfg.get("version")!=7 or not isinstance(cfg.get("layout"),list):
            raise ValueError()
        check(cfg)
        if "v3" in cfg:
            check_v3(cfg["v3"])
        if "architecture" in cfg:
            try:
                floorplan.validate(cfg["architecture"])
            except ValueError as exc:
                raise SceneError(400,str(exc)) from None
        parts=cfg.get("removedParts",[])
        if not isinstance(parts,list) or any(not isinstance(k,str) or not re.fullmatch(r"[A-F][1-6]-[1-9]\d{0,6}",k) for k in parts):
            raise ValueError()
        refs=cfg.get("resources",{})
        if not isinstance(refs,dict) or any(not re.fullmatch(r"(?:[A-F][1-6]-[1-9]\d{0,6}|badge)",k)
                or type(v) is not int or not 1<=v<=2**53 for k,v in refs.items()):
            raise ValueError()
        sand=cfg.get("sandTables",{})
        if not isinstance(sand,dict) or len(sand)>64:
            raise ValueError()
        for k,v in sand.items():
            if not isinstance(k,str) or not re.fullmatch(r"[A-F][1-6]-[1-9]\d{0,6}",k):
                raise ValueError()
            if not isinstance(v,dict) or v.get("preset") not in ("default","industry","green","custom","none"):
                raise ValueError()
            hidden=v.get("hidden",[])
            if not isinstance(hidden,list) or len(hidden)>5 or any(h not in ("roads","green","buildings","river","landmark") for h in hidden):
                raise ValueError()
            for flag in ("spin","flow"):
                if flag in v and not isinstance(v[flag],bool):
                    raise ValueError()
        channels=cfg.get("screenChannels",{})
        if not isinstance(channels,dict) or len(channels)>64:
            raise ValueError()
        for k,v in channels.items():
            if not isinstance(k,str) or not re.fullmatch(r"[A-F][1-6]-[1-9]\d{0,6}",k):
                raise ValueError()
            if not isinstance(v,list) or not 1<=len(v)<=12:
                raise ValueError()
            if any(type(x) is not int or not 1<=x<=2**53 for x in v) or len(set(v))!=len(v):
                raise ValueError()
        return cfg,refs
    except (ValueError,TypeError,RecursionError):
        raise SceneError(400,"配置无效：请使用纯文本，不要输入 HTML、引号或临时资源地址。") from None


TEXTUAL = ("text/", "application/json", "application/javascript")


def wants_gzip(h):
    return "gzip" in (h.headers.get("Accept-Encoding") or "").lower()


def send(h, data, mime, policy=None, cache="no-store", etag=None, packed=None):
    """packed: pre-compressed gzip bytes; False = never compress; None = gzip textual replies on the fly."""
    if etag and h.headers.get("If-None-Match") == etag:
        h.send_response(304)
        h.send_header("ETag", etag)
        h.send_header("Cache-Control", cache)
        h.end_headers()
        return
    body, encoded = data, False
    if wants_gzip(h):
        if packed:
            body, encoded = packed, True
        elif packed is None and len(data) > 1024 and mime.startswith(TEXTUAL):
            # Level 4: the 1.3 MB scene page shrinks to about a third in well under 100 ms.
            body, encoded = gzip.compress(data, 4), True
    h.send_response(200)
    h.send_header("Content-Type", mime)
    h.send_header("Cache-Control", cache)
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Vary", "Accept-Encoding")
    if etag:
        h.send_header("ETag", etag)
    if encoded:
        h.send_header("Content-Encoding", "gzip")
    if policy:
        h.send_header("Content-Security-Policy", policy)
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


_STATIC = {}


def static_asset(path):
    """Read, hash and (if worthwhile) gzip each runtime file once per server process."""
    hit = _STATIC.get(path)
    if hit is None:
        if path == KTX2_THREE:
            raw, suffix = ktx2_three_bridge(), ".js"
        else:
            p = ASSETS[path]
            raw, suffix = p.read_bytes(), p.suffix
        packed = gzip.compress(raw, 9)
        hit = _STATIC[path] = (raw, '"' + hashlib.sha256(raw).hexdigest()[:32] + '"',
                               packed if len(packed) < .9 * len(raw) else False, suffix)
    return hit


def serve_asset(h, path):
    """Public runtime assets (three.js / KTX2 / HDRI / Rocketbox). No login: these are program
    files, already served anonymously to portal visitors under /portal/assets/."""
    raw, etag, packed, suffix = static_asset(path)
    mime = {".js": "text/javascript", ".wasm": "application/wasm", ".json": "application/json"}.get(
        suffix, "application/octet-stream")
    # Emscripten uses dynamic bindings only inside the fixed Basis decoder worker.
    policy = "default-src 'none'; script-src 'self' 'unsafe-eval'" if path.endswith("/scene-worker.js") else None
    # Runtime files only change with a new program version; revalidate by ETag after a week.
    return send(h, raw, mime, policy, cache="private, max-age=604800", etag=etag, packed=packed or False)


def handle(h, db, user, post):
    if not user:
        raise SceneError(401, "登录已过期，请重新登录。")
    # 设备预览会带 ?device=&pr=&guest= 之类的参数：路由只看路径（场景自己读 location.search）。
    query = h.path.split("?", 1)[1] if "?" in h.path else ""
    guest = "guest=1" in query
    path_only = h.path.split("?", 1)[0]
    if path_only != h.path:
        h.path = path_only
    studio=isinstance(user,dict) and user.get("studio",False)
    history=re.fullmatch(r"/scene/version-([1-9]\d{0,14})",h.path)
    if history and not post:
        if user["role"]!="admin":
            raise SceneError(403,"仅企业管理员可预览历史版本。")
        rid=int(history[1])
        row=db.execute("""select h.id,h.name || ' · V' || r.id as name,r.revision,r.config as draft,
                           (select m.data from placements p join media m on m.id=p.asset
                            where p.hall=h.id and p.version='v'||r.id and p.slot='logo') logo
                           from releases r join halls h on h.id=r.hall where r.id=? and h.company=?""",
                       (rid,user["company"])).fetchone()
        if not row:
            raise SceneError(404,"历史版本不存在。")
        assets=[dict(a) for a in db.execute("""select distinct m.id,m.name,m.kind,m.size from media m join placements p
                           on p.asset=m.id where p.hall=? and p.version=? and p.slot!='logo'""",(row["id"],f"v{rid}"))]
        return scene_page(h,row,"history",assets,company=hall_company_name(db,row["id"]),
                          base_entrance=bases.entrance(db))
    model=re.fullmatch(r"/scene/model-([1-9]\d{0,14})",h.path)
    if model and not post:
        if user["role"]!="admin":
            raise SceneError(403,"仅企业管理员可预览素材库。")
        return model_preview(h,db,user,int(model[1]))
    if not post and (h.path in ASSETS or h.path == KTX2_THREE):
        return serve_asset(h, h.path)
    base = re.fullmatch(r"/scene/base-(edit|preview|config|publish)", h.path)
    if base:
        if not user or user["role"] != "platform":
            raise SceneError(403, "仅平台管理员可编辑「基础库」。")
        mode = base[1]
        if post != (mode in ("config", "publish")):
            raise SceneError(405, "操作方式不正确。")
        cfg_text = bases.text(db)
        if not cfg_text:
            raise SceneError(404, "基础库尚未初始化。")
        row = {"id": "base", "name": "基础库 · 数字人装配", "draft": cfg_text,
               "revision": bases.revision(db), "logo": None,
               "live_revision": None, "live_config": None, "live_logo": None}
        if not post:
            assets = library.catalog(db, user["company"] or 0)     # 平台素材属于设计室公司 0
            return scene_page(h, row, "edit", assets, studio=True, boot="edit",
                              base_guide=bases.guide(db), base_entrance=bases.entrance(db))
        size = h.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,8}", size) or int(size) > MAX_UPLOAD:
            raise SceneError(413, "基础库配置过大。")
        if h.headers.get("If-Match", "") != str(row["revision"]):
            raise SceneError(409, "基础库已被其他人修改，请刷新后重试。")
        if mode == "publish":
            send(h, json.dumps({"rev": row["revision"]}).encode(), "application/json")
            return
        cfg, refs = checked_config(h.read_body(int(size)))
        if refs:
            raise SceneError(400, "基础库请使用平台素材库里的素材，不要引用编号。")
        rev = bases.save(db, json.dumps(cfg, ensure_ascii=False))
        releases.audit(db, None, user["login"], "保存基础库", "数字人装配")
        db.commit()                                  # 与 /scene/<id>-config 一样显式提交
        send(h, json.dumps({"rev": rev}).encode(), "application/json")
        return
    match = re.fullmatch(r"/scene/([1-9]\d{0,14})-(edit|preview|live|logo|config|publish)", h.path)
    if not match:
        raise SceneError(404, "找不到展厅。")
    hid, mode = int(match[1]), match[2]
    if post != (mode in ("logo","config","publish")):
        raise SceneError(405, "操作方式不正确。")
    if mode != "live" and user["role"] != "admin":
        raise SceneError(403, "只有企业管理员可以访问草稿。")
    # 平台管理员没有企业归属：线上版本（只读）允许看任意展厅，草稿仍只归企业。
    owner = user["company"]
    if owner is None and user["role"] == "platform" and mode == "live":
        # 只放开企业展厅的线上版本；模板设计厅仍不可直达（沿用原规则）。
        hall = db.execute("""select company from halls h where h.id=?
                             and not exists(select 1 from template_designs d where d.hall=h.id)""",
                          (hid,)).fetchone()
        owner = hall["company"] if hall else None
    row = db.execute("""select h.id,h.name,h.draft,coalesce(s.revision,0) as revision,
             (select m.data from placements p join media m on m.id=p.asset where p.hall=h.id and p.slot='logo' and p.version='draft') logo,
             s.live_revision,s.live_config,
             (select m.data from placements p join media m on m.id=p.asset where p.hall=h.id and p.slot='logo' and p.version='live') live_logo
             from halls h left join hall_state s on s.hall=h.id
             where h.id=? and h.company=?""", (hid,owner)).fetchone()
    if not row or (mode == "live" and row["live_revision"] is None):
        raise SceneError(404, "找不到可访问的展厅。")
    if not post:
        assets = library.catalog(db,user["company"]) if mode=="edit" else [dict(x) for x in db.execute(
            """select distinct m.id,m.name,m.kind,m.size from media m join placements p on m.id=p.asset where p.hall=? and p.version=? and p.slot!='logo'""",
            (hid,"live" if mode=="live" else "draft"))]
        return scene_page(h,row,mode,assets,studio=studio,guest=guest,base_guide=bases.guide(db),
                          company=hall_company_name(db,hid), base_entrance=bases.entrance(db))
    header = h.headers.get("If-Match","")
    if header != str(row["revision"]):
        raise SceneError(409, "草稿已变更，请刷新后核对，不会覆盖其他人的修改。")
    size = h.headers.get("Content-Length","")
    if not re.fullmatch(r"[0-9]{1,8}",size) or int(size)>MAX_UPLOAD:
        raise SceneError(413, "Logo 文件上限为 4 MB。")
    rev = row["revision"]
    if mode == "logo":
        if not plans.allows(db, user["company"], "brand"):
            raise SceneError(403, "当前套餐不含自定义 Logo 形象墙。")
        normalized = png_logo(h.read_body(int(size)))
    elif mode=="config":
        if int(size)>1024*1024:
            raise SceneError(413,"配置超过 1 MiB。请用素材库保存媒体。")
        cfg,refs=checked_config(h.read_body(int(size)))
        if not studio and floorplan.structure_changed(json.loads(row["draft"]),cfg):
            raise SceneError(403,"建筑布局由平台模板锁定；企业只能编辑布展内容。")
    elif int(size) != 0:
        raise SceneError(400, "发布无需提交文件。")
    db.execute("insert into hall_state(hall) values(?) on conflict do nothing",(hid,))
    if mode == "logo":
        aid=library.store(db,user["company"],"Logo.png","image","image/png",normalized)
        library.place(db,hid,"draft","logo",aid)
        cfg=json.loads(row["draft"])
        for key in list(cfg.get("resources",{})):
            if key.startswith(("A4-","B2-")):
                del cfg["resources"][key]
                db.execute("delete from placements where hall=? and version='draft' and slot=?",(hid,key))
        db.execute("update halls set draft=? where id=?",(json.dumps(cfg,ensure_ascii=False),hid))
        changed = db.execute("update hall_state set revision=revision+1 where hall=? and revision=?",(hid,rev))
        result = {"rev":rev+1,"logo":"data:image/png;base64,"+base64.b64encode(normalized).decode()}
    elif mode=="config":
        channels = cfg.get("screenChannels") or {}
        for slot, ids in channels.items():
            if not slot.startswith("D4-"):
                raise SceneError(400,"只有屏幕展位 D4 可以设置电视频道。")
            refs[slot] = ids[0]
        db.execute("delete from placements where hall=? and version='draft' and slot!='logo'",(hid,))
        for slot,aid in refs.items():
            item=db.execute("select kind from media where id=? and company=?",(aid,user["company"])).fetchone()
            if not item:
                raise SceneError(404,"所选素材不存在或不属于本企业。")
            code=slot.split("-")[0]
            compatible={"model":{"C1","C2","C3","C4","F6"},"video":{"D4"},
                        "image":{"badge","A4","B2","B4","C1","C2","C3","C4","D1","D2","D3","D4","F4"}}
            if code not in compatible[item["kind"]]:
                raise SceneError(400,"素材类型与展位不匹配。")
            library.place(db,hid,"draft",slot,aid)
        for slot, ids in channels.items():
            for idx, aid in enumerate(ids[1:], start=2):
                item=db.execute("select kind from media where id=? and company=?",(aid,user["company"])).fetchone()
                if not item:
                    raise SceneError(404,"所选素材不存在或不属于本企业。")
                if item["kind"]!="video":
                    raise SceneError(400,"电视频道只能挂接视频素材。")
                library.place(db,hid,"draft",f"{slot}#{idx}",aid)
        db.execute("update halls set draft=? where id=?",(json.dumps(cfg,ensure_ascii=False),hid))
        changed=db.execute("update hall_state set revision=revision+1 where hall=? and revision=?",(hid,rev))
        result={"rev":rev+1}
    else:
        changed = db.execute("""update hall_state set live_revision=revision,live_logo=logo,
                             live_config=(select draft from halls where id=?) where hall=? and revision=?""",(hid,hid,rev))
        db.execute("delete from placements where hall=? and version='live'",(hid,))
        db.execute("insert into placements select hall,'live',slot,asset from placements where hall=? and version='draft'",(hid,))
        result = {"rev":rev}
    if changed.rowcount != 1:
        raise SceneError(409, "草稿已变更，请刷新后核对。")
    if mode=="publish":
        rid=releases.record(db,hid,user["login"])
        if studio:
            import templates
            templates.published(db,hid)
        releases.audit(db,user["company"],user["login"],"发布模板" if studio else "发布",f"展厅 {hid} / V{rid}")
    db.commit()
    send(h,json.dumps(result).encode(),"application/json")
