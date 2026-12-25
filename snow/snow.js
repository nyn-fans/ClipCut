(()=>{
  'use strict';
  try {
    const motion=matchMedia('(prefers-reduced-motion: reduce)');
    const layer=document.createElement('canvas');
    layer.setAttribute('aria-hidden','true');
    layer.style.cssText='position:fixed;top:0;left:0;width:100vw;height:100vh;pointer-events:none;z-index:9998';
    const ctx=layer.getContext('2d');
    if(!ctx)return;
    const turn=Math.PI/3;
    // Cache the glow and fine branches once, outside the animation loop.
    function crystal(kind){
      const tile=document.createElement('canvas');
      tile.width=tile.height=128;
      const pen=tile.getContext('2d');
      pen.translate(64,64);
      pen.lineCap=pen.lineJoin='round';
      pen.strokeStyle=kind===1?'#cef4ff':'#f4fcff';
      pen.shadowColor='#8ddfff';
      pen.shadowBlur=7;
      pen.lineWidth=kind===2?3.8:4.4;
      pen.beginPath();
      for(let i=0;i<6;i++){
        pen.moveTo(0,0);pen.lineTo(0,-49);
        for(const side of [-1,1]){
          pen.moveTo(0,-25);pen.lineTo(side*13,-37);
          pen.moveTo(0,-36);pen.lineTo(side*7,-43);
          if(kind!==0){
            pen.moveTo(0,-15);pen.lineTo(side*12,-24);
          }
          if(kind===2){
            pen.moveTo(side*8,-32);pen.lineTo(side*15,-32);
          }
        }
        pen.moveTo(0,-12);pen.lineTo(12*Math.sin(turn),-6);
        pen.rotate(turn);
      }
      pen.stroke();
      pen.shadowBlur=0;
      pen.lineWidth=1.5;
      pen.strokeStyle='#fff';
      pen.stroke();
      return tile;
    }
    const tiles=[0,1,2].map(crystal);
    let w=0,h=0,frame,last,time=0;
    const flakes=[];
    function resize(){
      const width=layer.clientWidth,height=layer.clientHeight;
      if(!width||!height)return;
      // Keep the same backing store and particles during browser toolbar motion.
      if(w && Math.abs(width-w)<=20 &&
         (matchMedia('(pointer: coarse)').matches || Math.abs(height-h)<=160))return;
      for(const f of flakes){
        f.x*=width/w;
        f.y*=height/h;
      }
      w=width;h=height;
      const scale=Math.min(devicePixelRatio||1,2);
      layer.width=Math.round(w*scale);
      layer.height=Math.round(h*scale);
      ctx.setTransform(scale,0,0,scale,0,0);
      const count=Math.min(65,Math.ceil(w*h/25500));
      while(flakes.length<count){
        const depth=Math.random();
        // Each branch ends 49 units from the centre of a 128-unit sprite.
        flakes.push({x:Math.random()*w,y:Math.random()*h,size:(4+6*depth)*128/49,
          alpha:.4+depth*.4,speed:10+depth*15,phase:Math.random()*6.28,
          angle:Math.random()*turn,spin:(Math.random()<.5?-1:1)*(.06+Math.random()*.14),
          tile:tiles[Math.floor(Math.random()*tiles.length)]});
      }
      flakes.length=count;
    }
    function draw(t){
      try {
        const dt=Math.min((t-last)/1000,0.05);
        last=t;time+=dt;
        ctx.clearRect(0,0,w,h);
        for(const f of flakes){
          f.y+=dt*f.speed;
          f.angle+=dt*f.spin;
          if(f.y>h+14){f.y=-14;f.x=Math.random()*w}
          const sway=8*Math.sin(time*.65+f.phase);
          ctx.save();
          ctx.globalAlpha=f.alpha;
          ctx.translate(f.x+sway,f.y);
          ctx.rotate(f.angle);
          ctx.drawImage(f.tile,-f.size/2,-f.size/2,f.size,f.size);
          ctx.restore();
        }
        frame=requestAnimationFrame(draw);
      } catch(e){layer.remove()}
    }
    function sync(){
      cancelAnimationFrame(frame);
      if(document.hidden||motion.matches){layer.remove();return}
      document.body.appendChild(layer);
      resize();
      last=performance.now();
      frame=requestAnimationFrame(draw);
    }
    window.addEventListener('resize',resize,{passive:true});
    document.addEventListener('visibilitychange',sync);
    motion.addEventListener('change',sync);
    sync();
  } catch(e){}
})();
