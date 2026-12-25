// The original 1920x1080 background is rendered once at build time.
const landscape = (() => {
  const canvas = document.createElement('canvas'), w = canvas.width = 1920, h = canvas.height = 1080;
  const g = canvas.getContext('2d'), sea = 721;
  // Retain the original generator for browsers that cannot load the local background.
  function generateBackground(){
    let seed = 901;
    const rand = () => ((seed = Math.imul(seed, 1664525) + 1013904223 >>> 0) / 4294967296);
    const table = Float32Array.from({length:65536}, () => rand() - .5);
    function noise(x,y) {
      const a=Math.floor(x), b=Math.floor(y), i=a+b*311;
      x-=a; y-=b;
      return ((1-x)*table[i&65535]+x*table[(i+1)&65535])*(1-y)
        + ((1-x)*table[(i+311)&65535]+x*table[(i+312)&65535])*y;
    }
    function mist(x,y) {
      return noise(x,y)+.53*noise(2*x,2*y)+.3*noise(x*4,y*4)+.15*noise(x*8,y*8)+.08*noise(x*16,y*16);
    }
    function path(color, ...xy) {
      g.fillStyle=color;g.beginPath();
      for(let i=0;i<xy.length;i+=2)g.lineTo(xy[i],xy[i+1]);
      g.fill();
    }
    const sky=g.createLinearGradient(0,0,0,sea);
    ['#03152c','#0a4364','#1a94a9','#8be6dc','#ffeacd'].forEach((c,i)=>sky.addColorStop(i/4,c));
    g.fillStyle=sky;g.fillRect(0,0,w,h);
    const glow=g.createRadialGradient(1190,275,52,1190,275,610);
    glow.addColorStop(0,'#c3ffec99');glow.addColorStop(.35,'#8dfff337');glow.addColorStop(1,'#7effea00');
    g.fillStyle=glow;g.fillRect(0,0,w,sea);
    for(let i=0;i<1800;i++){
      const x=rand()*w,y=rand()*460;
      g.fillStyle='rgba(218,255,255,'+rand()*(1-y/480)+')';g.fillRect(x,y,rand()*3,rand()*2);
    }
    g.fillStyle='#ebfff3';g.beginPath();g.arc(1190,275,82,0,7);g.fill();
    const skyData=g.getImageData(0,0,w,sea), pixels=skyData.data;
    for(let y=0;y<sea;y++)for(let x=0;x<w;x++){
      const i=(y*w+x)*4;
      const fog=Math.max(0,mist(x/520+5,y/72+x/1840+noise(x/200,y/100)*.35)-.07);
      const light=rand()*5+fog*(30+90*y/sea);
      pixels[i]+=light;pixels[i+1]+=light*.92;pixels[i+2]+=light*.87;
    }
    g.putImageData(skyData,0,0);
    // Mountain profiles and ridged, side-lit rock faces.
    function mountain(points, distance) {
      let j=0;
      const buffer=g.getImageData(0,0,w,sea), data=buffer.data;
      for(let x=0;x<w;x++) {
        if(x>points[j+2])j+=2;
        const edge=points[j+1]+(points[j+3]-points[j+1])*(x-points[j])/(points[j+2]-points[j]);
        const top=Math.floor(edge+mist(x/80,17+distance)*66+mist(x/14,2)*14);
        for(let y=top;y<sea;y++){
          const i=(y*w+x)*4,depth=(y-top)/(sea-top);
          const slope=(x-1040)/960;
          const rx=x+((y-top)*.09-(y-edge)*.08)-y*(slope+.3*noise(x/450,y/500));
          const f=mist(rx/82,y/165+distance), d=mist(rx/20,y/39);
          const rock=mist(x/6,y/8)*.18+d*.44+f;
          const snow=Math.max(0,Math.min(1,(420-y+rock*202+100*distance)*.016));
          const sun=Math.min(1,Math.max(.07,.5+rock*1.45+Math.sin(rx/102)*.25));
          const tint=snow*(1-depth)*sun;
          const air=Math.min(1,depth*depth*.7+distance*.5);
          const grain=rand()*7;
          data[i]=5+air*65+sun*6+tint*202+grain;
          data[i+1]=31+air*128+sun*30+tint*172+grain;
          data[i+2]=53+air*115+sun*40+tint*145+grain;
        }
      }
      g.putImageData(buffer,0,0);
    }
    mountain([0,280,390,410,600,331,880,470,1010,364,1180,451,1320,390,1600,325,1920,420],1);
    mountain([0,317,160,360,360,201,450,309,519,287,742,450,780,421,1080,615,1290,554,1510,375,1620,414,1780,267,1920,381],0);
    function pine(x,y,size,color) {
      g.fillStyle=color;g.fillRect(x-size*.009,y-size,size*.018,size);
      for(let k=0;k<13;k++){
        const a=k/13,r=(.025+a*.16)*size*(.55+rand()*.45),t=y-size+size*a*.88;
        path(color,x,t-size*.07,x-r,t+size*.15,x-r*.38,t+size*.13,x-r*.7,t+size*.18,x,t+size*.146,x+r,t+size*.17,x+r*.5,t+size*.1,x+r*.8,t+size*.11);
      }
    }
    for(let l=0;l<4;l++){
      const color=['#19617b','#0c425e','#072b43','#04192b'][l];
      for(let x=0;x<w;x++){
        const y=Math.round(677+55*l-Math.abs(x-1090)*(.17+l*.048)+mist(x/380,l)*70);
        if(y>=sea)continue;
        g.fillStyle=color;g.fillRect(x,y,1,sea-y+1);
        if(rand()<.51)pine(x,y+4,(7+rand()*17)*(1+l*.45),color);
      }
      const haze=g.createLinearGradient(0,610,0,sea);
      haze.addColorStop(0,'#76faee00');haze.addColorStop(1,'rgba(98,223,226,'+(.45-l*.09)+')');
      g.fillStyle=haze;g.fillRect(0,610,w,sea-610);
    }
    function bank(x0,x1,y,size,color) {
      const sign=Math.sign(x1-x0);
      for(let k=0;k<Math.abs(x1-x0);k++){
        const x=x0+k*sign, a=1-k/Math.abs(x1-x0);
        const t=(a*.8+.2)*size*(.7+noise(x/160,36)*.6);
        g.fillStyle=color;g.fillRect(x,y-t*.38,1,t*.38+rand()*4);
        if(rand()<.15)pine(x,y-t*.2,t*(.15+rand()*.85),color);
      }
    }
    bank(1920,1440,sea,210,'#041827');bank(0,716,sea,330,'#031827');
    bank(0,412,sea,440,'#020e1c');
    for(const [x,y] of [[40,555],[145,396],[242,295],[1855,337],[1786,267]])pine(x,sea,y,'#020f1d');
    const lake=g.getImageData(0,0,w,h),p=lake.data;
    for(let y=sea;y<h;y++){
      const a=(y-sea)/(h-sea),dark=1-a*.66;
      for(let x=0;x<w;x++){
        const i=(y*w+x)*4, ripple=mist(x/74,y/3)*(.2+a);
        const yy=Math.min(sea-1,Math.max(0,Math.floor(sea-(y-sea)*1.34+ripple*75)));
        const pos=(yy*w+x)*4;
        const glint=Math.max(0,1-Math.abs(x-1190+ripple*95)/(12+90*a));
        const shine=glint*glint*(70+rand()*60)+14*ripple;
        p[i]=p[pos]*.62*dark+shine;
        p[i+1]=(p[pos+1]*.9+14)*dark+shine;
        p[i+2]=(p[pos+2]*.88+18)*dark+shine;
      }
    }
    g.putImageData(lake,0,0);
  }

  function render(ctx,time) {
    const W=ctx.canvas.width,H=ctx.canvas.height;
    ctx.save();ctx.scale(W/w,H/h);
    const z=1.015+.09*(time/30);
    ctx.translate(-w*(z-1)*.52,-h*(z-1)*.58);ctx.scale(z,z);
    ctx.drawImage(canvas,0,0);
    if(W>450)for(let y=sea+2;y<h;y+=3){
      ctx.drawImage(canvas,0,y,w,3,Math.sin(y*13+time*1.8)*(y-sea)*.018,y,w,3);
    }
    ctx.fillStyle='#021122';ctx.strokeStyle='#021122';ctx.lineWidth=3;
    for(let i=0;i<7;i++){
      const x=770+time*9+i*42,y=239-Math.sin(i*.55)*58+i*5+Math.cos(time+i)*5;
      const dy=7*Math.sin(time*3+i);
      ctx.beginPath();ctx.moveTo(x-13,y+dy);ctx.quadraticCurveTo(x-4,y-3,x,y+4);ctx.quadraticCurveTo(x+3,y-2,x+13,y+dy-2);ctx.stroke();
    }
    const x=841+time*8,y=836+Math.sin(time*2)*1.6;
    ctx.translate(x,y);
    for(let i=0;i<2;i++){
      ctx.fillStyle='#020e19';ctx.beginPath();ctx.moveTo(-109,-13);ctx.quadraticCurveTo(0,4,109,-13);
      ctx.lineTo(78,8);ctx.lineTo(-84,8);ctx.fill();
      ctx.beginPath();ctx.arc(0,-51,9,0,7);ctx.fill();
      ctx.fillStyle='#ef7a30';ctx.beginPath();ctx.roundRect(-15,-44,31,40,[12,12,4,4]);ctx.fill();
      ctx.strokeStyle='#041727';ctx.lineWidth=5;ctx.beginPath();ctx.moveTo(-48,-49);ctx.lineTo(38,11);ctx.stroke();
      ctx.translate(0,17);ctx.scale(1,-.92);ctx.globalAlpha=.33;
    }
    ctx.restore();
  }
  render.ready=new Promise(resolve=>{
    const image=new Image();
    image.onload=()=>{g.drawImage(image,0,0);resolve();};
    image.onerror=()=>{generateBackground();resolve();};
    image.src='/static/landscape.webp?v=1.3.4';
  });
  return render;
})();
