// One job per worker. Terminating the worker also releases the WASM heap.
const base='https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.10/dist/umd/ffmpeg-core';
let core;

async function initialize(){
  importScripts(base+'.js');
  core=await self.createFFmpegCore({
    mainScriptUrlOrBlob:base+'.js#'+btoa(JSON.stringify({wasmURL:base+'.wasm'}))
  });
  self.postMessage({ready:true});
}

function clearFiles(fs){
  for(const path of ['/source','/sound','/result.mp4','/result.mp3','/result.m4a','/result.webm']){
    try{fs.unlink(path);}catch{/* No previous file. */}
  }
}

async function processClip({blob,start,duration,copy,filter,mobile,format='mp4',sound,soundStart,audioCopy}){
  if(!['mp4','mp3','m4a','webm'].includes(format))throw Error('Format');
  const time=n=>Number.isFinite(n)&&n>=0&&n<=1e9;
  if(!time(start)||!time(duration)||!duration||(sound&&!time(soundStart)))
    throw Error('Geçersiz zaman aralığı');
  if(filter!=null && filter!=='setsar=1' &&
      (typeof filter!=='string'||!/^crop=\d{1,5}(:\d{1,5}){3},scale=\d{1,5}:\d{1,5},setsar=1$/.test(filter)))
    throw Error('Geçersiz video filtresi');
  const output='/result.'+format;
  const fs=core.FS;
  let mounted=false, input='/source';
  clearFiles(fs);
  try{
    // WORKERFS reads slices of the original Blob without duplicating the entire input.
    if(fs.filesystems?.WORKERFS){
      fs.mkdir('/media-input');
      const blobs=[{name:'source',data:blob}];
      if(sound)blobs.push({name:'sound',data:sound});
      fs.mount(fs.filesystems.WORKERFS,{blobs},'/media-input');
      mounted=true;
      input='/media-input/source';
    }else{
      if(mobile && blob.size>64*1024*1024)throw Error('Bellek sınırı');
      if(sound)fs.writeFile('/sound',new Uint8Array(await sound.arrayBuffer()),{canOwn:true});
      fs.writeFile(input,new Uint8Array(await blob.arrayBuffer()),{canOwn:true});
    }
    const args=['-ss',String(start)];
    if(!copy && mobile)args.push('-threads','1','-filter_threads','1');
    args.push('-i',input);
    if(sound)args.push('-ss',String(soundStart),'-i',mounted?'/media-input/sound':'/sound');
    args.push('-t',String(duration));
    if(audioCopy){
      args.push('-map','0:a:0','-vn','-c:a','copy','-movflags','+faststart');
    }else if(format==='mp3' || format==='m4a'){
      args.push('-map','0:a:0','-vn','-sn','-dn');
      if(format==='mp3')args.push('-c:a','libmp3lame','-b:a','320k','-ar','44100','-ac','2');
      else args.push('-c:a','copy','-f','ipod','-movflags','+faststart');
    }else{
      args.push('-map','0:v:0','-map',sound?'1:a:0':'0:a:0?');
      if(format==='webm'){
        if(filter)args.push('-vf',filter);
        args.push('-c:v','libvpx-vp9','-deadline','good','-cpu-used','4','-threads','1',
          '-crf','17','-b:v','0','-pix_fmt','yuv420p','-c:a','libopus','-b:a','320k');
      }else if(copy){
        args.push('-c','copy','-use_editlist','1','-avoid_negative_ts','disabled');
      }else{
        args.push('-vf',filter,'-c:v','libx264','-preset','veryfast','-crf','17',
          '-pix_fmt','yuv420p','-c:a','aac','-b:a','320k');
        if(mobile)args.push('-threads','1');
      }
      if(format==='mp4')args.push('-movflags','+faststart');
    }
    // Do not use -fs: reaching that bound can silently truncate a successful export.
    core.setProgress?.(({time})=>{
      if(time>=0)self.postMessage({progress:time/1000000/duration});
    });
    // Try compatible audio and WebM packets before invoking a lossy codec.
    const tryCopy=(format==='webm' && copy) || format==='mp3';
    if(tryCopy){
      const cut=args.indexOf(format==='webm'?'-c:v':'-c:a');
      core.exec(...args.slice(0,cut),'-c','copy',output);
      if(core.ret!==0){
        core.reset();
        try{fs.unlink(output)}catch{}
        core.exec(...args,output);
      }
    }else core.exec(...args,output);
    if(core.ret!==0 && format==='m4a'){
      // Opus and other incompatible tracks cannot be copied into the iPod muxer.
      core.reset();
      try{fs.unlink(output)}catch{}
      core.exec(...args.slice(0,args.indexOf('-c:a')),'-c:a','aac','-b:a','320k','-f','ipod','-movflags','+faststart',output);
    }
    if(core.ret!==0)throw Error('Dönüştürme başarısız');
    // A MEMFS file can own its backing buffer. Transfer that buffer instead of
    // allocating another full-size output when it is independent of WASM memory.
    const node=fs.lookupPath?.(output).node;
    const result=node?.contents instanceof Uint8Array && node.contents.buffer!==core.HEAPU8?.buffer
      ? node.contents.subarray(0,node.usedBytes) : fs.readFile(output);
    if(result.length<100)throw Error('Video boş');
    return result;
  }finally{
    clearFiles(fs);
    if(mounted)fs.unmount('/media-input');
  }
}

self.onmessage=async ({data})=>{
  try{
    if(data.init)return await initialize();
    const result=await processClip(data);
    self.postMessage({result},[result.buffer]);
  }catch{
    self.postMessage({error:'Video cihazınızda işlenemedi.'});
  }
};
