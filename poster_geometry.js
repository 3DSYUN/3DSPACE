// RC5 D2 only. k is signed curvature (1/metre) at local z=0; positive bows the wings toward +Z.
// Returns whether geometry changed. The caller owns CAD refresh and the resize/delete lifecycle.
const v2BendPoster = (() => {
  const cache = new WeakMap();

  function deform(src, matrix, k, lines) {
    const inv = matrix.clone().invert(), toNormal = inv.clone().transpose(), fromNormal = matrix.clone().transpose();
    const pos = src.attributes.position, normal = src.attributes.normal, uv = src.attributes.uv;
    const vertices = [], positions = [], normals = [], uvs = [], geom = new xt();
    const arcStep = Math.min(.08 / Math.abs(k), Math.sqrt(.0032 / Math.abs(k)));
    const count = src.index?.count ?? pos.count, size = lines ? 2 : 3;
    const normalTransform = (n,m) => {
      const e=m.elements, {x,y,z}=n;
      return n.set(e[0]*x+e[4]*y+e[8]*z,e[1]*x+e[5]*y+e[9]*z,e[2]*x+e[6]*y+e[10]*z);
    };
    function vertex(i) {
      i = src.index ? src.index.getX(i) : i;
      return vertices[i] ||= {
        p: new T().fromBufferAttribute(pos,i).applyMatrix4(matrix),
        n: normal && normalTransform(new T().fromBufferAttribute(normal,i),toNormal),
        u: uv && new $().fromBufferAttribute(uv,i)
      };
    }
    function intersect(a,b,x) {
      if(a.p.x>b.p.x)return intersect(b,a,x);
      const t=(x-a.p.x)/(b.p.x-a.p.x), p=a.p.clone().lerp(b.p,t);
      p.x=x;
      return {p,n:a.n?.clone().lerp(b.n,t),u:a.u?.clone().lerp(b.u,t)};
    }
    function emit({p,n,u}) {
      const ang=k*p.x, s=Math.sin(ang), c=Math.cos(ang);
      const v=new T((ang ? p.x*(s/ang) : p.x)-p.z*s,p.y,2*Math.sin(ang/2)**2/k+p.z*c).applyMatrix4(inv);
      positions.push(v.x,v.y,v.z);
      if(n){
        // Inverse transpose of the cylindrical map in its local tangent basis.
        const nx=n.x/(1-k*p.z);
        const q=normalTransform(new T(c*nx-s*n.z,n.y,s*nx+c*n.z),fromNormal).normalize();
        normals.push(q.x,q.y,q.z);
      }
      if(u)uvs.push(u.x,u.y);
    }
    function triangulate(poly) {
      for(let j=2;j<poly.length;j++){emit(poly[0]);emit(poly[j-1]);emit(poly[j]);}
    }
    // Clip every triangle/edge to the same poster-space vertical planes, including
    // bevels and nested outlines. Original UV seams, winding and hard normals survive.
    const groups = src.groups.length && !lines ? src.groups : [{start:0,count}];
    for(const group of groups){
      const start=positions.length/3;
      for(let i=group.start;i<group.start+group.count;i+=size){
        let poly=Array.from({length:size},(_,j)=>vertex(i+j));
        const xs=poly.map(v=>v.p.x), lo=Math.min(...xs), hi=Math.max(...xs);
        if((hi-lo)/arcStep>2048)throw RangeError("Poster curvature exceeds tessellation budget");
        if(lines && lo!==hi && poly[0].p.x!==lo)poly.reverse();
        for(let j=Math.floor(lo/arcStep)+1;j*arcStep<hi;j++){
          const x=j*arcStep;
          if(lines){
            const cut=intersect(poly[0],poly[1],x);
            emit(poly[0]);emit(cut);poly[0]=cut;
          }else{
            const left=[],right=[];
            for(let a=poly.at(-1),b,i=0;i<poly.length;a=b,i++){
              b=poly[i];
              if((a.p.x<x&&b.p.x>x)||(a.p.x>x&&b.p.x<x)){
                const cut=intersect(a,b,x);left.push(cut);right.push(cut);
              }
              if(b.p.x<=x)left.push(b);
              if(b.p.x>=x)right.push(b);
            }
            triangulate(left);poly=right;
          }
        }
        if(lines)poly.forEach(emit);else triangulate(poly);
      }
      if(group.materialIndex!==undefined)geom.addGroup(start,positions.length/3-start,group.materialIndex);
    }
    geom.setAttribute("position",new rt(positions,3));
    if(normals.length)geom.setAttribute("normal",new rt(normals,3));
    if(uvs.length)geom.setAttribute("uv",new rt(uvs,2));
    // $c() reads these dimensions on image upload and fit changes.
    if(src.parameters)geom.parameters={...src.parameters};
    geom.userData={...src.userData};
    if(src.userData.outline){
      const outline=deform(src.userData.outline,matrix,k,false);
      geom.userData.outline=outline;
      geom.addEventListener("dispose",()=>outline.dispose());
    }
    geom.computeBoundingBox();geom.computeBoundingSphere();
    return geom;
  }
  return function v2BendPoster(o,bend) {
    if(o?.userData.code!=="D2")return false;
    const k=bend??0;
    if(!Number.isFinite(k))throw TypeError("Invalid poster curvature");
    let changed=false;
    function visit(node,parentMatrix){
      if(node.userData.code)return; // A parent part can contain separately selectable instances.
      if(node.matrixAutoUpdate)node.updateMatrix();
      const matrix=new Fe().multiplyMatrices(parentMatrix,node.matrix);
      if((node.isMesh||node.isLineSegments)&&node.geometry?.attributes.position){
        const old=cache.get(node), current=node.geometry;
        const source=old?.owned===current?old.source:current;
        if(!k || !old || current!==old.owned || k!==old.k || !matrix.equals(old.matrix)){
          if(k || old){
            node.geometry=k?deform(source,matrix,k,node.isLineSegments):source;
            if(k)cache.set(node,{source,owned:node.geometry,k,matrix});else cache.delete(node);
            old?.owned.dispose();changed=true;
          }
        }
      }
      for(const child of node.children)visit(child,matrix);
    }
    const identity=new Fe();
    for(const child of o.children)visit(child,identity);
    return changed;
  };
})();
