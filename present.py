"""一端控多端演示（Present / one screen drives many）。

企业管理员用手机或 iPad 讲解，客户的电视 / 手机 / 电脑**不用装任何软件**，
打开一个浏览器链接就能同步看到同一幅画面。

流程
----
1. 企业管理员在「一端控多端」页挑一个**线上**展厅 → 开始演示（生成 6 位同步码）。
2. 管理员在 `/present/control/<码>` 里讲解：这就是 3D 展厅本身，可自由旋转 / 缩放 /
   走动。机位每 0.5 秒上传（`POST /present/state`），只在真的动了才上传。
3. 把客户链接 `/present/view/<码>` 发给客户（电视 / 手机 / 电脑浏览器打开即可）：
   只读、自动跟随机位、禁止操作，客户看到的就是管理员正在讲的画面。
4. 默认每个企业**前 3 次免费**；之后每次开始演示按「一端控多端演示」单价扣积分，
   余额不足直接拒绝并提示联系平台管理员（不会扣成负数）。

存储
----
``present_sessions``  每次演示：同步码 / 企业 / 展厅 / 是否收费 / 是否进行中 / 机位 / 到期。
"""

import json
import re
import secrets
import time
from datetime import datetime, timezone

import points
import scene

# ---------------------------------------------------------------- 常量 -----
KEY = "present"
FREE = 3                 # 每个企业免费体验次数
TTL = 2 * 3600           # 一次演示的有效期（秒）
CODE_LEN = 6
# 去掉容易看错的 0/O/1/I/L：客户要能照着念 / 手打同步码
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
MAX_STATE = 400          # 机位 JSON 体量上限（防御异常输入）
POLL_MS = 500            # 控制端上传间隔
VIEW_MS = 700            # 客户端拉取间隔

SCHEMA = """
create table if not exists present_sessions(
 id integer primary key autoincrement,
 code text not null unique,
 company integer not null,
 hall integer not null,
 title text not null default '',
 charged integer not null default 0,
 active integer not null default 1,
 revision integer not null default 0,
 state text not null default '{}',
 clients integer not null default 0,
 created integer not null default 0,
 expires integer not null default 0);
create index if not exists present_sessions_company on present_sessions(company, id desc);
"""


def migrate(db):
    db.executescript(SCHEMA)


# ------------------------------------------------------------------ 工具 ----
def now():
    return int(time.time())


def stamp(epoch):
    try:
        return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%d %H:%M")
    except (OSError, ValueError, OverflowError):
        return ""


def new_code(db):
    for _ in range(24):
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
        if not db.execute("select 1 from present_sessions where code=?", (code,)).fetchone():
            return code
    raise scene.SceneError(503, "同步码生成失败，请稍后再试。")


def used_free(db, company):
    row = db.execute("select count(*) from present_sessions where company=? and charged=0",
                     (company,)).fetchone()
    return int(row[0]) if row else 0


def free_left(db, company):
    return max(0, FREE - used_free(db, company))


def live_halls(db, company):
    return db.execute("""select h.id,h.name,coalesce(s.revision,0) as revision
                         from halls h join hall_state s on s.hall=h.id
                         where h.company=? and s.live_revision is not null
                         order by h.id desc""", (company,)).fetchall()


def sessions(db, company, limit=20):
    return db.execute("""select * from present_sessions where company=?
                         order by id desc limit ?""", (company, max(1, min(int(limit), 100)))).fetchall()


def get(db, code, company=None):
    code = (code or "").strip().upper()
    if not re.fullmatch(r"[0-9A-Z]{4,12}", code):
        return None
    if company is None:
        return db.execute("select * from present_sessions where code=?", (code,)).fetchone()
    return db.execute("select * from present_sessions where code=? and company=?",
                      (code, company)).fetchone()


def is_open(row):
    return bool(row) and bool(row["active"]) and int(row["expires"]) > now()


# ------------------------------------------------------------- 开始 / 结束 --
def start(db, user, hall, actor=""):
    """开始一次演示：收费规则在这里，返回新会话行。"""
    if not user or user["role"] != "admin" or not user["company"]:
        raise scene.SceneError(403, "仅企业管理员可以开始一端控多端演示。")
    company = user["company"]
    row = db.execute("""select h.id,h.name,coalesce(s.revision,0) as revision
                        from halls h join hall_state s on s.hall=h.id
                        where h.id=? and h.company=? and s.live_revision is not null""",
                     (int(hall), company)).fetchone()
    if not row:
        raise scene.SceneError(404, "展厅不存在，或还没有发布（演示只能用已发布的线上展厅）。")
    charged = 0
    if free_left(db, company) > 0:
        charged = 0                      # 免费体验
    else:
        try:
            price = points.cost(db, "present")
            points.charge(db, company, "present", actor or user["login"], f'演示展厅 {row["id"]} {row["name"]}')
            charged = price
        except points.PointError as exc:
            raise scene.SceneError(exc.status, str(exc)) from None
    code = new_code(db)
    cur = db.execute("""insert into present_sessions(code,company,hall,title,charged,active,
                              revision,state,created,expires)
                        values(?,?,?,?,?,1,0,'{}',?,?)""",
                     (code, company, row["id"], row["name"], charged, now(), now() + TTL))
    return db.execute("select * from present_sessions where id=?", (cur.lastrowid,)).fetchone()


def stop(db, user, code, actor=""):
    if not user or user["role"] != "admin" or not user["company"]:
        raise scene.SceneError(403, "仅企业管理员可以结束演示。")
    row = get(db, code, user["company"])
    if not row:
        raise scene.SceneError(404, "演示不存在。")
    db.execute("update present_sessions set active=0 where id=?", (row["id"],))
    import releases
    releases.audit(db, user["company"], user["login"], "结束演示", row["code"])


def touch_client(db, code):
    db.execute("update present_sessions set clients=clients+1 where code=?", ((code or "").upper(),))


# ------------------------------------------------------- 机位 / 数字人 ----
def _num(v, nd=3):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if not -1e5 <= v <= 1e5 or v != v:
        return None
    return round(v, nd)


def clean_guide(raw):
    """数字人导购的状态：{on, x, z, y, fx, fz, m}（x/z 世界坐标，fx/fz 朝向，m 动作名）。

    客户端把这份状态原样应用到自己的场景里，于是「副屏」的数字人也会跟着走、跟着讲。
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    if not isinstance(raw, dict):
        return None
    if not raw.get("on"):
        return {"on": 0}
    x, z = _num(raw.get("x")), _num(raw.get("z"))
    if x is None or z is None:
        return None
    y = _num(raw.get("y")) or 0
    fx, fz = _num(raw.get("fx")) or 0, _num(raw.get("fz")) or 1
    m = str(raw.get("m") or "")[:10]
    s = _num(raw.get("s"))
    if s is None:
        s = 1.0
    s = max(0.05, min(4.0, s))
    return {"on": 1, "x": x, "y": y, "z": z, "fx": fx, "fz": fz, "m": m, "s": s}


def clean_state(payload):
    """把上传的画面收成 {p:[x,y,z],t:[x,y,z],f:number,g:{…}}；不合法就返回 None。"""
    if not isinstance(payload, dict):
        return None
    def vec(v):
        if isinstance(v, str):
            v = v.split(",")
        if not isinstance(v, (list, tuple)) or len(v) != 3:
            return None
        out = []
        for n in v:
            c = _num(n, 4)
            if c is None:
                return None
            out.append(c)
        return out
    p, t = vec(payload.get("p")), vec(payload.get("t"))
    if not p or not t:
        return None
    try:
        f = float(payload.get("f") or 0)
    except (TypeError, ValueError):
        f = 0
    f = round(f, 2) if 1 <= f <= 179 else 0
    out = {"p": p, "t": t, "f": f}
    guide = clean_guide(payload.get("g"))
    if guide is not None:
        out["g"] = guide
    return out


def publish(db, user, code, payload):
    """控制端上传机位。只有该企业的管理员能写；只在变化时更新（省流量）。"""
    if not user or user["role"] != "admin" or not user["company"]:
        raise scene.SceneError(403, "只有演示的控制端可以上传画面。")
    row = get(db, code, user["company"])
    if not row:
        raise scene.SceneError(404, "演示不存在。")
    if not is_open(row):
        raise scene.SceneError(410, "演示已结束。")
    state = clean_state(payload)
    if not state:
        raise scene.SceneError(400, "机位数据不合法。")
    blob = json.dumps(state, separators=(",", ":"))
    if blob == row["state"]:
        return
    if len(blob) > MAX_STATE:
        raise scene.SceneError(413, "机位数据过大。")
    db.execute("""update present_sessions set state=?,revision=revision+1 where id=?""",
               (blob, row["id"]))


def state(db, code, since=-1):
    """客户端轮询：返回最新机位（since 未变时只返回最小信息）。"""
    row = get(db, code)
    if not row:
        return {"ok": False, "end": True, "reason": "missing"}
    if not is_open(row):
        return {"ok": True, "end": True, "reason": "ended", "title": row["title"]}
    out = {"ok": True, "end": False, "title": row["title"], "rev": int(row["revision"])}
    if int(row["revision"]) != int(since):
        try:
            out["state"] = json.loads(row["state"] or "{}")
        except ValueError:
            out["state"] = {}
    return out


# ------------------------------------------------------------------ 场景 ----
def serve_scene(h, db, code):
    """`/portal/scene/<码>`：会话对应展厅的只读线上版（客户端页嵌在 iframe 里）。

    刻意放在 /portal/ 下（与 /portal/hall/<id> 同深度）：引擎的相对资源
    ``../assets/…`` 才会解析到 ``/portal/assets/…``（数字人模型 / HDRI / KTX2）。
    """
    row = get(db, code)
    if not row:
        raise scene.SceneError(404, "演示不存在。")
    if not is_open(row):
        raise scene.SceneError(410, "演示已结束。")
    scene.public_hall(h, db, int(row["hall"]), company=int(row["company"]), nav="")


def scene_src(code, extra=""):
    # 引擎用 new URL('../assets/…', location.href) 取运行时资源（数字人模型、HDRI、KTX2 解码器）。
    # 所以演示场景必须放在 /portal/ 下、且与 /portal/hall/<id> 同样深三层，
    # '../assets/' 才会正好解析到 /portal/assets/（否则数字人等资源 404）。
    return f"/portal/scene/{code}{extra}"


# ------------------------------------------------------------------ 页面 ----
VIEW_CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; "
            "worker-src 'self' blob:; frame-src 'self'; base-uri 'none'; form-action 'self'")

_VIEW_CSS = """
html,body{margin:0;height:100%;background:#0b1017;color:#e8eef5;font:15px/1.4 system-ui,-apple-system,'Segoe UI',sans-serif}
*{box-sizing:border-box}
html,body{overflow:hidden;overscroll-behavior:none;-webkit-text-size-adjust:100%;touch-action:manipulation}
#pvBar,#pcBar{position:fixed;z-index:10;left:0;right:0;top:0;display:flex;align-items:center;gap:10px;
 padding:calc(env(safe-area-inset-top,0px) + 8px) 12px 8px;background:linear-gradient(180deg,rgba(8,12,18,.92),rgba(8,12,18,.55));backdrop-filter:blur(8px)}
#pvBar .grow,#pcBar .grow{flex:1;min-width:0}
#pvBar b,#pcBar b{font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#pvBar span,#pcBar span{opacity:.8}
iframe{position:absolute;left:0;top:0;width:100%;height:100%;border:0;background:#0b1017}
/* 控制端留出顶栏高度：把 3D 场景往下推 */
body.ctl iframe{top:44px;height:calc(100% - 44px)}
body.ctl #pcBar{position:fixed}
/* 横屏（手机 / iPad）＝沉浸式全屏：隐藏我们自己的顶栏，画面铺满 */
body.immersive #pvBar,body.immersive #pcBar{display:none}
body.immersive iframe{top:0!important;height:100%!important}
.chip{display:inline-flex;align-items:center;gap:6px;background:rgba(255,255,255,.14);
 border:1px solid rgba(255,255,255,.22);border-radius:999px;padding:3px 10px;min-height:0}
#pcCode,#pcCode2{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-weight:700;letter-spacing:.12em;font-size:17px}
a.lnk,button.lnk{color:#a9d4ff;background:none;border:0;cursor:pointer;font:inherit;padding:4px 6px;min-height:0}
a.lnk:hover,button.lnk:hover{text-decoration:underline}
#pvSync{opacity:.85}
.small{font-size:12.5px;opacity:.75}
#pvMini{position:fixed;z-index:11;left:50%;top:calc(env(safe-area-inset-top,0px) + 8px);transform:translateX(-50%);
 display:none;align-items:center;gap:6px;background:rgba(8,12,18,.55);border:1px solid rgba(255,255,255,.18);
 color:#e8eef5;border-radius:999px;padding:4px 12px;font:12.5px/1.3 system-ui;opacity:.62;cursor:pointer;backdrop-filter:blur(6px)}
body.view.immersive #pvMini{display:inline-flex}
#pvMini i{width:7px;height:7px;border-radius:50%;background:#4cd07d;box-shadow:0 0 6px #4cd07d}
#pvMini.off i{background:#e0685a;box-shadow:none}
@media(max-width:640px){#pcBar{gap:6px;padding:6px 10px}.hideS{display:none}}
"""

_CLIENT_JS = r"""
(function(){
  var node=document.getElementById('presentCfg'),cfg={};
  try{cfg=node?JSON.parse(node.textContent):{}}catch(e){cfg={}}
  var code=cfg.code||'';
  var frame=document.getElementById('presentFrame');
  if(!frame||!code)return;
  var view=document.getElementById('pvSync'),rev=-1,dead=false;
  if(!window.t){window.t=function(s){return s}}
  function cam(){try{var w=frame.contentWindow;return w&&w.ShowroomCam||null}catch(e){return null}}
  function note(s){if(view)view.textContent=s}
  /* ---- 全屏 / 横屏沉浸：手机与 iPad 横屏时自动铺满；有全屏 API 的浏览器（安卓微信/Chrome）再真全屏 ---- */
  function fsOn(el){try{var f=el.requestFullscreen||el.webkitRequestFullscreen||el.msRequestFullscreen;
    if(!f)return false;var r=f.call(el);if(r&&r.catch)r.catch(function(){});return true}catch(e){return false}}
  function isFs(){return !!(document.fullscreenElement||document.webkitFullscreenElement)}
  function landscape(){try{return (window.innerWidth>window.innerHeight+8)||
    !!(screen.orientation&&screen.orientation.type&&screen.orientation.type.indexOf('landscape')===0)}catch(e){return window.innerWidth>window.innerHeight+8}}
  function immersive(){var land=landscape();document.body.classList.toggle('immersive',land);return land}
  function fit(){immersive()}
  function tryFull(){var land=immersive();if(land&&!isFs())fsOn(frame)}
  function toggleFull(){if(isFs()){try{(document.exitFullscreen||document.webkitExitFullscreen||function(){}).call(document)}catch(e){}}
    else{var ok=fsOn(frame);if(!ok){immersive();document.body.classList.toggle('immersive')}}}
  window.addEventListener('resize',fit,{passive:true});
  window.addEventListener('orientationchange',function(){setTimeout(function(){fit();tryFull()},260)});
  fit();
  /* 浏览器要求「全屏」必须由用户手势触发：第一次触摸时顺带尝试一次 */
  function once(){window.removeEventListener('pointerdown',once);window.removeEventListener('touchstart',once);tryFull()}
  window.addEventListener('pointerdown',once);
  window.addEventListener('touchstart',once);
  /* 客户端页面保持干净：只留 3D 画面。数字人本身留在场景里，只藏它的按钮 / 气泡 / 提示条。 */
  var HIDE=['v2bar','mTop','visToolsBtn','visTools','gdFab','gdTag','gdBubble','gdPanel',
            'mHint','hint','modeTip','saveStatus','qinfo','labels','tools','panel','style',
            'rpanel','cadBar','cadTitle','views','roamBtn','rmTop','rmMap','rmHud','rmBtn','mMenuSheet'];
  function clean(){try{var d=frame.contentDocument;if(!d)return;
    for(var i=0;i<HIDE.length;i++){var el=d.getElementById(HIDE[i]);if(el)el.style.display='none'}
  }catch(e){}}
  function gapi(){try{return frame.contentWindow.ShowroomGuide||null}catch(e){return null}}
  var mini=document.getElementById('pvMini');
  if(mini){mini.addEventListener('click',toggleFull)}
  if(cfg.role==='view'){
    document.body.classList.add('view','immersive');     // 客户页默认就铺满，不留我们自己的横条
    note(t('正在与演示同步…'));
    function setMini(text,off){if(!mini)return;var s=mini.querySelector('span');if(s)s.textContent=text;mini.classList.toggle('off',!!off);try{mini.style.display=off?'inline-flex':'inline-flex'}catch(e){}}
    function lock(){var c=cam();if(c){try{c.lock(true)}catch(e){}}}
    /* 数字人跟着走：把引擎「跟随接待台」的自动摆放关掉，照抄控制端的姿态与动作 */
    function neutralize(){try{var r=frame.contentWindow.ShowroomRoam;
      if(r&&!r.__presentPinned){Object.defineProperty(r,'guided',{configurable:true,get:function(){return true}});r.__presentPinned=1}}catch(e){}}
    var gTarget=null,gCur=null,gMotion=null,gLast=0;
    function applyGuide(g){if(!g)return;if(!g.on){gTarget=null;return}
      var t={x:g.x,y:g.y||0,z:g.z,yaw:Math.atan2(g.fx||0,g.fz||1),s:(g.s||1)};
      if(gTarget&&(Math.abs(t.x-gTarget.x)+Math.abs(t.z-gTarget.z)>6))gCur=null;   // 站点跳变：直接落位
      gTarget=t;
      if(g.m&&g.m!==gMotion){gMotion=g.m;var a=gapi();if(a&&a.playMotion){try{a.playMotion(g.m)}catch(e){}}}}
    function tickGuide(now){var a=gapi(),dt=gLast?Math.min(.1,(now-gLast)/1000):.016;gLast=now;
      if(a&&gTarget){
        if(!gCur){gCur={x:gTarget.x,y:gTarget.y,z:gTarget.z,yaw:gTarget.yaw,s:gTarget.s}}
        var k=1-Math.exp(-dt*12);
        gCur.x+=(gTarget.x-gCur.x)*k;gCur.y+=(gTarget.y-gCur.y)*k;gCur.z+=(gTarget.z-gCur.z)*k;
        gCur.s+=(gTarget.s-gCur.s)*k;
        var dy=Math.atan2(Math.sin(gTarget.yaw-gCur.yaw),Math.cos(gTarget.yaw-gCur.yaw));
        gCur.yaw+=dy*k;
        try{if(a.presentPrior)a.presentPrior(gCur.x,gCur.y,gCur.z,gCur.yaw,gCur.s);
             else if(a.moveGuide)a.moveGuide(gCur.x,gCur.z,gCur.yaw)}catch(e){}
      }
      requestAnimationFrame(tickGuide);
    }
    function pull(){
      if(dead)return;
      fetch('/present/state/'+code+'?since='+rev,{cache:'no-store'}).then(function(r){return r.json()})
        .then(function(d){
          if(d.end){dead=true;setMini(t('演示已结束'),true);note(t('演示已结束，可以关闭这个页面了。'));return}
          if(typeof d.rev==='number'&&d.rev!==rev){
            rev=d.rev;var st=d.state||{};
            var c=cam();if(c&&st){try{c.set(st)}catch(e){}}
            applyGuide(st.g);setMini(t('正在与演示同步…'),false);}
        }).catch(function(){setMini(t('连接演示中，请稍候…'),true)});
    }
    frame.addEventListener('load',function(){clean();neutralize();lock();pull()});
    setInterval(pull,500);
    setInterval(function(){lock();clean();neutralize();if(dead)setMini(t('演示已结束'),true)},2500);
    requestAnimationFrame(tickGuide);
  }
  if(cfg.role==='control'){
    var last='';
    function guideRead(){var a=gapi();if(!a)return null;var p=null;try{p=a.position()}catch(e){}
      if(!p)return {on:0};
      var f={x:0,z:1};try{f=a.forward()}catch(e){}
      var m='';try{m=a.motion||''}catch(e){}
      var s=1;try{s=+(a.scale||1)||1}catch(e){}
      return {on:1,x:+p.x.toFixed(3),y:+p.y.toFixed(3),z:+p.z.toFixed(3),
              fx:+f.x.toFixed(3),fz:+f.z.toFixed(3),m:m,s:+s.toFixed(3)};}
    function push(){
      var c=cam();if(!c)return;
      var st=c.get();if(!st)return;
      var g=guideRead();
      var key=st.p.join(',')+'|'+st.t.join(',')+'|'+st.f+'|'+(g?JSON.stringify(g):'');
      if(key===last)return;
      last=key;
      var body=new URLSearchParams({code:code,p:st.p.join(','),t:st.t.join(','),f:String(st.f)});
      if(g)body.set('g',JSON.stringify(g));
      fetch('/present/state',{method:'POST',keepalive:true,
        headers:{'Content-Type':'application/x-www-form-urlencoded'},body:body})
        .catch(function(){});
    }
    setInterval(push,400);
    /* 数字人导览会接管相机：点一下 3D 画面、或点「自由控制」，就把控制权收回，随时继续自己讲 */
    function roamApi(){try{return frame.contentWindow.ShowroomRoam||null}catch(e){return null}}
    function guided(){var r=roamApi();try{return !!(r&&r.guided)}catch(e){return false}}
    function freeControl(force){var r=roamApi();if(!r)return;
      var onTour=guided();
      if(!onTour&&!force)return;                       // 没在导览时别打扰漫游
      try{if(onTour&&r.stopGuided)r.stopGuided()}catch(e){}
      if(force){try{if(r.exit)r.exit(true)}catch(e){}}  // 交还普通视角（轨道控制）
      var c=cam();if(c&&c.release)c.release()}
    function inCanvas(e){var t=e.target;try{return !!(t&&t.closest&&t.closest('canvas'))}catch(x){return false}}
    function bindFree(){try{var d=frame.contentDocument;if(!d||d.__presentFree)return;d.__presentFree=1;
      d.addEventListener('pointerdown',function(e){if(inCanvas(e))freeControl(false)},true);
      d.addEventListener('touchstart',function(e){if(inCanvas(e))freeControl(false)},{capture:true,passive:true});
    }catch(e){}}
    frame.addEventListener('load',bindFree);bindFree();setTimeout(bindFree,1200);
    var free=document.getElementById('pcFree');
    if(free){free.addEventListener('click',function(){freeControl(true)})}
    var copy=document.getElementById('pcCopy');
    if(copy){copy.addEventListener('click',function(){
      var url=location.origin+cfg.viewPath;
      var done=function(){copy.textContent=t('已复制');setTimeout(function(){copy.textContent=t('复制客户链接')},1600)};
      if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(url).then(done,function(){fallback(url,done)})}
      else{fallback(url,done)}
    })}
    function fallback(url,done){
      try{var i=document.createElement('input');i.value=url;document.body.appendChild(i);i.select();
        document.execCommand('copy');document.body.removeChild(i);done()}catch(e){prompt(t('复制客户链接'),url)}
    }
    var fs=document.getElementById('pcFull');
    if(fs){fs.addEventListener('click',toggleFull)}
  }
  var vfs=document.getElementById('pvFull');
  if(vfs){vfs.addEventListener('click',toggleFull)}
})();
"""


def _nav_link(label, href):
    return f'<a class="lnk" href="{href}">{label}</a>'


def _document(title, body_class, body):
    return ('<!doctype html><html lang="' + _LANG() + '"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<meta name="robots" content="noindex,nofollow">'
            f'<title>{_esc(title)}</title>'
            f'<style>{_VIEW_CSS}</style>'
            f'<body class="{body_class}">{body}'
            '<script src="/i18n.js"></script><script src="/app.js" defer></script>'
            '</body></html>')


def _LANG():
    import i18n
    return i18n.html_lang()


def _esc(text):
    import ui
    return ui.escape(str(text))


def _lock(html_text):
    """企业自产内容（这里是被嵌进页面的 JSON 配置）加锁，不被整页词典误译。"""
    import ui
    return ui.LOCK_OPEN + html_text + ui.LOCK_CLOSE


def _hall_name(row):
    """展厅名是企业自产内容：加锁不误译；没有名字时才用可翻译的「演示」。"""
    return _lock(_esc(row["title"])) if row["title"] else _esc("演示")


def view_page(h, db, code):
    row = get(db, code)
    if not row:
        raise scene.SceneError(404, "演示不存在。")
    touch_client(db, code)
    db.commit()
    if not is_open(row):
        body = (f'<div id="pvBar"><b>{_hall_name(row)}</b><span class="grow"></span></div>'
                f'<div style="position:absolute;inset:0;display:grid;place-content:center;text-align:center;padding:24px">'
                f'<h1 style="font-weight:600">{_esc("演示已结束")}</h1>'
                f'<p class="small">{_esc("这一场演示已经结束了，可以关闭这个页面。")}</p></div>')
        return _send(h, _document("演示已结束 · " + (row["title"] or ""), "view", body), VIEW_CSP)

    cfg = {"role": "view", "code": row["code"]}
    payload = json.dumps(cfg, ensure_ascii=False).replace("<", "\\u003c")
    body = (f'<div id="pvBar"><b>{_hall_name(row)}</b>'
            f'<span class="chip">{_esc("同步码")} <span id="pcCode2">{_esc(row["code"])}</span></span>'
            f'<span class="grow"></span><span id="pvSync">{_esc("正在与演示同步…")}</span>'
            f'<button class="lnk" id="pvFull" type="button">{_esc("全屏")}</button></div>'
            f'<div id="pvMini"><i></i><span>{_esc("正在与演示同步…")}</span></div>'
            f'<iframe id="presentFrame" src="{_esc(scene_src(row["code"]))}" allowfullscreen></iframe>'
            f'<script type="application/json" id="presentCfg">{_lock(payload)}</script>'
            f'<script src="/present/client.js" defer></script>')
    return _send(h, _document("演示同步 · " + (row["title"] or ""), "view", body), VIEW_CSP)


def control_page(h, db, user, code):
    if not user or user["role"] != "admin" or not user["company"]:
        raise scene.SceneError(403, "仅企业管理员可以控制演示。")
    row = get(db, code, user["company"])
    if not row:
        raise scene.SceneError(404, "演示不存在。")
    if not is_open(row):
        raise scene.SceneError(410, "演示已结束，请回「一端控多端」重新开始。")
    cfg = {"role": "control", "code": row["code"], "viewPath": f"/present/view/{row['code']}",
           "hall": int(row["hall"])}
    payload = json.dumps(cfg, ensure_ascii=False).replace("<", "\\u003c")
    body = (f'<div id="pcBar"><b>{_hall_name(row)}</b>'
            f'<span class="chip">{_esc("同步码")} <span id="pcCode">{_esc(row["code"])}</span></span>'
            f'<button class="lnk" id="pcCopy" type="button">{_esc("复制客户链接")}</button>'
            f'<button class="lnk" id="pcFull" type="button">{_esc("全屏")}</button>'
            f'<button class="lnk" id="pcFree" type="button">{_esc("自由控制")}</button>'
            f'<span class="grow"></span>'
            f'<a class="lnk" href="/present/view/{_esc(row["code"])}" target="_blank" rel="noopener">'
            f'{_esc("预览客户画面")}</a>'
            f'<a class="lnk" href="/present" target="_blank" rel="noopener">{_esc("返回列表")}</a></div>'
            f'<iframe id="presentFrame" src="{_esc(scene_src(row["code"]))}" allowfullscreen></iframe>'
            f'<script type="application/json" id="presentCfg">{_lock(payload)}</script>'
            f'<script src="/present/client.js" defer></script>')
    return _send(h, _document("控制演示 · " + (row["title"] or ""), "ctl", body), VIEW_CSP)


def client_js():
    return _CLIENT_JS.encode()


def _send(h, html, policy):
    import i18n
    return scene.send(h, i18n.render(html).encode(), "text/html; charset=utf-8", policy=policy,
                      cache="no-store")


# ------------------------------------------------------------ 企业后台页 ----
def page(db, user):
    """企业管理员：开始演示 / 进行中的演示 / 免费次数与积分。"""
    import ui
    company = user["company"]
    if not company:
        return ui.hint("平台管理员没有企业展厅，无法开始一端控多端演示。")
    free = free_left(db, company)
    price = points.cost(db, "present")
    halls = live_halls(db, company)
    rows = []
    for row in sessions(db, company, 12):
        open_now = is_open(row)
        state = "进行中" if open_now else ("已结束" if not row["active"] else "已过期")
        links = (ui.btn("继续控制", f'/present/control/{row["code"]}') +
                 ui.btn("客户链接", f'/present/view/{row["code"]}', ghost=True)) if open_now else ""
        stop = (f'<form method="post" action="/present-stop" class="inline">'
                f'<input type="hidden" name="code" value="{_esc(row["code"])}">'
                f'<button class="btn ghost" type="submit">{_esc("结束演示")}</button></form>') if open_now else ""
        fee = "免费体验" if int(row["charged"]) == 0 else f'扣 {int(row["charged"])} 积分'
        rows.append(ui.card(
            f'<h3>{_esc(row["title"])} · <span class="muted">{_esc(row["code"])}</span></h3>'
            f'<p>{_esc(state)} · {_esc(fee)} · {_esc("开始")} {_esc(stamp(row["created"]))} UTC'
            f' · {_esc("客户")} {int(row["clients"])} 次进入</p>' + links + stop))
    choose = ""
    if halls:
        options = "".join(f'<option value="{int(r["id"])}">{_esc(r["name"])}</option>' for r in halls)
        choose = ui.form("present-start",
                         f'<label>选择展厅<select name="hall">{options}</select></label>'
                         f'<label class="check">{_esc("客户链接打开即看，无需安装任何软件")}</label>',
                         "开始演示")
    else:
        choose = ui.hint("还没有已发布的线上展厅：请先在「展厅管理」里发布一个，再回来做演示。")
    return (ui.section("开始一场演示",
                       ui.pills([("免费体验剩余", f"{free} 次"),
                                 ("超出后单价", ("免费" if price <= 0 else f"{price} 积分 / 次")),
                                 ("积分余额", str(points.balance(db, company)))])
                       + ui.hint("用手机或 iPad 讲解，客户的电视 / 电脑 / 手机打开链接就能同步看到画面；"
                                 "客户不用装任何软件，也不能自己操作。每次演示默认有效期 2 小时。")
                       + choose, cls="lead")
            + ui.section("我的演示", ui.grid(rows, 2, cls="mkCards") if rows else
                         ui.hint("还没有演示记录，选一个展厅开始吧。")))


# ------------------------------------------------------------ 平台后台页 ----
def admin_section(db, user):
    """平台后台：演示总览（可选挂在 /workbench）。"""
    import ui
    if not user or user["role"] != "platform":
        return ""
    rows = db.execute("""select p.*,(select name from companies c where c.id=p.company) as company_name
                         from present_sessions p order by p.id desc limit 40""").fetchall()
    if not rows:
        return ui.section("一端控多端演示", ui.hint("还没有企业用过一端控多端演示。"))
    lines = "".join(
        f'<p><b>{_esc(r["company_name"] or ("#" + str(r["company"])))}</b> · {_esc(r["title"])} · '
        f'{_esc(r["code"])} · {_esc("进行中" if is_open(r) else "已结束")} · '
        f'{_esc("免费" if int(r["charged"]) == 0 else "扣 " + str(int(r["charged"])) + " 积分")} · '
        f'{_esc("客户")} {int(r["clients"])} · {_esc(stamp(r["created"]))} UTC</p>' for r in rows)
    return ui.section("一端控多端演示", ui.hint("实时演示的同步码、收费与客户进入次数。") + lines)
