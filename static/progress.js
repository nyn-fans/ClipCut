'use strict';

// Only completed work can reach 100. Unmeasured waits ease towards the next milestone.
class StudioProgress {
  constructor(title, labels, signal) {
    this.signal=signal;
    this.value=this.target=this.limit=0;
    this.started=this.updated=this.last=performance.now();
    dialog(`<section class="job">
      <div class="jobBrand"><img src="/static/CLIPCUTLOGO-96.png?v=1.5.5" alt="">ClipCut</div>
      <h2></h2>
      <div class="percent" aria-hidden="true">%0</div>
      <div class="meter" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><div></div></div>
      <ol></ol>
      <button class="cancel">İptal</button></section>`);
    this.heading=content.querySelector('h2');
    this.heading.setAttribute('aria-live','polite');
    this.status(title);
    content.querySelector('.meter').setAttribute('aria-label',title);
    const list=content.querySelector('ol');
    for(const label of labels){
      const row=document.createElement('li'), mark=document.createElement('span');
      mark.setAttribute('aria-hidden','true');
      row.append(mark,String(label));list.append(row);
    }
    this.lines=content.querySelectorAll('li');
    this.number=content.querySelector('.percent');
    this.meter=content.querySelector('.meter');
    this.button=content.querySelector('.cancel');
    this.stage(0,0,15);
    const tick=now=>{
      const elapsed=Math.max(0,now-this.updated);
      const goal=this.target+(this.limit-this.target)*elapsed/(elapsed+5000);
      this.value+=Math.max(0,goal-this.value)*(1-Math.exp(-Math.max(0,now-this.last)/(this.finishing?54:120)));
      // Let short phases remain readable without delaying the request itself.
      this.showStep(Math.min(this.index,Math.floor(Math.max(0,now-this.started)/110)));
      this.last=now;
      this.paint(Math.floor(this.value));
      this.frame=requestAnimationFrame(tick);
    };
    this.frame=requestAnimationFrame(tick);
    signal.addEventListener('abort',()=>this.stop(),{once:true});
  }
  status(message){
    if(!this.signal.aborted)this.heading.textContent=message;
  }
  showStep(index){
    if(index!==this.visibleStep){
      this.visibleStep=index;
      this.lines.forEach((line,i)=>{
        line.className=i<index?'complete':i===index?'current':'';
        line.firstChild.textContent=i<index?'✓':i+1;
        if(i===index)line.setAttribute('aria-current','step');
        else line.removeAttribute('aria-current');
      });
    }
  }
  stage(index,target,limit){
    if(this.signal.aborted || index<this.index || target<this.target)return;
    this.index=index;
    if(index===0)this.showStep(0);
    this.target=target;
    this.limit=limit;
    this.updated=performance.now();
  }
  paint(value){
    if(this.shown===value)return;
    this.shown=value;
    this.number.textContent='%'+value;
    this.meter.setAttribute('aria-valuenow',value);
    this.meter.firstChild.style.width=value+'%';
  }
  async download(response,reset=()=>{}){
    const total=Number(response.headers.get('Content-Length'));
    if(!response.body || !window.TransformStream)return response.blob();
    let bytes=0;
    const stream=response.body.pipeThrough(new TransformStream({
      transform:(chunk,out)=>{
        reset();
        bytes+=chunk.byteLength;
        if(total>0)this.stage(0,18+17*Math.min(1,bytes/total),35);
        out.enqueue(chunk);
      }
    }));
    return new Response(stream,{headers:{'Content-Type':response.headers.get('Content-Type') || 'video/mp4'}}).blob();
  }
  encoding(fraction){
    if(!Number.isFinite(fraction))return;
    const f=clamp(fraction,0,1);
    this.stage(f>=.95?2:1,40+54*f,Math.min(96,44+54*f));
  }
  stop(){cancelAnimationFrame(this.frame);}
  async finish(message){
    this.signal.throwIfAborted();
    this.button.disabled=true;
    this.finishing=true;
    this.stage(2,99,99);
    const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
    await wait(Math.max(210,330-(performance.now()-this.started)));
    this.signal.throwIfAborted();
    this.stop();
    this.showStep(3);
    this.paint(100);
    if(message)this.status(message);
    await wait(message?450:140);
    this.signal.throwIfAborted();
  }
}
