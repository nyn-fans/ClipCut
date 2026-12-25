// Exercise the production worker and its command line offline. Native FFmpeg stands in for the CDN core.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const {execFileSync}=require('node:child_process');
const fixture=fs.readFileSync(process.argv[2]);
const probe=process.env.FFPROBE || 'ffprobe';
const ffmpeg=process.env.FFMPEG || probe.replace(/ffprobe(?=(?:\.exe)?$)/,'ffmpeg');
const encoder=fs.readFileSync('static/encoder.js','utf8');
const tools=fs.readFileSync('static/media.js','utf8');
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'clipcut-'));
const input=path.join(tmp,'input.mp4');let output=path.join(tmp,'result.mp4');
fs.writeFileSync(input,fixture);
const commands=[];
let starts=0, closed=0, cleaned=0;

class Worker {
  constructor(){
    this.id=++starts;
    const worker=this;
    const FS={
      filesystems:{WORKERFS:{}},
      mkdir(){},
      mount(type,opts){assert.equal(opts.blobs[0].data.size,fixture.length);},
      unmount(){cleaned++;},
      unlink(file){if(file.startsWith('/result.'))fs.rmSync(output,{force:true});},
      readFile(){return new Uint8Array(fs.readFileSync(output));}
    };
    const self=this.context={
      btoa,Uint8Array,importScripts(){},
      createFFmpegCore:async()=>({FS,ret:0,reset(){this.ret=0},exec(...args){
        output=path.join(tmp,path.basename(args.at(-1)));
        commands.push(args);
        try{execFileSync(ffmpeg,['-v','error','-y',...args.map(a=>a==='/media-input/source'||a==='/media-input/sound'?input:a.startsWith('/result.')?output:a)]);}catch{this.ret=1}
      }}),
      postMessage(data){worker.onmessage({data});}
    };
    self.self=self;
    vm.runInNewContext(encoder,self);
  }
  postMessage(data){
    if(this.id===1)return; // First startup stalls.
    this.context.onmessage({data});
  }
  terminate(){closed++;}
}

function mediaTools(mobile){
  const context={document:{addEventListener(){}},Worker,Blob,DOMException,clearTimeout,navigator:{userAgent:mobile?'iPhone':'desktop'},
    setTimeout:(fn,ms)=>setTimeout(fn,ms===20000?5:ms)};
  return vm.runInNewContext(tools+'\nMediaTools',context);
}

async function main(){
  const blob=new Blob([fixture],{type:'video/mp4'});
  const meta=file=>JSON.parse(execFileSync(probe,['-v','error','-show_streams','-of','json',file])).streams;
  const src=meta(input).find(s=>s.codec_type==='video');
  for(const mobile of [true,false]){
    const tools=mediaTools(mobile);
    const slot=tools.prewarm();
    assert.equal(slot,tools.prewarm());
    const media={playable:blob,video:{videoWidth:src.width,videoHeight:src.height}};
    for(const ratio of [null,9/16,1,4/5]){
      const layout=tools.geometry(src.width,src.height,ratio,src.height);
      const {blob:clip}=await tools.encode({media,start:0.2,duration:0.8,layout},new AbortController().signal);
      const args=commands.at(-1);
      assert.equal(args.includes('-vf'),ratio!==null);
      if(ratio===null){
        assert.equal(args[args.indexOf('-c')+1],'copy');
        assert.ok(!args.includes('libx264'));
      }else {
        assert.equal(args[args.indexOf('-crf')+1],'17');
        assert.equal(args[args.indexOf('-preset')+1],'veryfast');
        assert.equal(args[args.indexOf('-b:a')+1],'320k');
        assert(!args.includes('-maxrate'));
      }
      assert.ok(!fs.existsSync(output));
      const file=path.join(tmp,'clip.mp4');
      fs.writeFileSync(file,new Uint8Array(await clip.arrayBuffer()));
      const streams=meta(file);
      const v=streams.find(s=>s.codec_type==='video');
      assert.deepEqual([v.width,v.height],[layout.width,layout.height]);
      assert.ok(Math.abs(Number(v.duration)-0.8)<0.2);
      assert.ok(streams.some(s=>s.codec_type==='audio'));
    }
    for(const [format,mime,codecs] of [
      ['mp3','audio/mpeg',['mp3']],['m4a','audio/mp4',['aac']],['webm','video/webm',['vp9','opus']]]){
      const geometry=tools.geometry(src.width,src.height,1,src.height);
      const clip=await tools.convert(blob,format,.2,.8,geometry,new AbortController().signal);
      assert.equal(clip.type,mime);
      const file=path.join(tmp,'test.'+format);
      fs.writeFileSync(file,new Uint8Array(await clip.arrayBuffer()));
      const streams=meta(file);
      assert.deepEqual(streams.map(t=>t.codec_name),codecs);
      if(format==='mp3')assert.equal(Number(streams[0].bit_rate),320000);
      if(format==='m4a')assert.ok(commands.at(-1).includes('copy'));
      if(format==='webm')assert.equal(streams[0].width,streams[0].height);
      console.log(mobile?'mobile':'desktop',format,codecs.join('+'),clip.size);
    }
    for(const audio of [false,true]){
      const clip=await tools.remux(blob,audio?null:blob,.2,.2,.8,audio,new AbortController().signal);
      const file=path.join(tmp,'remux.mp4');
      fs.writeFileSync(file,new Uint8Array(await clip.arrayBuffer()));
      assert.deepEqual(meta(file).map(s=>s.codec_type),audio?['audio']:['video','audio']);
      assert.ok(commands.at(-1).includes('copy'));
      if(!audio)assert.ok(commands.at(-1).includes('1:a:0'));
    }
    const crop=tools.geometry(3840,2160,1,2160);
    assert.equal(crop.width,2160);
    assert.equal(tools.geometry(3840,2160,null,2160).copy,true);
    assert.equal(tools.geometry(3840,2160,null,720).copy,false);
  }
  assert.equal(starts,19);
  assert.equal(closed,starts);
  assert.equal(cleaned,18);
  console.log('Stalled init retried once, worker cleanup, mobile & desktop stream copy and 6 crops passed.');
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(()=>fs.rmSync(tmp,{recursive:true,force:true}));
