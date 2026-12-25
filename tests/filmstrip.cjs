const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const fixture=execFileSync(process.env.FFMPEG||'ffmpeg',['-v','error','-f','lavfi','-i',
  'testsrc2=size=320x180:rate=12','-t','12','-c:v','libx264','-g','12','-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1'],{maxBuffer:4e6});
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 for(const mobile of [false,true]){
  const page=await browser.newPage({isMobile:mobile,hasTouch:mobile,viewport:{width:mobile?375:1290,height:860}});
  page.setDefaultTimeout(9000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const req=route.request(), u=new URL(req.url());
    if(u.hostname!=='localhost')return route.abort();
    if(u.pathname==='/api/resolve'){
      const {platform,url}=req.postDataJSON();
      assert.equal(platform,'Twitch');
      return route.fulfill({json:{url,title:'Test',heights:[720,360,1080],duration:12,width:1920,height:1080}});
    }
    if(u.pathname==='/api/preview')return route.fulfill({json:{kind:'video',url:'/api/pin-media/demo'}});
    if(u.pathname==='/api/pin-media/demo'){
      const range=req.headers().range?.match(/bytes=(\d+)-(\d*)/);
      const start=range?+range[1]:0,end=range?.[2]?+range[2]:fixture.length-1;
      return route.fulfill({status:range?206:200,contentType:'video/mp4',body:fixture.subarray(start,end+1),
        headers:{'Accept-Ranges':'bytes',...(range?{'Content-Range':'bytes '+start+'-'+end+'/'+fixture.length}:{})}});
    }
    const file=u.pathname==='/'?'static/index.html':u.pathname.slice(1);
    return file.startsWith('static/')&&fs.existsSync(file)?route.fulfill({path:file}):route.abort();
  });
  await page.goto('http://localhost:9000/');
  for(const width of mobile?[320,375,520,651,768,375]:[961,1024,1151,1290]){
    await page.setViewportSize({width,height:860});
    const fits=await page.evaluate(()=>{
      const buttons=[...document.querySelectorAll('#platforms button')];
      return buttons.every(b=>b.getBoundingClientRect().right<=$('import').getBoundingClientRect().left+1
        && b.scrollWidth<=b.clientWidth+1 && b.getBoundingClientRect().bottom<=$('platforms').getBoundingClientRect().bottom+1);
    });
    assert.ok(fits,'tabs overflow at '+width);
  }
  await page.click('[data-name=Twitch]');
  assert.match(await page.getAttribute('#url','placeholder'),/twitch\.tv/);
  await page.fill('#url','https://clips.twitch.tv/Example');
  await page.click('#load');
  await page.waitForFunction(()=>source.url&&!modal.open);
  await page.click('#play');
  await page.waitForFunction(()=>playing && position>0);
  await page.waitForFunction(()=>{
    const c=$('frames'),ctx=c.getContext('2d'),hashes=[];
    for(let i=0;i<9;i++){
      const bytes=ctx.getImageData(Math.round((i+.5)*c.width/9)-7,0,14,c.height).data;
      hashes.push(bytes.reduce((s,n)=>s+n,0));
    }
    return hashes.every(Boolean)&&new Set(hashes).size>=7;
  });
  async function drag(id,to){
    const b=await page.locator('#strip').boundingBox(), h=await page.locator('#'+id).boundingBox();
    const x=id==='frames'?b.x+.41*b.width:h.x+h.width/2, y=b.y+b.height/2;
    await page.mouse.move(x,y);await page.mouse.down();await page.mouse.move(b.x+b.width*to,y,{steps:5});await page.mouse.up();
  }
  for(const [id,to] of [['frames',.54],['left',.17],['right',.9]]){
    await drag(id,to);
    await page.waitForFunction(()=>playing && !$('remote').querySelector('video').paused && !drag);
  }
  await page.click('#play');await drag('frames',.38);
  assert.ok(await page.evaluate(()=>!playing && $('remote').querySelector('video').paused));
  assert.deepEqual(errors,[]);
  console.log(mobile?'mobile':'desktop','Twitch MP4, nine frames, playback, handles and paused scrubbing OK');
  await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

