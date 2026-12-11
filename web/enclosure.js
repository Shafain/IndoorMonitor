// The base and lid use the original binary STL triangles in print coordinates.
(() => {
  const canvas = document.querySelector('#case-view');
  const story = document.querySelector('.hardware-story');
  const context = canvas.getContext('2d');
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  let pieces, frame, loading;

  async function loadMesh(name, color, place) {
    const response = await fetch('/case/' + name + '.stl');
    if (!response.ok) throw new Error('Model unavailable');
    const data = new DataView(await response.arrayBuffer());
    const count = data.getUint32(80, true);
    if (data.byteLength !== 84 + count * 50) throw new Error('Invalid mesh');
    const faces = [];
    for (let i = 0; i < count; i++) {
      const start = 84 + i * 50;
      const point = offset => [0,4,8].map(n => data.getFloat32(start + offset + n, true));
      faces.push({normal: point(0), vertices:[point(12), point(24), point(36)]});
    }
    return {faces, color, place};
  }

  function block(x,y,z,w,d,h,color,lift) {
    const corners = [[0,0,0],[w,0,0],[w,d,0],[0,d,0],[0,0,h],[w,0,h],[w,d,h],[0,d,h]];
    const sides = [
      [[0,0,1],[4,5,6,7]], [[1,0,0],[1,2,6,5]], [[-1,0,0],[0,4,7,3]],
      [[0,1,0],[3,7,6,2]], [[0,-1,0],[0,1,5,4]]
    ];
    return {color, faces:sides.map(([normal,ids])=>({normal,vertices:ids.map(i=>corners[i])})),
      place:p=>({x,y,z:z+p*lift})};
  }

  function draw() {
    frame = null;
    if (!pieces || !canvas.offsetWidth) return;
    const rect = story.getBoundingClientRect();
    const p = still.matches ? 1 : Math.max(0,Math.min(1,
      (100-rect.top)/Math.max(1,rect.height-innerHeight+140)));
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    if (canvas.width!==Math.round(w*ratio) || canvas.height!==Math.round(h*ratio)) {
      canvas.width=Math.round(w*ratio); canvas.height=Math.round(h*ratio);
    }
    context.setTransform(ratio,0,0,ratio,0,0);
    context.clearRect(0,0,w,h);
    const scale=Math.min(w*.9/220,h*.89/(211+100*p));
    const bottom = h/2 + (42+49*p)*scale;
    const triangles=[];
    for (const piece of pieces) {
      const pos=piece.place(p);
      const sign=pos.flip ? -1 : 1;
      for (const face of piece.faces) {
        const [nx,ny,nz]=face.normal;
        const toward=nx*.33-ny*sign*.64+nz*sign*.70;
        if(toward<=0) continue;
        const light=.56+.40*Math.max(0,-nx*.45-ny*sign*.35+nz*sign*.81);
        const color='rgb('+piece.color.map(v=>Math.round(v*light)).join(',')+')';
        let depth=0;
        const points=face.vertices.map(([a,b,c])=>{
          const x=a+pos.x-90,y=b*sign+pos.y-62.5,z=c*sign+pos.z;
          depth+=.33*x-.64*y+.70*z;
          return [w/2+(.89*x+.456*y)*scale,bottom+(.319*x-.623*y-.714*z)*scale];
        });
        triangles.push({points,depth:depth/points.length,color});
      }
    }
    triangles.sort((a,b)=>a.depth-b.depth);
    context.lineWidth=.45;
    for(const {points,color,depth} of triangles){
      context.beginPath();
      context.moveTo(...points[0]);
      for(let i=1;i<points.length;i++)context.lineTo(...points[i]);
      context.closePath(); context.fillStyle=color; context.fill();
      context.strokeStyle=color; context.stroke();
    }
  }
  function schedule(){if(!frame && canvas.offsetWidth)frame=requestAnimationFrame(draw);}
  async function show() {
    if (!pieces && !loading) {
      loading=true;
      try {
        const [base,lid]=await Promise.all([
          loadMesh('base',[161,171,165],()=>({x:0,y:0,z:0})),
          loadMesh('lid',[208,215,199],p=>({x:0,y:125,z:100+135*p,flip:true}))
        ]);
        pieces=[base,lid,
          block(22,69,8,68,48,3,[43,139,152],98),
          block(26,76,11,14,13,10,[199,202,191],98),
          block(48,84,11,28,9,4,[39,47,51],98),
          block(115,62,22,22,18,3,[69,113,152],112),
          block(120,65,25,12,12,6,[212,196,150],112),
          block(106,13,76,31,29,3,[56,89,121],90),
          block(109,16,79,25,21,1,[75,139,156],90),
          block(108,15,84,27,23,1.5,[171,202,203],108)];
        document.querySelector('#case-message').hidden=true;
      } catch {
        document.querySelector('#case-message').textContent='Case model unavailable. Reopen Hardware to retry.';
      } finally { loading=false; }
    }
    schedule();
  }
  document.querySelector('[data-page="hardware"]').addEventListener('click',show);
  window.addEventListener('scroll',schedule,{passive:true});
  new ResizeObserver(schedule).observe(canvas);
  still.addEventListener('change',schedule);
})();
