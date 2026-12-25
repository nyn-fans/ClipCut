const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const fixture=execFileSync(process.env.FFMPEG||'ffmpeg',['-v','error','-f','lavfi','-i',
  'testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine','-t','5','-c:v','libx264','-g','12','-c:a','aac',
  '-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1'],{maxBuffer:3e6});
const longFixture=execFileSync(process.env.FFMPEG||'ffmpeg',['-v','error','-f','lavfi','-i',
  'color=size=320x180:rate=2','-t','365','-c:v','libx264','-g','10',
  '-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1']);
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 for(const mobile of [false,true]){
  const page=await browser.newPage({isMobile:mobile,hasTouch:mobile,viewport:{width:mobile?360:1270,height:890}});
  page.on('dialog',d=>{throw Error('Unexpected popup: '+d.type())});
  page.setDefaultTimeout(10000);
  const errors=[],requests=[];
  let mode='ok';
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const req=route.request(),u=new URL(req.url());
    if(u.hostname==='cdn.example.org'){
      requests.push(u.pathname);
      if(mode==='forbidden')return route.fulfill({status:403,body:''});
      if(u.pathname==='/playlist')return route.fulfill({body:'#EXTM3U\n#EXTINF:2,\na.ts\n#EXTINF:2,\nb.ts\n#EXTINF:2,\nc.ts\n#EXT-X-ENDLIST',contentType:'application/vnd.apple.mpegurl'});
      return route.fulfill({body:fixture,contentType:'video/mp4',headers:{'Access-Control-Allow-Origin':mode==='cors'?'https://wrong.invalid':'*'}});
    }
    if(u.hostname!=='localhost')return route.abort();
    if(u.pathname==='/api/direct'){
      requests.push('lookup');
      const hls=mode==='hls';
      return route.fulfill({json:{tracks:[{url:'https://cdn.example.org/'+(hls?'playlist':'clip.mp4'),hls}]}});
    }
    if(u.pathname==='/api/range'){
      requests.push('server');
      return route.fulfill({body:mode==='stall'?longFixture:fixture,contentType:'video/mp4'});
    }
    const file=u.pathname==='/'?'static/index.html':u.pathname.slice(1);
    return file.startsWith('static/')&&fs.existsSync(file)?route.fulfill({path:file}):route.abort();
  });
  await require('./account_mock.cjs')(page);
    await page.goto('http://localhost:9000/');
  await page.evaluate(()=>{
    MediaTools.prewarm=()=>{};
    window.progressTest={stage(){},encoding(){},download:r=>r.blob()};
    window.initTest=()=>{
      begin({url:'https://www.instagram.com/reel/Abc/',title:'Test',thumbnail:'/static/landscape.webp',duration:5,width:320,height:180,heights:[180]});
      start=1;end=3;
    };
    MediaTools.convert=async(blob,format,offset,length)=>({size:blob.size,format,offset,length});
  });
  for(mode of ['ok','cors','forbidden']){
    for(const fmt of ['mp4','webm','mp3','m4a']){
      requests.length=0;
      const data=await page.evaluate(async fmt=>{
        initTest();
        $('format').value=fmt;formatUI();
        const s=new AbortController().signal;
        if(audioFormat(fmt))return (await exportSound(fmt,s,progressTest)).blob;
        await prepare(s,progressTest);
        return {offset:start-media.from,size:media.blob.size};
      },fmt);
      assert.equal(data.size,fixture.length);
      assert.equal(data.offset,mode==='ok'?1:0);
      assert.deepEqual(requests,mode==='ok'?['lookup','/clip.mp4']:['lookup','/clip.mp4','server']);
    }
  }
  mode='hls';requests.length=0;
  await page.evaluate(async()=>{
    MediaTools.remux=async blob=>blob;
    await DirectMedia.load({url:source.url,start:2,end:4,height:180},new AbortController().signal,progressTest);
  });
  assert.deepEqual(requests,['lookup','/playlist','/b.ts']);
  const result=await page.evaluate(async()=>{
    const hosts=['x.com','twitter.com','mobile.twitter.com'];
    for(const host of hosts){
      $('url').value=host+'/user/status/123456789';
      $('url').oninput();
      if(platform!=='X'||!$('url').value.startsWith('https://'))throw Error(host);
    }
    const original=window.fetch;
    let active=0,peak=0;
    window.fetch=async(url,opts)=>{
      if(url==='/api/direct')return new Response(JSON.stringify({tracks:[{url:'https://cdn.example.org/list',hls:true}]}));
      if(url.endsWith('/list')){
        const list=Array.from({length:8},(_,i)=>'#EXTINF:1,\n'+i).join('\n');
        const res=new Response('#EXTM3U\n'+list+'\n#EXT-X-ENDLIST');
        Object.defineProperty(res,'url',{value:url});
        return res;
      }
      const digit=url.slice(-1);
      peak=Math.max(peak,++active);
      await new Promise(r=>setTimeout(r,digit==='0'?100:10));
      active--;
      return new Response(digit);
    };
    try{
      const {blob}=await DirectMedia.load({start:0,end:8},new AbortController().signal,progressTest);
      return [await blob.text(),peak];
    }finally{window.fetch=original}
  });
  assert.equal(result[0],'01234567');
  assert.equal(result[1],mobile?2:4);
  console.log('Ordered parallel segments, peak',result[1]);
  requests.length=0;mode='forbidden';
  await page.evaluate(async()=>{
    initTest();
    await prepare(new AbortController().signal,progressTest);
  });
  assert.deepEqual(requests,['lookup','/clip.mp4','server']);
  requests.length=0;
  await page.evaluate(async()=>{
    initTest();
    window.firstLookup=true;
    const original=window.fetch, timer=window.setTimeout;
    window.setTimeout=(fn,ms,...args)=>timer(fn,ms===5000&&window.firstLookup?60:ms,...args);
    window.fetch=(url,options)=>url==='/api/direct'?new Promise((_,reject)=>{
      options.signal.addEventListener('abort',()=>reject(options.signal.reason));
    }):original(url,options);
    try{await prepare(new AbortController().signal,progressTest)}
    finally{window.fetch=original;window.setTimeout=timer}
  });
  assert.deepEqual(requests,['server']);
  requests.length=0;
  await page.evaluate(async()=>{
    initTest();
    const original=window.fetch;
    window.fetch=(url,opts)=>url==='/api/direct'?new Promise((_,reject)=>{
      window.firstLookup=false;
      opts.signal.addEventListener('abort',()=>reject(opts.signal.reason));
    }):original(url,opts);
    const cancel=new AbortController();
    const job=prepare(cancel.signal,progressTest);
    cancel.abort();
    try{await job;throw Error('Cancellation ignored')}
    catch(e){if(e.name!=='AbortError')throw e}
    finally{window.fetch=original}
  });
  assert.deepEqual(requests,[]);
  const delay=await page.evaluate(async()=>{
    initTest();
    const real=window.fetch;
    window.fetch=(url,opts)=>String(url).startsWith('https://cdn.example.org/')?
      Promise.resolve(new Response(new ReadableStream({start(out){
        opts.signal.addEventListener('abort',()=>out.error(opts.signal.reason));
      }}))):real(url,opts);
    const started=performance.now();
    let elapsed;
    try{
      await prepare(new AbortController().signal,{...progressTest,status(label){
        if(label.startsWith('Uyumluluk'))elapsed=performance.now()-started;
      }});
      return elapsed;
    }finally{window.fetch=real}
  });
  assert.ok(delay>=4850 && delay<6500,'First byte deadline '+delay);
  console.log('Headers without bytes, fallback after',delay,'ms');
  assert.deepEqual(requests,['lookup','server']);
  await page.evaluate(()=>{
    Account.allowed=()=>true;
    Account.begin=async()=>'mock';
    Account.finish=async()=>{};
    MediaTools.encode=async({media})=>({blob:media.blob,width:320,height:180});
    const nativeFetch=window.fetch, timer=window.setTimeout;
    window.fetch=(url,opts)=>{
      if(!String(url).startsWith('https://cdn.example.org/'))return nativeFetch(url,opts);
      return Promise.resolve(new Response(new ReadableStream({
        start(control){
          control.enqueue(new Uint8Array([1,2]));
          opts.signal.addEventListener('abort',()=>control.error(opts.signal.reason));
        }
      })));
    };
    window.setTimeout=(fn,ms,...args)=>timer(fn,ms===120000&&String(fn).includes('controller.abort')?100:ms,...args);
    const original=StudioProgress.prototype.status;
    StudioProgress.prototype.status=function(label){
      if(window.meterNode && window.meterNode!==this.meter)throw Error('Loader replaced');
      if(!modal.open)throw Error('Loader closed');
      window.meterNode=this.meter;
      window.logSteps.push(label);
      original.call(this,label);
    };
  });
  mode='stall';
  for(const host of ['youtube.com','kick.com','instagram.com','tiktok.com','x.com','twitch.tv','facebook.com','pinterest.com']){
    requests.length=0;
    await page.evaluate(host=>{
      window.logSteps=[];window.meterNode=null;
      begin({url:'https://'+host+'/i/status/123',title:host,duration:365,width:320,height:180,heights:[180]});
      start=0;end=365;
    },host);
    const download=page.waitForEvent('download');
    await page.click('#export');

    assert.equal((await download).suggestedFilename(),'ClipCut.mp4');
    await page.waitForSelector('#modal',{state:'hidden'});
    assert.deepEqual(requests,['lookup','server']);
    assert.ok(await page.evaluate(()=>media.video.duration>=365));
    const steps=await page.evaluate(()=>logSteps);
    assert.equal(steps[0],'Medya bağlantısı kuruluyor...');
    assert.ok(steps.includes('Uyumluluk modu ile klip hazırlanıyor...'));
    assert.equal(steps.at(-1),'Tamamlandı!');
  }
  console.log('Eight simulated CDN stalls, cancellation, continuous loader and automatic MP4 OK');
  assert.deepEqual(errors,[]);
  console.log(mobile?'mobile':'desktop','all formats direct, CORS+403 fallback, selected HLS segment OK');
  await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

