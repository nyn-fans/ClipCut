// The server never receives a local file or an encoded clip.
class StudioError extends Error {}
const MediaTools = (() => {
  const aborted = () => new DOMException('İptal edildi','AbortError');

  const mobile = navigator.userAgentData?.mobile || /Android|iPhone|iPad|iPod/i.test(navigator.userAgent) ||
    (navigator.maxTouchPoints>1 && (navigator.platform==='MacIntel' || matchMedia('(pointer:coarse)').matches));
  let warm;

  // Share in-flight startup with the first export. Retry initialization only, never the download.
  function prewarm(){
    if(warm)return warm;
    const slot={worker:null};
    warm=slot;
    slot.ready=(async()=>{
      for(let attempt=0;attempt<2;attempt++){
        try{
          const worker=slot.worker=new Worker('/static/encoder.js?v=1.5.5');
          await new Promise((resolve,reject)=>{
            const timer=setTimeout(()=>fail(),attempt?45000:20000);
            function fail(){clearTimeout(timer);reject(Error('Kodlayıcı başlatılamadı.'));}
            slot.cancel=fail;
            worker.onerror=e=>{e.preventDefault();fail();};
            worker.onmessageerror=fail;
            worker.onmessage=({data})=>{
              if(!data.ready)return fail();
              clearTimeout(timer);
              resolve();
            };
            try{worker.postMessage({init:true});}catch{fail();}
          });
          return worker;
        }catch{
          slot.worker?.terminate();
          if(slot.cancelled)break;
        }
      }
      return null;
    })();
    return slot;
  }

  function release(slot){
    if(!slot)return;
    slot.cancelled=true;
    slot.cancel?.();
    slot.worker?.terminate();
  }

  async function wasm(params,signal,onProgress){
    signal.throwIfAborted();
    const slot=prewarm();
    warm=null;
    const cancel=()=>release(slot);
    signal.addEventListener('abort',cancel,{once:true});
    try{
      const worker=await slot.ready;
      signal.throwIfAborted();
      if(!worker)throw Error('Kodlayıcı yüklenemedi.');
      const result=await new Promise((resolve,reject)=>{
        const fail=()=>reject(Error('Video işlenemedi.'));
        slot.cancel=()=>reject(aborted());
        slot.timer=setTimeout(fail,1800000);
        worker.onerror=e=>{e.preventDefault();fail();};
        worker.onmessageerror=fail;
        worker.onmessage=({data})=>{
          if(Number.isFinite(data.progress))return onProgress?.(data.progress);
          data.result?.length ? resolve(data.result) : fail();
        };
        worker.postMessage({...params,mobile});
      });
      const mime={mp3:'audio/mpeg',m4a:'audio/mp4',webm:'video/webm'};
      return new Blob([result],{type:mime[params.format]||'video/mp4'});
    }finally{
      clearTimeout(slot.timer);
      signal.removeEventListener('abort',cancel);
      if(!slot.cancelled)slot.worker?.terminate();
    }
  }

  const even = n => Math.max(2,Math.floor(n/2)*2);
  function geometry(w,h,aspect,height) {
    const original=aspect===null || Math.abs(w/h-aspect)<1e-6;
    const scale=Math.min(1,height/h);
    const cw=original?w:even(Math.min(w,h*aspect)), ch=original?h:even(Math.min(h,w/aspect));
    const x=2*Math.floor((w-cw)/4), y=2*Math.floor((h-ch)/4);
    const copy=scale===1 && cw===w && ch===h;
    if(copy)return {x,y,cw,ch,width:w,height:h,copy};
    const box={x,y,cw,ch,width:even(cw*scale),height:even(ch*scale),copy};
    box.filter='crop='+[cw,ch,x,y].join(':')+',scale='+box.width+':'+box.height+',setsar=1';
    return box;
  }

  function waitFor(video, event, signal, limit=120000) {
    return new Promise((resolve,reject)=>{
      signal.throwIfAborted();
      const error=()=>done(Error('Bu tarayıcı videoyu açamıyor.'));
      const cancel=()=>done(aborted());
      const ok=()=>done();
      const timer=setTimeout(error,limit);
      function done(err) {
        clearTimeout(timer);
        video.removeEventListener(event,ok);
        video.removeEventListener('error',error);
        signal.removeEventListener('abort',cancel);
        if(err)reject(err);else resolve();
      }
      video.addEventListener(event,ok);
      video.addEventListener('error',error);
      signal.addEventListener('abort',cancel);
    });
  }

  async function open(video, blob, signal) {
    const address=URL.createObjectURL(blob);
    try {
      video.src=address;
      await waitFor(video,'loadeddata',signal);
      if(!video.videoWidth)throw new StudioError('Okunabilir video akışı bulunamadı.');
      if(!Number.isFinite(video.duration) || video.duration<=0){
        // Browser-recorded WebM files may omit the duration in their initial header.
        await seek(video,1e9,signal);
        await seek(video,0,signal);
      }
      return address;
    } catch(e) {URL.revokeObjectURL(address);throw e;}
  }

  async function preview(blob, signal, fallback) {
    const video=document.createElement('video');
    video.playsInline=true;
    video.preload='auto';
    let playable=blob, address;
    try {
      address=await open(video,blob,signal);
    } catch {
      signal.throwIfAborted();
      fallback();
      try {
        const filter='setsar=1';
        playable=await wasm({blob,start:0,duration:86400,filter},signal);
        address=await open(video,playable,signal);
      } catch {
        signal.throwIfAborted();
        throw new StudioError('Bu cihaz videoyu açamıyor. Farklı bir çözünürlük veya H.264 biçiminde bir dosya deneyin.');
      }
    }
    return {video,blob,playable,address};
  }

  async function seek(video,time,signal) {
    if(Math.abs(video.currentTime-time)<.001 && video.readyState>=2)return;
    video.currentTime=time;
    await waitFor(video,'seeked',signal);
  }

  function nativeType() {
    if (!window.MediaRecorder || !HTMLCanvasElement.prototype.captureStream) return '';
    return ['video/mp4;codecs=avc1.42E01E,mp4a.40.2','video/mp4;codecs=avc1,mp4a.40.2','video/mp4',
            'video/webm;codecs=vp9,opus','video/webm'].find(t=>MediaRecorder.isTypeSupported(t));
  }

  // Mobile browsers can require audio activation during the original button gesture.
  function activateAudio(){
    try{
      const Audio=window.AudioContext || window.webkitAudioContext;
      const context=new Audio();
      context.resume().catch(()=>{});
      return context;
    }catch{return null;}
  }

  // Real-time canvas capture fallback. Use a separate player to preserve preview state.
  async function record({media,layout,start,duration,audio,onProgress},signal) {
    const mimeType=nativeType();
    if(!mimeType)throw new StudioError('Tarayıcı görüntüyü kaydedemiyor.');
    const canvas=document.createElement('canvas');
    canvas.width=layout.width;canvas.height=layout.height;
    const ctx=canvas.getContext('2d',{alpha:false});
    const stream=canvas.captureStream(30);
    const player=document.createElement('video');
    player.playsInline=true;
    const pieces=[];
    let recorder, frame, url, sample;
    try {
      if(media) {
        if(!audio)throw new StudioError('Ses kaydı kullanılamıyor.');
        await Promise.race([audio.resume(),new Promise((_,reject)=>setTimeout(()=>reject(Error('Ses açılırken zaman aşımı oluştu.')),4000))]);
        const destination=audio.createMediaStreamDestination();
        audio.createMediaElementSource(player).connect(destination);
        stream.addTrack(destination.stream.getAudioTracks()[0]);
        url=await open(player,media.playable,signal);
        await seek(player,start,signal);
      } else {
        sample=document.createElement('canvas');
        sample.width=1920;sample.height=1080;
      }
      function draw(t) {
        if(sample)landscape(sample.getContext('2d'),start+t);
        ctx.drawImage(sample||player,layout.x,layout.y,layout.cw,layout.ch,0,0,canvas.width,canvas.height);
      }
      draw(0);
      const bitrate=Math.max(2500000,canvas.width*canvas.height*5);
      recorder=new MediaRecorder(stream,{mimeType,videoBitsPerSecond:bitrate,audioBitsPerSecond:320000});
      recorder.ondataavailable=e=>{if(e.data.size)pieces.push(e.data)};
      signal.throwIfAborted();
      await new Promise((resolve,reject)=>{
        const cancel=()=>reject(aborted());
        signal.addEventListener('abort',cancel,{once:true});
        recorder.onstop=()=>{signal.removeEventListener('abort',cancel);resolve()};
        recorder.onerror=()=>reject(Error('Tarayıcı MP4 dosyasını kaydedemedi.'));
        player.onerror=()=>reject(Error('Video oynatılamadı.'));
        const then=performance.now();
        function tick(now) {
          if(document.hidden) {reject(Error('Kayıt kesintiye uğradı.'));return;}
          const t=sample ? (now-then)/1000 : player.currentTime-start;
          onProgress?.(t/duration);
          if(t>=duration || player.ended) {
            player.pause();recorder.stop();return;
          }
          draw(t);
          frame=requestAnimationFrame(tick);
        }
        // Decoder startup time must not become a frozen lead-in to the recording.
        function beginCapture(){
          if(signal.aborted)return;
          recorder.start(1000);
          frame=requestAnimationFrame(tick);
        }
        if(media)player.play().then(beginCapture).catch(reject);
        else beginCapture();
      });
      if(!pieces.length)throw new StudioError('Kayıt boş.');
      const blob=new Blob(pieces,{type:mimeType.split(';')[0]});
      if(blob.type==='video/mp4')return blob;
      return await wasm({blob,start:0,duration,filter:'setsar=1'},signal);
    } finally {
      cancelAnimationFrame(frame);
      if(recorder?.state==='recording')recorder.stop();
      player.pause();player.removeAttribute('src');player.load();
      stream.getTracks().forEach(t=>t.stop());
      canvas.width=canvas.height=0;
      if(sample)sample.width=sample.height=0;
      if(url)URL.revokeObjectURL(url);
    }
  }

  function remux(blob,sound,start,soundStart,duration,audioCopy,signal){
    return wasm({blob,sound,start,soundStart,duration,copy:true,audioCopy},signal);
  }

  async function convert(blob,format,start,duration,layout,signal,onProgress){
    try{
      return await wasm({blob,format,start,duration,copy:layout?.copy,filter:layout?.filter},signal,onProgress);
    }catch{
      signal.throwIfAborted();
      throw new StudioError(format.toUpperCase()+' oluşturulamadı. Ses parçasını, kodlayıcı bağlantısını ve cihaz belleğini kontrol edin.');
    }
  }

  async function encode(params,signal) {
    const {media,start,duration,layout}=params;
    if(media){
      try{
        const blob=await wasm({blob:media.blob||media.playable,start,duration,copy:layout.copy,filter:layout.filter},signal,params.onProgress);
        return {blob,width:layout.width,height:layout.height};
      }catch{
        signal.throwIfAborted();
        throw new StudioError('Kaynak kalitesinde işlem tamamlanamadı. Daha kısa bir klip veya uyumlu bir format deneyin.');
      }
    }
    const safe=layout;
    try {
      const blob=await record({...params,layout:safe},signal);
      return {blob,width:safe.width,height:safe.height};
    }
    catch {
      signal.throwIfAborted();
      throw new StudioError('MP4 oluşturulamadı. Bu sekmeyi açık tutun ve daha kısa bir klip veya daha düşük bir çözünürlük deneyin.');
    }
  }
  return {geometry, preview, encode, convert, remux, seek, prewarm, activateAudio};
})();

// Normalize finished blob links before the studio or the quota dialog saves them.
(()=>{
  function nameExport(link){
    if(!link || link.protocol!=='blob:')return;
    const ext=/\.(mp4|mp3|m4a|webm|jpg|png|webp)$/i.exec(link.download)?.[1];
    if(ext)link.download='ClipCut.'+ext.toLowerCase();
  }
  document.addEventListener('clipcut:export-ready',()=>{
    nameExport(document.querySelector('#lastClip'));
  });
  // Pinterest creates and clicks a temporary link in the same task.
  document.addEventListener('click',event=>{
    nameExport(event.target.closest?.('a[download]'));
  },true);
})();
