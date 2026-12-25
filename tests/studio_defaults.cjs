// Offline desktop/mobile regression checks for the four studio defaults.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    for(const mobile of [false,true]){
      const page=await browser.newPage({isMobile:mobile,hasTouch:mobile,
        viewport:{width:mobile?391:1359,height:854},deviceScaleFactor:mobile?2:1});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/*',route=>{
        const u=new URL(route.request().url());
        const path=u.pathname==='/'?'static/index.html':u.pathname.slice(1);
        return u.hostname==='localhost' && path.startsWith('static/') && fs.existsSync(path)
          ?route.fulfill({path}):route.abort();
      });
      await require('./account_mock.cjs')(page);
    await page.goto('http://localhost:9000/');
      await page.evaluate(()=>landscape.ready);
      for(const [host,w,h,t,expected] of [
        ['www.youtube.com',3840,2160,258,1],['kick.com',2560,1440,15,1],
        ['instagram.com',1080,1920,3661,2],['tiktok.com',720,1280,258,2],['x.com',1280,720,91,1],
        ['facebook.com',1080,1080,15,3],['pinterest.com',1080,1350,258,4],
        ['www.twitch.tv',1920,1080,71,1],['www.youtube.com',1920,800,75,1]]){
        const result=await page.evaluate(async ([host,w,h,t])=>{
          begin({url:'https://'+host+'/watch?v=abcdefghijk',title:host,thumbnail:'/static/landscape.webp',
            duration:t,width:w,height:h,heights:[h,360,144,360]});
          const canvas=$('rail'),strip=$('strip');
          return [Array.from($('quality').options,o=>Number(o.value)),+$('quality').value,
            $('start').value,$('end').value,$('selection').style.right,
            [...$('ratios').children].findIndex(b=>b.getAttribute('aria-pressed')==='true'),
            canvas.getBoundingClientRect().right===strip.getBoundingClientRect().right,
            canvas.getBoundingClientRect().left===strip.getBoundingClientRect().left,
            canvas.clientHeight===10 && !strip.querySelector('canvas')];
        },[host,w,h,t]);
        assert.deepEqual(result,[[144,360,h],h,'00:00:00',new Date(t*1000).toISOString().slice(11,19),'0%',expected-1,true,true,true],host);
      }
      const state=await page.evaluate(()=>{
        begin({url:'https://www.youtube.com/watch?v=abcdefghijk',duration:null,heights:[720,1440]});
        LinkPreview.prototype.play=function(){this.events.duration(258.75,true)};
        playLink();
        const full=[end,$('end').value];
        $('ratios').children[2].click();
        adjust('end',70);
        preview?.events.dimensions(1080,1920);
        dimensions(1080,1920);
        const changed=[ratio,end];
        $('reset').click();
        return [...full,...changed,ratio,end];
      });
      assert.deepEqual(state,[258.75,'00:04:18',2,70,1,258.75]);
      assert.deepEqual(errors,[]);
      console.log(mobile?'Mobile':'Desktop','seven platforms, native preset, full duration, manual edits and strip coverage OK');
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

