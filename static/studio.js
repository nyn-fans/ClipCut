'use strict';
const $=id=>document.getElementById(id);
const paths={
  play:'M6 3.8Q6 2 7.8 3L21 11Q22 12 21 13L7.8 21Q6 22 6 20Z',
  pause:'M5 4h5v16H5zM14 4h5v16h-5z',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4.5 2.6Q12 12.5 12 14m0 3h.01',
  upload:'M12 16V3m-5 5 5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  link:'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2m3 6a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  paste:'M9 5H6Q4 5 4 7v12q0 2 2 2h12q2 0 2-2V7q0-2-2-2h-3M9 3h6v5H9z',
  clear:'M6 6l12 12M6 18 18 6',arrow:'M4 12h16m-7-7 7 7-7 7',
  film:'M3 4h18v16H3zM8 4v16m8-16v16M3 9h5m8 0h5M3 15h5m8 0h5',
  volume:'M3 9h4l5-4v14l-5-4H3zM16 8q4 4 0 8m3-11q7 7 0 14',
  mute:'M3 9h4l5-4v14l-5-4H3zM16 9l6 6m0-6-6 6',
  expand:'M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5',
  settings:'M3 6h3m4 0h11M3 18h5m4 0h9M3 12h11m4 0h3M10 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  reset:'M3 4v6h6m-6 0a9 9 0 1 1 2 8',
  crown:'M2 5l5 4 5-7 5 7 5-4-2 12H4zM4 21h16',
  clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  monitor:'M4 4h16q2 0 2 2v10q0 1-2 1H4q-2 0-2-1V6q0-2 2-2M12 17v4m-4 0h8',
  down:'M6 9l6 6 6-6'
};
function icon(name){
  const fill=['play','pause'].includes(name);
  return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="'+(fill?'currentColor':'none')+'" stroke="currentColor" stroke-width="'+(fill?0:1.8)+'" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[name]+'"/></svg>';
}
document.querySelectorAll('[data-icon]').forEach(el=>el.outerHTML=icon(el.dataset.icon));
const clamp=(x,a,b)=>Math.max(a,Math.min(x,b));
const pad=n=>String(n).padStart(2,'0');
const clock=t=>[Math.floor(t/3600),Math.floor(t/60)%60,Math.floor(t)%60].map(pad).join(':');
const tick=t=>clock(t).slice(t>=3600?0:3);
const frameContext=$('art').getContext('2d');
const modal=$('modal'), content=$('modalContent');
const ratios=[16/9,9/16,1,4/5], qualities=[144,240,360,480,720,1080,1440,2160];
let platform='YouTube',source={sample:true,duration:30,title:'Örnek klip'},media=null;
let start=5,end=25,position=10,ratio=0,playing=false,speed=1,muted=false;
let controller,toastTimer,resultURL,raf,lastTime;
let preview = null;
function toast(msg){
  $('toast').textContent=msg;$('toast').hidden=false;
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,6000);
}
function dialog(html){
  content.innerHTML=html;
  if(!modal.open)modal.showModal();
}
function steps(title,items,active){
  dialog('<h2></h2><div class="bar"></div><button class="cancel">İptal</button>');
  content.querySelector('h2').textContent=title;
  const bar=content.querySelector('.bar');
  items.forEach((label,i)=>{
    const row=document.createElement('div');
    row.className='step '+(i<active?'done':i===active?'active':'');
    row.append(document.createElement('i'),String(label));
    bar.before(row);
  });
}
function dismiss(){
  controller?.abort();controller=null;modal.close();
}
function clearDownload(){
  $('lastClip')?.remove();
  if(resultURL){URL.revokeObjectURL(resultURL);resultURL=null;}
}
content.onclick=e=>{if(e.target.closest('.cancel,.close'))dismiss()};
modal.oncancel=e=>{e.preventDefault();dismiss();};
async function task(action,title,labels){
  if(controller)return;
  pause();$('toast').hidden=true;
  const job=controller=new AbortController();
  try {
    if(title)job.progress=new StudioProgress(title,labels,job.signal);
    const keep=await action(job.signal,job.progress);
    if(!keep && !job.signal.aborted)modal.close();
  }catch(err){
    if(!job.signal.aborted){
      modal.close();
      console.error('ClipCut',title||'Dosya aç',err);
      const message=err instanceof StudioError ? err.message :
        err instanceof SyntaxError ? 'Medya servisi geçersiz bir yanıt döndürdü.' :
        err?.name==='TimeoutError' ? 'Medya bağlantısı zaman aşımına uğradı.' :
        err instanceof TypeError ? 'Medya verisi alınamadı. Ağ bağlantısını ve kaynak adresini kontrol edin.' :
        'Medya işlenemedi. Dosya biçimini ve cihaz belleğini kontrol edin.';
      toast(message);
    }
  }finally{job.progress?.stop();if(controller===job)controller=null;}
}
$('help').onclick=()=>{
  pause();
  dialog('<h2>Nasıl kullanılır?</h2><p><strong>1. Video seçin</strong><br>Düzenleme izniniz olan herkese açık bir videonun bağlantısını yapıştırın veya cihazınızdan bir dosya açın.</p><p><strong>2. Önizleyin</strong><br>Oynat düğmesiyle videoyu izleyin. Başlangıcı, bitişi, en boy oranını ve çözünürlüğü ayarlayın.</p><p><strong>3. Klibi kaydedin</strong><br>Klibi Oluştur ve İndir düğmesine basın. Klip hazır olduğunda seçtiğiniz formatta kaydet seçeneğini kullanın.</p>'+
    '<button class="primary close">Anladım</button>');
};

function setRangeUI(){
  const pending=!source.duration;
  $('durationHint').hidden=!pending;
  $('selection').hidden=$('head').hidden=pending;
  for(const id of ['start','end','reset','export'])$(id).disabled=pending;
  $('start').value=clock(start);$('end').value=clock(end);
  $('duration').value=clock(end-start);
  if(pending)return;
  $('selection').style.left=start/source.duration*100+'%';
  $('selection').style.right=(1-end/source.duration)*100+'%';
  $('left').title='Başlangıç '+clock(start);$('right').title='Bitiş '+clock(end);
}
function positionUI(){
  $('head').setAttribute('aria-valuemax',String(source.duration||0));
  $('head').setAttribute('aria-valuenow',String(position));
  $('head').setAttribute('aria-valuetext',clock(position));
  $('strip').classList.toggle('running',playing && !drag);
  $('head').style.left=position/(source.duration||1)*100+'%';$('now').textContent=clock(position);
}
let manualRatio=false;
function nativeRatio(w,h){
  if(!(w>0 && h>0))return 0;
  // Allow the rounding used for even encoder dimensions (e.g. 854 x 480).
  return Math.max(0,ratios.findIndex(r=>r && Math.abs(w/h/r-1)<=.005));
}
function dimensions(w,h){
  if(!(w>0 && h>0))return;
  source.width=w;source.height=h;
  if(!manualRatio)ratio=nativeRatio(w,h);
  crop();
}
function targetAspect(w,h){
  const selected=ratios[ratio];
  return !manualRatio && w && h && Math.abs(w/h/selected-1)<=.005 ? null : selected;
}
function layout(){
  const video=media?.video;
  return MediaTools.geometry(video?.videoWidth||1920,video?.videoHeight||1080,targetAspect(video?.videoWidth,video?.videoHeight),+$('quality').value||2160);
}
function crop(){
  Array.from($('ratios').children).forEach((el,i)=>el.setAttribute('aria-pressed',String(i===ratio)));
  const rect=$('stage').getBoundingClientRect();
  const w=media?.video.videoWidth || source.width || $('poster').naturalWidth || 1920;
  const h=media?.video.videoHeight || source.height || $('poster').naturalHeight || 1080;
  const scale=Math.min(rect.width/w,rect.height/h);
  const aspect=targetAspect(w,h) || w/h;
  const width=Math.min(w,h*aspect)*scale,height=width/aspect;
  $('crop').hidden=audioFormat($('format').value)||Math.abs(w/h-aspect)<.005;
  Object.assign($('crop').style,{left:(rect.width-width)/2+'px',top:(rect.height-height)/2+'px',width:width+'px',height:height+'px'});
}
new ResizeObserver(crop).observe($('stage'));
$('poster').onload=crop;
Array.from($('ratios').children).forEach((el,i)=>el.onclick=()=>{manualRatio=true;ratio=i;crop()});
function qualityOptions(){
  const values=source.heights ?? (source.url ? [] : qualities.filter(n=>n<=$('art').height));
  const heights=[...new Set(values.map(Number).filter(n=>Number.isSafeInteger(n)&&n>0))].sort((a,b)=>a-b);
  if(!heights.length)heights.push(0); // Single source with unknown dimensions.
  const chosen=heights.at(-1);
  $('quality').replaceChildren(...heights.map(n=>new Option(n===0?'Kaynak':n===2160?'4K (2160p)':n+'p'+({1440:'  QHD',1080:'  Full HD',720:'  HD'}[n]||''),n,false,n===chosen)));
}
function isReady(){
  return source.sample || (media && (!source.url ||
    (media.height===+$('quality').value && start>=media.from && end<=media.to)));
}
function showSource(){
  $('label').lastElementChild.textContent=source.title;
  $('art').hidden=!source.sample;
  $('poster').hidden=!source.url||!!media;
  $('movie').hidden=!media;
  $('total').textContent=clock(source.duration);
  setRangeUI();seek(position);crop();ticks();
}
function dispose(){
  if(media){
    media.video.pause();media.video.removeAttribute('src');media.video.load();
    URL.revokeObjectURL(media.address);media=null;
  }
}
function attach(item,from,to){
  dispose();
  media={...item,from,to,height:+$('quality').value};
  const v=media.video;
  dimensions(v.videoWidth,v.videoHeight);
  v.id='movie';v.muted=muted;v.playbackRate=speed;
  $('movie').replaceWith(v);
  v.onended=()=>{if(playing){pause();position=Math.min(end,media.from+v.currentTime);positionUI();}};
}
let photo=null;
function leavePhoto(){
  if(photo)URL.revokeObjectURL(photo.href);
  photo=null;
  $('photoPreview').removeAttribute('src');
  $('photoPanel').hidden=true;
  document.querySelector('.studio').hidden=false;
}
async function showPhoto(info,signal){
  clearDownload();
  const types={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'};
  for(const item of info.images){
    if(!item.url.startsWith('https://i.pinimg.com/originals/'))continue;
    for(const url of [item.url,item.fallback]){
      if(!url)continue;
      let href;
      try{
        signal.throwIfAborted();
        const res=await fetch(url,{signal,credentials:'omit',referrerPolicy:'no-referrer'});
        if(!res.ok)continue;
        const blob=await res.blob(),ext=types[blob.type.split(';')[0]];
        if(!ext)continue;
        const img=new Image();
        img.src=href=URL.createObjectURL(blob);
        await img.decode();
        signal.throwIfAborted();
        leavePhoto();
        photo={href,ext};
        $('photoPreview').src=href;
        $('photoDetails').textContent=img.naturalWidth+' × '+img.naturalHeight+' px · '+ext.toUpperCase();
        document.querySelector('.studio').hidden=true;
        $('photoPanel').hidden=false;
        return;
      }catch(error){
        if(href)URL.revokeObjectURL(href);
        signal.throwIfAborted();
      }
    }
  }
  throw new StudioError('Pinterest görseli yüklenemedi. Herkese açık bir pin deneyin.');
}
$('photoSave').onclick=()=>Account.allowed()&&task(async signal=>{
  const item=photo,ticket=await Account.begin();
  let success=false;
  try{
    signal.throwIfAborted();
    const link=document.createElement('a');
    link.href=item.href;link.download='ClipCut.'+item.ext;
    document.body.append(link);link.click();link.remove();success=true;
  }finally{
    await Account.finish(ticket,success,{platform:'Pinterest',format:item.ext.toUpperCase()});
  }
});

function begin(info,item){
  clearDownload();
  leavePhoto();
  MediaTools.prewarm();
  $('format').value='mp4';formatUI();
  clearPreview();
  dispose();source={...info,durationLimit:info.duration};position=start=0;end=info.duration || 0;
  manualRatio=false;ratio=nativeRatio(info.width,info.height);
  $('poster').removeAttribute('src');
  if(info.thumbnail)$('poster').src=info.thumbnail;
  qualityOptions();
  if(item)attach(item,0,info.duration);
  showSource();
}
function ticks(){
  if(!source.duration){$('ticks').replaceChildren();return;}
  const count=$('strip').clientWidth<480?3:6;
  $('ticks').innerHTML=Array.from({length:count+1},(_,i)=>'<span>'+tick(i===count?source.duration:Math.round(source.duration*i/count))+'</span>').join('<i></i><i></i><i></i>');
}
new ResizeObserver(ticks).observe($('strip'));
$('head').onkeydown=e=>{
  const jumps={ArrowLeft:position-1,ArrowRight:position+1,Home:0,End:source.duration};
  if(!Object.hasOwn(jumps,e.key))return;
  e.preventDefault();e.stopPropagation();seek(jumps[e.key]);
};

function seek(time){
  position=clamp(time,0,source.duration);
  preview?.seek(position);
  if(source.sample)landscape(frameContext,position);
  else if(media){
    const outside=position<media.from||position>media.to;
    media.video.hidden=outside;
    $('poster').hidden=!outside;
    media.video.currentTime=clamp(position-media.from,0,Math.min(media.video.duration,media.to-media.from));
  }
  positionUI();
}
function previewState(active, loading=false){
  playing=active;
  $('stage').setAttribute('aria-busy',String(loading));
  $('play').innerHTML=icon(active?'pause':'play');
  $('play').setAttribute('aria-label',active?'Önizlemeyi duraklat':'Önizlemeyi oynat');
  $('center').hidden=!loading && (active || !!$('remote').querySelector('iframe'));
  $('center').setAttribute('aria-label',loading?'Önizlemeyi iptal et':'Önizlemeyi oynat');
}
function clearPreview(){
  preview?.destroy();
  preview=null;
  $('speed').disabled=false;
  $('speed').textContent=speed+'×';
  previewState(false);
}
function youtubeLink(){
  return source.url?.startsWith('https://www.youtube.com/watch?');
}
function playLink(cueOnly=false){
  const youtube=youtubeLink();
  if(youtube){
    if(!cueOnly && (position<start || position>=end-.02))seek(start);
  }else if(source.duration && position>=source.duration-.02)seek(0);
  preview ??= new LinkPreview($('remote'),source.url,{
    state:previewState,
    dimensions(w,h){
      if(!source.width || !source.height)dimensions(w,h);
    },
    duration(seconds,loadedMetadata=false){
      if(!Number.isFinite(seconds) || seconds<=0 || (source.duration && !loadedMetadata))return;
      // Keep fractional seconds for export. Never exceed the server's range limit.
      const previous=source.duration;
      const duration=Math.min(seconds,source.durationLimit ?? Infinity);
      if(duration===previous)return;
      source.duration=duration;
      if(!source.durationLimit)source.previewDuration=duration;
      const min=Math.min(1,duration);
      start=Math.min(start,duration-min);
      end=!previous || end===previous ? duration
        : clamp(end,start+min,duration);
      position=Math.min(position,duration);
      $('total').textContent=clock(duration);
      setRangeUI();positionUI();ticks();
    },
    ready(canChangeSpeed){
      $('speed').disabled=!canChangeSpeed;
      $('speed').textContent=(canChangeSpeed?speed:1)+'×';
      previewState(true);
    },
    time(seconds){
      if(drag)return;
      if(youtube && source.duration && playing && seconds>=end){
        pause();
        seek(end);
        return;
      }
      if(Number.isFinite(seconds)){position=clamp(seconds,0,source.duration);positionUI();}
    },
    blocked(){toast('Başlatmak için oynat düğmesine tekrar basın.');},
    error(message){clearPreview();toast(message);}
  });
  preview.play(position,muted,speed,cueOnly);
}
function pause(){
  cancelAnimationFrame(raf);media?.video.pause();
  if(preview && !preview.player)clearPreview();
  else preview?.pause();
  previewState(false);
}
function update(now){
  if(!playing)return;
  position=source.sample?position+(now-lastTime)*.001*speed:media.from+media.video.currentTime;
  lastTime=now;
  if(position>=end){pause();seek(end);return;}
  if(source.sample)landscape(frameContext,position);
  positionUI();raf=requestAnimationFrame(update);
}
async function play(){
  if(playing)return pause();
  if(source.url)return playLink();
  if(position<start||position>=end-.02)seek(start);
  try{if(media)await media.video.play();}
  catch{return toast('Önizleme hazır. Başlatmak için oynat düğmesine tekrar basın.');}
  playing=true;lastTime=performance.now();$('center').hidden=true;$('play').innerHTML=icon('pause');
  raf=requestAnimationFrame(update);
}
$('play').onclick=$('stage').onclick=play;
$('mute').onclick=()=>{
  muted=!muted;if(media)media.video.muted=muted;
  preview?.mute(muted);
  $('mute').innerHTML=icon(muted?'mute':'volume');$('mute').setAttribute('aria-label',muted?'Önizleme sesini aç':'Önizleme sesini kapat');
};
$('speed').onclick=()=>{
  speed=({1:1.5,1.5:2,2:.5,.5:1})[speed];$('speed').textContent=speed+'×';
  preview?.rate(speed);
  if(media)media.video.playbackRate=speed;
};
$('full').onclick=async()=>{
  if(document.fullscreenElement)return document.exitFullscreen();
  const viewer=document.querySelector('.viewer');
  if(viewer.requestFullscreen)await viewer.requestFullscreen();
  else if(media?.video.webkitEnterFullscreen)media.video.webkitEnterFullscreen();
  else viewer.classList.toggle('expanded');
};
function audioFormat(format){
  return format==='mp3'||format==='m4a';
}
function formatUI(){
  const audio=audioFormat($('format').value);
  $('exportText').textContent=audio?'Sesi İndir':'Klibi Oluştur ve İndir';
  $('quality').disabled=audio;
  $('ratios').closest('fieldset').disabled=audio;
  $('crop').hidden=audio;
  if(!audio)crop();
}
$('format').onchange=formatUI;
$('quality').onchange=()=>{pause();if(source.url&&!isReady()){dispose();position=start;showSource();}};

function adjust(side,time){
  if(!source.duration)return;
  if(!drag)pause();
  const min=Math.min(1,source.duration);
  if(side==='start'){
    start=clamp(Math.round(time),0,source.duration-min);
    if(start>end-min)end=Math.min(source.duration,start+30);
  }
  else end=clamp(time>=source.duration?source.duration:Math.round(time),start+min,source.duration);
  setRangeUI();
  seek(side==='start'?start:drag && wasPlaying ? Math.max(start,end-.5) : end);
}
for(const side of ['start','end']){
  const input=$(side);
  input.onfocus=()=>input.select();
  input.onkeydown=e=>{if(e.key==='Enter')input.blur()};
  input.onchange=()=>{
    let value=input.value.trim();
    if(/^\d{5,6}$/.test(value))value=value.slice(0,-4)+':'+value.slice(-4,-2)+':'+value.slice(-2);
    if(!/^(?:\d+:)?(?:[0-5]?\d:)?[0-5]?\d$/.test(value)&&!/^\d+$/.test(value)){
      setRangeUI();return toast('Zamanı saat:dakika:saniye biçiminde veya saniye olarak girin.');
    }
    adjust(side,value.split(':').reduce((n,p)=>n*60+Number(p),0));
  };
  $(side==='start'?'left':'right').onkeydown=e=>{
    if(e.key.startsWith('Arrow')){e.preventDefault();adjust(side,(side==='start'?start:end)+(e.key==='ArrowLeft'?-1:1));}
  };
}
let drag,wasPlaying=false,dragPointer;
$('strip').onpointerdown=e=>{
  if(!source.duration)return;
  if(drag || !e.isPrimary || e.button!==0)return;
  const video=source.url ? $('remote').querySelector('video') : media?.video;
  wasPlaying=video ? !video.paused && !video.ended : playing;
  drag=e.target.id||'strip';dragPointer=e.pointerId;
  if(wasPlaying && (!preview || preview.player))pause();
  $('strip').setPointerCapture(e.pointerId);scrub(e);
};
function scrub(e){
  if(!drag || e.pointerId!==dragPointer)return;
  const rect=$('strip').getBoundingClientRect();
  let t=clamp((e.clientX-rect.left)/rect.width,0,1)*source.duration;
  if(drag==='left')t=Math.min(t,Math.floor(end-1));
  if(drag==='left'||drag==='right')adjust(drag==='left'?'start':'end',t);
  else seek(t);
}
$('strip').onpointermove=scrub;
function finishScrub(e){
  if(!drag || e.pointerId!==dragPointer)return;
  const resume=wasPlaying;
  drag=null;wasPlaying=false;
  if(!resume){
    if(youtubeLink() && !preview)playLink(true);
    return;
  }
  const t=clamp(position,start,Math.max(start,end-.05));
  if(t!==position)seek(t);
  if(source.url){
    if(!preview || preview.player)playLink();
  }else if(!playing)play();
}
$('strip').onpointerup=$('strip').onpointercancel=$('strip').onlostpointercapture=finishScrub;
$('reset').onclick=()=>{
  pause();start=0;end=source.duration;manualRatio=false;ratio=nativeRatio(source.width,source.height);
  qualityOptions();setRangeUI();crop();seek(start);
};
document.addEventListener('keydown',e=>{
  if(photo||modal.open||e.ctrlKey||e.metaKey||e.altKey||e.target.matches('input,select,button'))return;
  const action={' ':play,ArrowLeft:()=>{pause();seek(position-1)},ArrowRight:()=>{pause();seek(position+1)},
    i:()=>adjust('start',position),o:()=>adjust('end',position),m:()=>$('mute').click()}[e.key];
  if(action){e.preventDefault();action();}
});

const xHost=/^(?:(?:www|mobile|m)\.)?(?:x|twitter)\.com$/i;
const twitchHost=/(^|\.)twitch\.tv$/i;
const platformExamples={
  X:['Örnek: x.com/i/status/123','Örnek: https://x.com/kullanici/status/123456789'],
  Twitch:['Örnek: clips.twitch.tv/Klip','Örnek: https://www.twitch.tv/videos/123456789'],
  Facebook:['Örnek: fb.watch/Ab1','Örnek: facebook.com/watch?v=123456789'],
  Pinterest:['Örnek: pin.it/Ab1','Örnek: tr.pinterest.com/pin/123456789/']
};
const facebookHost=/(^|\.)(facebook\.com|fb\.watch)$/i;
const pinterestHost=/(^|\.)(pinterest\.(?:com|[a-z]{2}|info|(?:co|com)\.[a-z]{2})|pin\.it)$/i;
function selectPlatform(button){
  platform=button.dataset.name;
  $('load').firstChild.nodeValue=platform==='Pinterest'?'Pini yükle':'Videoyu yükle';
  for(const tab of $('platforms').children)tab.setAttribute('aria-pressed',String(tab===button));
  $('url').placeholder=platformExamples[platform]?.[$('url').clientWidth<300?0:1] ||
    (matchMedia('(max-width: 600px)').matches ? 'Video bağlantısı' : platform+' bağlantısını yapıştırın');
}
for(const tab of $('platforms').children)tab.onclick=()=>selectPlatform(tab);
selectPlatform($('platforms').firstElementChild);
$('url').oninput=()=>{
  const pasted=$('url').value.trim();
  const bareHost=pasted.split('/',1)[0];
  if(pasted.includes('/') && (xHost.test(bareHost)||twitchHost.test(bareHost)||facebookHost.test(bareHost)||pinterestHost.test(bareHost))){
    $('url').value='https://'+pasted;
  }
  // Accept a pasted YouTube share link without a scheme before URL validation.
  if(/^(?:http:\/\/)?(?:(?:www|m|music)\.)?(?:youtu\.be|youtube(?:-nocookie)?\.com)\//i.test($('url').value)){
    $('url').value='https://'+$('url').value.replace(/^http:\/\//i,'');
  }
  const value=$('url').value;
  $('paste').innerHTML=value?icon('clear')+'Temizle':icon('paste')+'Yapıştır';
  try{
    const host=new URL(value).hostname;
    if(xHost.test(host))return selectPlatform($('platforms').querySelector('[data-name="X"]'));
    if(twitchHost.test(host))return selectPlatform($('platforms').querySelector('[data-name="Twitch"]'));
    if(facebookHost.test(host))return selectPlatform($('platforms').querySelector('[data-name="Facebook"]'));
    if(pinterestHost.test(host))return selectPlatform($('platforms').querySelector('[data-name="Pinterest"]'));
    for(const tab of $('platforms').children){
      const domain=tab.dataset.name.toLowerCase()+'.com';
      if(host===domain||host.endsWith('.'+domain)||(tab.dataset.name==='YouTube'&&
        /(^|\.)(youtu\.be|youtube-nocookie\.com)$/.test(host)))selectPlatform(tab);
    }
  }catch{}
};
$('paste').onclick=async()=>{
  if($('url').value)$('url').value='';
  else try{$('url').value=(await navigator.clipboard.readText()).trim();}
  catch{toast('Bağlantıyı klavyenizden veya dokunmatik menüden yapıştırın.');}
  $('url').oninput();$('url').focus();
};
let exportTicket;
async function api(route,data,signal){
  const response=await fetch('/api/'+route,{method:'POST',headers:{'Content-Type':'application/json',...(['direct','range'].includes(route)?{'X-Export':exportTicket}:{})},body:JSON.stringify(data),signal});
  if(!response.ok){
    const info=await response.json().catch(()=>({}));
    const ref=response.headers.get('X-Request-ID');
    console.error('ClipCut API',route,response.status,ref);
    throw new StudioError(info?.error||'Medya servisi yanıt vermedi (HTTP '+response.status+').');
  }
  return response;
}
$('linkForm').onsubmit=e=>{
  e.preventDefault();
  if(!$('url').validity.valid){$('url').focus();return toast('Geçerli bir video bağlantısı girin.');}
  task(async (signal,progress)=>{
    const input=new URL($('url').value.trim());
    if(input.protocol!=='https:' || input.username || input.password || input.port)
      throw new StudioError('Geçerli bir HTTPS video bağlantısı girin.');
    const loadedPlatform=platform;
    if(platform!=='Pinterest')MediaTools.prewarm();
    const pending=api('resolve',{url:$('url').value.trim(),platform},signal);
    progress.stage(1,15,80);
    const response=await pending;
    const info=await response.json();
    signal.throwIfAborted();progress.stage(2,85,98);if(info.kind==='image'){
      if(loadedPlatform!=='Pinterest')throw new StudioError('Görseller yalnızca Pinterest için desteklenir.');
      await showPhoto(info,signal);
    }
    else begin({...info,loadedPlatform});
    $('url').value=info.url;
    $('url').oninput();
    await progress.finish();
  },platform==='Pinterest'?'Pin yükleniyor':'Video yükleniyor',['Bağlantı doğrulanıyor','Medya hazırlanıyor','Stüdyo önizlemesi hazırlanıyor']);
};
$('import').setAttribute('aria-label','Dosya aç');
$('import').onclick=()=>$('file').click();
$('file').onchange=()=>{
  const file=$('file').files[0];$('file').value='';
  if(!file)return;
  MediaTools.prewarm();
  task(async signal=>{
    const labels=['Dosya açılıyor','Video cihazınızda işleniyor','Zaman çizelgesi hazırlanıyor'];
    steps('Video içe aktarılıyor',labels,0);
    const item=await MediaTools.preview(file,signal,()=>steps('Video içe aktarılıyor',labels,1));
    const v=item.video;
    if(!Number.isFinite(v.duration)||!v.duration){URL.revokeObjectURL(item.address);throw new StudioError('Dosyanın süresi belirlenemedi.');}
    steps('Video içe aktarılıyor',labels,2);
    const heights=[...new Set([...qualities.filter(q=>q<v.videoHeight),Math.min(2160,v.videoHeight)])];
    begin({title:file.name,duration:v.duration,heights},item);
    $('url').value='';$('url').oninput();
  });
};
// One deadline covers lookup, playlist and the first non-empty media chunk.
const firstByteMs=5000;
async function probeDirect(data,signal,progress){
  signal.throwIfAborted();
  const probe=new AbortController();
  const cancel=()=>probe.abort();
  const timer=setTimeout(cancel,firstByteMs);
  const received=()=>clearTimeout(timer);
  signal.addEventListener('abort',cancel,{once:true});
  try{
    return await DirectMedia.load(data,probe.signal,progress,received);
  }finally{
    received();
    signal.removeEventListener('abort',cancel);
  }
}
// The server prepares the section before responding. After headers only idle time counts.
async function mediaTransfer(signal,run){
  signal.throwIfAborted();
  const child=new AbortController();
  const cancel=()=>child.abort();
  let timer=setTimeout(cancel,330000);
  const reset=()=>{clearTimeout(timer);timer=setTimeout(cancel,120000)};
  signal.addEventListener('abort',cancel,{once:true});
  try{return await run(child.signal,reset)}
  catch(error){
    signal.throwIfAborted();
    if(child.signal.aborted)throw new StudioError('Klip aktarımı zaman aşımına uğradı. Lütfen tekrar deneyin.');
    throw error;
  }finally{
    clearTimeout(timer);
    signal.removeEventListener('abort',cancel);
  }
}
function compatibility(options,signal,progress){
  progress.status?.('Uyumluluk modu ile klip hazırlanıyor...');
  return mediaTransfer(signal,async(child,reset)=>{
    const response=await api('range',{url:source.url,start,end,...options,previewDuration:source.previewDuration},child);
    reset();
    progress.status?.('İndiriliyor...');
    const blob=await progress.download(response,reset);
    const size=Number(response.headers.get('Content-Length'));
    if(!blob.size || (size>0 && size!==blob.size))throw new StudioError('Medya aktarımı tamamlanamadı.');
    return {blob,from:response.headers.get('X-ClipCut-Start')==='0'?0:start};
  });
}
async function prepare(signal,progress){
  if(isReady())return;
  if(!source.isLive){
    try{
      const direct=await probeDirect({url:source.url,start,end,height:+$('quality').value,
        format:$('format').value},signal,progress);
      if(direct){
        const item=await MediaTools.preview(direct.blob,signal,()=>progress.stage(1,37,40));
        if(item.video.duration+.25>=end-direct.from){
          attach(item,direct.from,Math.min(source.duration,direct.from+item.video.duration));
          position=start;showSource();return;
        }
        item.video.removeAttribute('src');item.video.load();URL.revokeObjectURL(item.address);
      }
    }catch{signal.throwIfAborted();}
  }
  const {blob,from}=await compatibility({height:+$('quality').value},signal,progress);
  progress.stage(1,35,40);
  const item=await MediaTools.preview(blob,signal,()=>progress.stage(1,37,40));
  attach(item,from,end);position=start;showSource();
}
async function exportSound(format,signal,progress){
  let blob=media?.blob,offset=start;
  if(source.url){
    if(!source.isLive){
      try{
        const direct=await probeDirect({url:source.url,start,end,format},signal,progress);
        if(direct){
          progress.status?.('Ses hazırlanıyor...');
          progress.stage(1,40,89);
          return {blob:await MediaTools.convert(direct.blob,format,start-direct.from,end-start,
            null,signal,f=>progress.encoding(f))};
        }
      }catch{signal.throwIfAborted()}
    }
    const transfer=await compatibility({format},signal,progress);
    blob=transfer.blob;
    offset=start-transfer.from;
  }
  progress.status?.('Ses hazırlanıyor...');
  if(!blob)throw new StudioError('Ses için önce sesli bir video yükleyin.');
  progress.stage(1,40,89);
  return {blob:await MediaTools.convert(blob,format,offset,end-start,null,signal,f=>progress.encoding(f))};
}
$('export').onclick=()=>Account.allowed()&&task(async (signal,progress)=>{
  const format=$('format').value;
  const height=Number($('quality').value);
  if(!['mp4','mp3','m4a','webm'].includes(format) || !Number.isInteger(ratio) || !ratios[ratio] ||
      ![start,end,source.duration].every(Number.isFinite) || start<0 || end<=start || end>source.duration || end>1e9 ||
      (!audioFormat(format) && (!Number.isSafeInteger(height) || height<0 || height>16384 ||
        (source.heights?.length && !source.heights.some(h=>Number(h)===height)))))
    throw new StudioError('Zaman aralığını, biçimi ve çözünürlüğü kontrol edin.');
  const audio=source.sample||format!=='mp4'?null:MediaTools.activateAudio();
  let result;
  try{
    const clip={platform:source.sample?'Örnek':source.url?source.loadedPlatform:'Yerel',
      format:format.toUpperCase(),duration:end-start,resolution:audioFormat(format)?null:+$('quality').value};
    const ticket=exportTicket=await Account.begin();
    let success=false;
    try{
      signal.throwIfAborted();
      if(audioFormat(format))result=await exportSound(format,signal,progress);
      else{
        await prepare(signal,progress);
        progress.status('Klip hazırlanıyor...');
        progress.stage(1,40,89);
        const geometry=layout();
        if(format==='webm'){
          const input=media?.blob || (await MediaTools.encode({media,start,duration:end-start,layout:geometry,audio},signal)).blob;
          result={...geometry,blob:await MediaTools.convert(input,format,media?start-media.from:0,end-start,
            media?geometry:null,signal,f=>progress.encoding(f))};
        }else result=await MediaTools.encode({media,start:start-(media?.from||0),duration:end-start,layout:geometry,audio,onProgress:f=>progress.encoding(f)},signal);
      }
      signal.throwIfAborted();
      progress.status('Dosya hazırlanıyor...');
      progress.stage(2,96,99);
      success=true;
      MediaTools.prewarm();
    }finally{
      if(exportTicket===ticket)exportTicket=null;
      await Account.finish(ticket,success,clip);
    }
  }finally{
    audio?.close().catch(()=>{});
  }
  signal.throwIfAborted();
  clearDownload();
  resultURL=URL.createObjectURL(result.blob);
  const save=document.createElement('a');
  save.id='lastClip';
  save.download='ClipCut.'+format;
  save.href=resultURL;
  save.textContent='Son klibi tekrar indir ('+format.toUpperCase()+')';
  save.style.cssText='display:block;text-align:center;color:#2dd4bf;margin-top:8px;font-size:13px';
  $('export').after(save);
  progress.status('İndiriliyor...');
  save.click();
  await progress.finish('Tamamlandı!');
  document.dispatchEvent(new Event('clipcut:export-ready'));
},'Medya bağlantısı kuruluyor...',['Seçilen aralık alınıyor','Video ve ses işleniyor',$('format').value.toUpperCase()+' dosyası hazırlanıyor']);
qualityOptions();
$('export').disabled=true;
landscape.ready.then(()=>{if(source.sample)showSource();});

// Keep the same fingerprint throughout the two-step registration or login.
let studioDevice;
window.studioFingerprint=()=>studioDevice??=ccSha256FromBrowser();
async function ccSha256FromBrowser(){
  try{
    // Keep signal order and canvas text stable across releases and both login forms.
    const {width,height,colorDepth}=screen;
    const {hardwareConcurrency,platform}=navigator;
    const signals=await window.ccBrowserSignals(window.ccSha256,{width,height,colorDepth},
      {hardwareConcurrency,platform},Intl.DateTimeFormat().resolvedOptions().timeZone);
    return await window.ccSha256(signals);
  }
  catch{return ''}
}
