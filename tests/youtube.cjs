// Exercise the studio with simulated IFrame events and real browser MP4 decoding.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const mp4=execFileSync(process.env.FFMPEG||'ffmpeg',['-loglevel','error','-f','lavfi','-i',
  'testsrc2=size=160x90:rate=15','-t','8','-c:v','libx264','-g','15','-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1']);
async function run(browser,mobile){
  const page=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1280,height:840},
    isMobile:mobile,hasTouch:mobile});
  page.on('dialog',d=>{throw Error('Unexpected popup: '+d.type())});
  page.setDefaultTimeout(6000);
  const calls=[], errors=[];
  let cold=0;
  const url='https://www.youtube.com/watch?v=abcdefghijk';
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/*',route=>{
    const req=route.request(), u=new URL(req.url());
    if(u.pathname==='/api/reviews')return route.fulfill({json:{reviews:[],count:0}});
    if(u.pathname==='/iframe_api')return route.fulfill({contentType:'application/javascript',body:`
      window.YT={Player:class {
        constructor(frame,{events}){
          window.player=this;this.t=0;
          this.error=data=>events.onError({data});
          this.change=data=>events.onStateChange({data,target:this});
          queueMicrotask(()=>events.onReady({target:this}));
        }
        getCurrentTime(){return this.t}
        getDuration(){return 8}
        seekTo(t){this.t=t}
        playVideo(){this.change(1)}
        pauseVideo(){this.change(2)}
        mute(){} unMute(){} setPlaybackRate(){} destroy(){}
      }};
      onYouTubeIframeAPIReady();`});
    if(u.pathname.startsWith('/embed/'))return route.fulfill({contentType:'text/html',body:'Player'});
    if(u.hostname!=='192.0.2.17')return route.abort();
    if(u.pathname==='/api/preview'){
      const fresh=req.postDataJSON().retry===true;
      calls.push(fresh?'refresh':'initial');
      return route.fulfill({json:{kind:'video',url:'/api/pin-media/'+(fresh?'fresh':'expired')}});
    }
    if(u.pathname==='/api/pin-media/expired')return route.fulfill({status:403,body:''});
    if(u.pathname==='/api/pin-media/fresh')return route.fulfill({body:mp4,contentType:'video/mp4'});
    if(u.pathname==='/api/resolve')return route.fulfill({json:{url,duration:mobile?null:8,title:'Test',heights:[360,1080]}});
    if(u.pathname.startsWith('/api/'))calls.push(u.pathname);
    if(u.pathname==='/api/youtube-preview'){
      calls.push(req.postDataJSON().code);
      if(cold){
        const index=cold++;
        if(index>1)assert.equal(req.postDataJSON().previous,'cold'+(index-1));
        return route.fulfill({json:{kind:'video',url:'/api/youtube-media/cold'+index,
                                     fragmented:index===3,duration:8}});
      }
      return route.fulfill({json:{kind:'video',url:'/api/youtube-media/test'}});
    }
    if(u.pathname.startsWith('/api/youtube-media/cold')){
      if(!u.pathname.endsWith('3'))return route.fulfill({status:502,body:''});
      assert.equal(Number(u.searchParams.get('start')),2);
      return route.fulfill({body:mp4,contentType:'video/mp4'});
    }
    if(u.pathname==='/api/youtube-media/test')return route.fulfill({body:mp4,contentType:'video/mp4'});
    if(u.pathname.startsWith('/api/'))return route.abort();
    return route.fulfill({path:u.pathname==='/'?'static/index.html':u.pathname.slice(1)});
  });
  await require('./account_mock.cjs')(page);
    await page.goto('http://192.0.2.17:9000/');
  await page.fill('#url',url);await page.click('#load');
  await page.waitForFunction(()=>source.url && !modal.open);
  if(mobile){
    await page.tap('#play');
    await page.waitForFunction(()=>source.duration===8);
  }
  const strip=await page.locator('#strip').boundingBox();
  if(mobile)await page.touchscreen.tap(strip.x+strip.width/2,strip.y+10);
  else await page.mouse.click(strip.x+strip.width/2,strip.y+10);
  await page.waitForFunction(expected=>window.player && Math.abs(player.t-4)<0.1 && playing===expected,mobile);
  if(mobile)await page.tap('#play');
  const frame=new URL(await page.getAttribute('#remote iframe','src'));
  assert.equal(frame.searchParams.get('origin'),'http://192.0.2.17:9000');
  assert.equal(frame.hostname,'www.youtube.com');
  assert.equal(await page.getAttribute('#remote iframe','referrerpolicy'),'origin');
  for(const [name,v] of Object.entries({playsinline:1,modestbranding:1,rel:0,enablejsapi:1}))
    assert.equal(frame.searchParams.get(name),String(v));
  for(const [id,t] of [['start',2],['end',5]]){
    await page.fill('#'+id,String(t));await page.press('#'+id,'Enter');
    assert.equal(await page.evaluate(()=>player.t),t);
  }
  await page.click('#play');
  assert.equal(await page.evaluate(()=>player.t),2);
  await page.evaluate(()=>player.t=5.1);
  await page.waitForFunction(()=>!playing && position===5);
  await page.evaluate(()=>player.error(153));
  await page.waitForFunction(()=>preview.player && document.querySelector('#remote iframe').src.includes('youtube-nocookie.com'));
  await page.evaluate(()=>player.error(100));
  assert.deepEqual(calls,[]);
  for(const code of [101,150]){
    await page.click('#play');
    await page.waitForFunction(()=>preview?.player && playing);
    await page.evaluate(c=>{player.error(c);player.error(c)},code);
    await page.waitForFunction(()=>document.querySelector('#remote video')?.currentTime>=2);
    assert.deepEqual(calls.splice(0,2),['/api/youtube-preview',code]);
    assert.ok(calls.length && calls.every(path=>path==='/api/youtube-media/test'));
    await page.evaluate(()=>{pause();clearPreview();seek(2)});
    calls.length=0;
  }
  cold=1;
  // Discard the earlier intentional error 100 before checking the cold retry.
  await page.evaluate(()=>document.getElementById('toast').hidden=true);
  await page.click('#play');
  await page.waitForFunction(()=>preview?.player && playing);
  await page.evaluate(()=>player.error(101));
  await page.waitForFunction(()=>document.querySelector('#remote video')?.currentTime>0 && position>2);
  assert.equal(cold,4);
  assert.equal(await page.textContent('#total'),'00:00:08');
  assert.ok(await page.isHidden('#toast'));
  calls.length=0;
  await page.evaluate(()=>begin({url:'https://www.pinterest.com/pin/123456789/',duration:8,heights:[360]}));
  await page.click('#play');
  await page.waitForFunction(()=>document.querySelector('#remote video')?.currentTime>0);
  assert.deepEqual(calls,['initial','refresh']);
  assert.deepEqual(errors,[]);
  console.log(mobile?'Mobile':'Desktop','scrub, bounds, IFrame, 100/101/150/153 and expired URL passed');
  await page.close();
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{await run(browser,false);await run(browser,true)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
