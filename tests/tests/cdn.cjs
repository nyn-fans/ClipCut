const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const fixture=execFileSync(process.env.FFMPEG||'ffmpeg',['-v','error','-f','lavfi','-i',
  'testsrc2=size=320x180:rate=12','-f','lavfi','-i','sine','-t','5','-c:v','libx264','-g','12','-c:a','aac',
  '-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1'],{maxBuffer:3e6});
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 for(const mobile of [false,true]){
  const page=await browser.newPage({isMobile:mobile,hasTouch:mobile,viewport:{width:mobile?360:1270,height:890}});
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
      return route.fulfill({body:fixture,contentType:'video/mp4'});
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
  assert.deepEqual(errors,[]);
  console.log(mobile?'mobile':'desktop','all formats direct, CORS+403 fallback, selected HLS segment OK');
  await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

