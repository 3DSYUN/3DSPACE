"""Validate the bounded floor-plan geometry before it becomes shared template data."""
from math import hypot, isfinite

EPS = 1e-7
GRILLE_FINISHES = (None,"glow","white","oak","walnut","black","alu","champagne","graphite")


def structure_changed(before, after):
    def structure(cfg):
        return (cfg.get("architecture"),
                {p for p in cfg.get("removedParts",[]) if p.startswith(("A1-","A2-","A3-"))})
    return structure(before)!=structure(after)


def point(value):
    if (not isinstance(value, list) or len(value) != 2 or
            not all(type(v) in (float, int) and -1000 <= v <= 1000 and isfinite(v) for v in value)):
        raise ValueError("坐标应为 ±1000 米以内的两个有限数值。")
    return tuple(value)


def cross(a, b, p):
    return (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])


def on(a, b, p):
    return (abs(cross(a,b,p)) <= EPS*max(1,hypot(b[0]-a[0],b[1]-a[1])) and
            all(min(a[i],b[i])-EPS <= p[i] <= max(a[i],b[i])+EPS for i in (0,1)))


def crossing(a,b,c,d):
    return ((cross(a,b,c)>0) != (cross(a,b,d)>0) and
            (cross(c,d,a)>0) != (cross(c,d,b)>0))


def overlaps(a,b,c,d):
    if abs(cross(a,b,c))>EPS or abs(cross(a,b,d))>EPS:
        return False
    axis = int(abs(b[1]-a[1]) > abs(b[0]-a[0]))
    x,y=sorted((a[axis],b[axis]))
    u,v=sorted((c[axis],d[axis]))
    return min(y,v)-max(x,u)>EPS


def inside(point, edges):
    x,y=point
    result=False
    for a,b in edges:
        if on(a,b,point):
            return False
        if (a[1]>y)!=(b[1]>y) and x < a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1]):
            result=not result
    return result


def validate(plan):
    if not isinstance(plan,dict) or not isinstance(plan.get("rooms"),list) or not 1<=len(plan["rooms"])<=32:
        raise ValueError("建筑需要 1–32 个展厅。")
    doors=plan.get("doors")
    if not isinstance(doors,list) or len(doors)>256:
        raise ValueError("门列表无效或超过 256 扇。")
    walls=[]
    outlines=[]
    adjacent_rooms=[set() for _ in plan["rooms"]]
    for room in plan["rooms"]:
        pts=room.get("points") if isinstance(room,dict) else None
        if not isinstance(pts,list) or not 3<=len(pts)<=128 or len(walls)+len(pts)>2048:
            raise ValueError("每个展厅需要 3–128 个顶点，墙段总数不能超过 2048。")
        pts=list(map(point,pts))
        if "basePoints" in room or "corners" in room:
            base=room.get("basePoints")
            corners=room.get("corners")
            if not isinstance(base,list) or not 3<=len(base)<=128 or not isinstance(corners,list) or not 1<=len(corners)<=len(base):
                raise ValueError("圆弧编辑数据不完整。")
            for p in base:
                point(p)
            indices=set()
            for c in corners:
                if (not isinstance(c,dict) or type(c.get("i")) is not int or not 0<=c["i"]<len(base)
                    or c["i"] in indices or c.get("side") not in ("in","out")
                    or type(c.get("radius")) not in (int,float) or not .05<=c["radius"]<=100):
                    raise ValueError("圆弧方向、半径或顶点无效。")
                indices.add(c["i"])
        edges=list(zip(pts,pts[1:]+pts[:1]))
        area=sum(a[0]*b[1]-b[0]*a[1] for a,b in edges)
        if len(set(pts))!=len(pts) or abs(area)<EPS:
            raise ValueError("展厅轮廓有重复顶点或没有面积。")
        for i,(a,b) in enumerate(edges):
            for j,(c,d) in enumerate(edges[:i]):
                adjacent=j==i-1 or (j==0 and i==len(edges)-1)
                if (overlaps(a,b,c,d) or (not adjacent and
                    (crossing(a,b,c,d) or on(a,b,c) or on(a,b,d) or on(c,d,a) or on(c,d,b)))):
                    raise ValueError("展厅轮廓不能交叉或折回。")
        for index,(other,signed) in enumerate(outlines):
            if any(inside(p,other) for p in pts) or any(inside(c,edges) for c,d in other):
                raise ValueError("展厅内部不能重叠；相邻展厅可以共用墙段。")
            for a,b in edges:
                for c,d in other:
                    same_side=(area*signed*((b[0]-a[0])*(d[0]-c[0])+(b[1]-a[1])*(d[1]-c[1]))>0)
                    if ((cross(a,b,c)*cross(a,b,d)<-EPS and cross(c,d,a)*cross(c,d,b)<-EPS)
                            or (same_side and overlaps(a,b,c,d))):
                        raise ValueError("展厅内部不能重叠；相邻展厅可以共用墙段。")
                    if overlaps(a,b,c,d):
                        adjacent_rooms[index].add(len(outlines))
                        adjacent_rooms[len(outlines)].add(index)
        outlines.append((edges,area))
        walls.extend(edges)
    seen={0}
    todo=[0]
    while todo:
        new=adjacent_rooms[todo.pop()]-seen
        todo.extend(new)
        seen.update(new)
    if len(seen)!=len(outlines):
        raise ValueError("每个新增展厅必须与其他展厅共用墙段。")
    gaps=[]
    for door in doors:
        if not isinstance(door,dict):
            raise ValueError("门洞格式无效。")
        a,b=point(door.get("a")),point(door.get("b"))
        if hypot(a[0]-b[0],a[1]-b[1])<.9-1e-6 or not any(on(c,d,a) and on(c,d,b) for c,d in walls):
            raise ValueError("门洞必须位于同一墙段上，净宽至少 0.9 米。")
        if any(overlaps(a,b,c,d) for c,d in gaps):
            raise ValueError("门洞不能重叠。")
        gaps.append((a,b))
    grilles=plan.get("grilles",[])
    if not isinstance(grilles,list) or len(grilles)>64:
        raise ValueError("每套模板最多 64 个格栅隔断。")
    for g in grilles:
        if not isinstance(g,dict) or type(g.get("height")) not in (int,float) or not .3<=g["height"]<=4.2:
            raise ValueError("格栅高度须为 0.3–4.2 米。")
        if g.get("finish",None) not in GRILLE_FINISHES:
            raise ValueError("格栅材质无效。")
        a,b=point(g.get("a")),point(g.get("b"))
        if not .3-1e-6<=hypot(a[0]-b[0],a[1]-b[1])<=20+1e-6:
            raise ValueError("格栅长度须为 0.3–20 米。")
        if not any(inside(a,edges) and inside(b,edges) and not any(
                crossing(a,b,c,d) or on(a,b,c) or on(a,b,d) for c,d in edges)
                for edges,_ in outlines):
            raise ValueError("独立格栅须完整放在房间内部，不能穿墙。")
