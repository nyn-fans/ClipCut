// Requires Chrome, Playwright and FFprobe. Routes are simulated, encoding is real.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');

async function fixture(codec) {
  const canvas = document.createElement('canvas');
  canvas.width = 320;
  canvas.height = 180;
  const stream = canvas.captureStream(20);
  const audio = new AudioContext();
  await audio.resume();
  const oscillator = audio.createOscillator();
  const target = audio.createMediaStreamDestination();
  oscillator.connect(target);
  oscillator.start();
  stream.addTrack(target.stream.getAudioTracks()[0]);
  const recorder = new MediaRecorder(stream, {mimeType:'video/mp4;codecs='+codec+',mp4a.40.2'});
  const chunks = [];
  recorder.ondataavailable = e => chunks.push(e.data);
  const done = new Promise((resolve,reject) => {
    recorder.onstop = resolve;
    recorder.onerror = reject;
  });
  recorder.start();
  for(let i=0;i<25;i++){
    landscape(canvas.getContext('2d'),i);
    await new Promise(resolve=>setTimeout(resolve,50));
  }
  recorder.stop();
  await done;
  oscillator.stop();
  await audio.close();
  stream.getTracks().forEach(t=>t.stop());
  return Array.from(new Uint8Array(await new Blob(chunks).arrayBuffer()));
}

async function main() {
  const browser = await chromium.launch({channel:'chrome',headless:true,args:['--disable-gpu','--disable-background-timer-throttling','--disable-renderer-backgrounding']});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
  page.on('dialog',d=>{throw Error('Unexpected popup: '+d.type())});
    page.setDefaultTimeout(15000);
    const fetched = [];
    const errors = [];
    const backgroundRequests=[];
    let memoryErrors=0;
    page.on('console',msg=>{if(msg.text()==='simulated WASM memory error')memoryErrors++;});
    page.on('pageerror', error=>errors.push(error.message));
    let file, releaseRange;
    await page.route('**/*',async route=>{
      const url = new URL(route.request().url());
      if(url.hostname!=='localhost'||url.pathname==='/static/encoder.js')backgroundRequests.push(url.href);
      if(url.hostname==='cdn.jsdelivr.net' && url.pathname.endsWith('/hls.min.js')){
        return route.fulfill({contentType:'application/javascript',body:`
          window.Hls=class {
            static Events={ERROR:'error',MANIFEST_PARSED:'parsed'};
            static isSupported(){return true}
            constructor(options){this.options=options;this.events={}}
            on(name,handler){this.events[name]=handler}
            loadSource(){}
            attachMedia(){
              this.levels=[{height:360,bitrate:400000},{height:1080,bitrate:4000000},
                           {height:1080,bitrate:3000000},{height:720,bitrate:2000000}];
              queueMicrotask(()=>this.events.parsed());
            }
            startLoad(){
              window.firstLoad ??= [this.options.autoStartLoad,this.options.capLevelToPlayerSize,
                this.startLevel,this.currentLevel,this.nextLevel,this.loadLevel];
              this.events.error(null,{fatal:true});
            }
            destroy(){}
          };`});
      }
      if(url.hostname==='cdn.jsdelivr.net' && url.pathname.endsWith('/ffmpeg-core.js')){
        return route.fulfill({contentType:'application/javascript',body:`
          self.createFFmpegCore=async()=>({
            FS:{unlink(){},writeFile(){}},
            exec(){
              console.log('simulated WASM memory error');
              throw new WebAssembly.RuntimeError('memory access out of bounds');
            }
          });`});
      }
      if (url.hostname==='www.youtube.com' && url.pathname==='/iframe_api') {
        return route.fulfill({contentType:'application/javascript',body:`
          window.YT={Player:class {
            constructor(frame,{events}) {
              this.time=0;
              this.change=data=>events.onStateChange({data,target:this});
              queueMicrotask(()=>events.onReady({target:this}));
            }
            seekTo(t){this.time=t}
            getCurrentTime(){return this.time}
            playVideo(){this.change(1)}
            pauseVideo(){this.change(2)}
            destroy(){} mute(){} unMute(){} setPlaybackRate(){}
          }};
          onYouTubeIframeAPIReady();`});
      }
      if(url.hostname==='www.youtube-nocookie.com')return route.fulfill({contentType:'text/html',body:'<p>Player</p>'});
      if(url.hostname==='www.tiktok.com')return route.fulfill({contentType:'text/html',body:`
        <script>
          const send=(type,value)=>parent.postMessage({'x-tiktok-player':true,type,value},'http://localhost:9000');
          onmessage=({data})=>{
            if(data.type==='play'){send('onStateChange',1);send('onCurrentTime',{currentTime:1,duration:17.25});}
            if(data.type==='pause')send('onStateChange',2);
          };
          send('onPlayerReady');
        </script>`});
      if(url.hostname==='preview.example.org'||url.pathname==='/api/pin-media/test'){
        if(url.pathname==='/missing.mp4')return route.fulfill({status:403,body:''});
        if(url.pathname==='/missing.m3u8')return route.abort();
        return route.fulfill({body:file,contentType:'video/mp4'});
      }
      if(url.hostname!=='localhost')return route.abort();
      if(url.pathname==='/api/preview'){
        const data=route.request().postDataJSON();
        assert.deepEqual(Object.keys(data),['url']);
        if(data.url.includes('kick.com'))return route.fulfill({status:422,json:{error:'Önizleme kullanılamıyor.'}});
        if(data.url.includes('pinterest.com'))return route.fulfill({json:{
          kind:'video',url:'https://preview.example.org/missing.mp4',alternatives:[
            {kind:'hls',url:'/api/pin-media/missing'},
            {kind:'video',url:'/api/pin-media/test'}
          ]}});
        return route.fulfill({json:{kind:'video',url:'https://preview.example.org/video.mp4'}});
      }
      if(url.pathname==='/api/resolve'){
        const link=route.request().postDataJSON().url;
        if(!link.includes('youtube.com'))return route.fulfill({json:{url:link,title:'Önizleme',duration:null,heights:[144]}});
        return route.fulfill({json:{
        url:'https://www.youtube.com/watch?v=3DcoC8p9az8',title:'Deneme videosu',duration:100,
        heights:[720,1440,240,480,2160,0,144,540,'360',1080,720]
        }});
      }
      if(url.pathname==='/api/range'){
        fetched.push(route.request().postDataJSON());
        // Hold the first Instagram transfer open so cancellation cannot race encoding.
        if(route.request().postDataJSON().url.includes('instagram.com'))
          await new Promise(resolve=>{releaseRange=resolve});
        if(route.request().postDataJSON().url.includes('pinterest.com'))
          return route.fulfill({body:file,contentType:'video/mp4',headers:{'X-ClipCut-Start':'0'}});
        return route.fulfill({body:file,contentType:'video/mp4'});
      }
      const local = url.pathname==='/'?'static/index.html':url.pathname.slice(1);
      return fs.existsSync(local)?route.fulfill({path:local}):route.abort();
    });
    await require('./account_mock.cjs')(page);
    await page.goto('http://localhost:9000/');
    // Opening the studio requires only same-origin assets, with no encoder.
    assert.ok(await page.isEnabled('#export'));
    for(const id of ['art']){
      assert.equal(await page.evaluate(id=>document.getElementById(id).getContext('2d').getImageData(20,20,1,1).data[3],id),255);
    }
    assert.deepEqual(backgroundRequests,[]);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.equal(await page.locator('html').getAttribute('lang'),'tr');
    assert.equal(await page.textContent('.brand'),'ClipCut');
    assert.equal(await page.locator('.brand span,#freeBadge svg').count(),0);
    assert.equal(await page.textContent('#freeBadge'),'Kalan Ücretsiz Hak: 3/3');
    assert.ok(await page.evaluate(()=>{
      const logo=document.querySelector('.brand img');
      return logo.naturalWidth===96 && logo.width===logo.height &&
        logo.src===document.querySelector('link[rel=icon]').href && logo.src.includes('CLIPCUTLOGO');
    }));
    assert.equal(await page.textContent('#ratios [aria-pressed="true"]'),'16:9');
    assert.ok(await page.evaluate(()=>Array.from(document.querySelectorAll('#ratios button')).every(b=>b.scrollWidth<=b.clientWidth)));
    assert.equal(await page.locator('.times svg,#keys,.under').count(),0);
    assert.equal(await page.textContent('#export'),'Klibi Oluştur ve İndir');
    assert.equal(await page.textContent('#proCta'),"Pro'ya Yükselt");
    assert.equal(await page.locator('header .status').count(),0);
    await page.tap('#proCta');
    assert.ok(await page.isVisible('#upgrade[open]'));
    assert.equal(await page.textContent('#checkoutStatus'),'');
    assert.equal(await page.textContent('label[for=promoCode]'),'Promosyon');
    assert.equal(await page.getAttribute('#promoCode','placeholder'),'Promosyon');
    await page.tap('#upgradeClose');
    assert.deepEqual(await page.locator('#platforms button').allTextContents(),['YouTube','Kick','Instagram','TikTok','X','Twitch','Facebook','Pinterest']);
    for (const tab of await page.locator('#platforms button').all()) {
      await tab.tap();
      assert.equal(await tab.getAttribute('aria-pressed'),'true');
      const name=await tab.getAttribute('data-name');
      if(name==='Facebook'||name==='Pinterest'){
        assert.ok((await page.getAttribute('#url','placeholder')).includes(name==='Facebook'?'fb.watch/':'pin.it/'));
      }
    }
    for(const [link,platform] of [['clips.twitch.tv/SampleSlug','Twitch'],['fb.watch/Ab_c1/','Facebook'],['pin.it/Ab34','Pinterest'],
        ['tr.pinterest.com/pin/123/','Pinterest'],['m.facebook.com/watch?v=123','Facebook']]){
      await page.fill('#url',link);
      assert.equal(await page.inputValue('#url'),'https://'+link);
      assert.equal(await page.textContent('#platforms button[aria-pressed="true"]'),platform);
    }
    await page.fill('#url','');
    assert.equal(await page.locator('.banner ins.adsbygoogle[data-ad-client][data-ad-slot]:empty').count(),2);
    assert.equal(await page.textContent('#remaining'),'3/3');
    await page.tap('#upgradeButton');
    assert.ok(await page.isVisible('#upgrade[open]'));
    assert.deepEqual(await page.locator('.plan h3').allTextContents(),['2 Haftalık Geçiş','Pro Aylık','Pro Yıllık']);
    assert.deepEqual(await page.locator('.price').allTextContents(),['$11.99','$19.99/ay','$59.99/yıl']);
    assert.equal(await page.textContent('.annual .bestValue'),'En İyi Değer');
    const checkoutRequests=[];
    await page.route('**/api/payment/checkout',route=>{
      checkoutRequests.push(route.request().postDataJSON().plan);
      return route.fulfill({status:503,json:{error:'Test checkout'}});
    });
    for (const plan of await page.locator('.plan').all()) {
      await plan.locator('button').tap();
      assert.equal(await plan.locator('button').getAttribute('aria-pressed'),'true');
      assert.equal(await page.locator('[data-plan][aria-pressed=true]').count(),1);
      await page.waitForFunction(()=>document.getElementById('checkoutStatus').textContent==='Test checkout');
      assert.equal(checkoutRequests.at(-1),await plan.locator('button').getAttribute('data-plan'));
      assert.ok(await page.isHidden('#proBadge'));
    }
    await page.fill('#promoCode','invalid');
    await page.press('#promoCode','Enter');
    await page.waitForSelector('#promoError');
    assert.equal(await page.locator('.banner:visible').count(),0);
    await page.keyboard.press('Escape');
    assert.ok(await page.evaluate(()=>document.activeElement.id==='upgradeButton'));
    for (const link of await page.locator('#policies a').all()) {
      await link.tap();
      await page.waitForSelector('#policy[open]');
      assert.equal(await page.textContent('#policyTitle'),await link.textContent());
      assert.ok(await page.locator('#policyText h3').count() >= 3);
      assert.ok(await page.evaluate(()=>document.activeElement.id==='policyTitle'));
      const before = await page.textContent('#now');
      await page.keyboard.press('ArrowRight');
      assert.equal(await page.textContent('#now'),before);
      await page.keyboard.press('Tab');
      assert.ok(await page.evaluate(()=>document.activeElement.id==='policyClose'));
      await page.keyboard.press('Escape');
      await page.waitForFunction(()=>!location.hash);
      assert.ok(await link.evaluate(el=>document.activeElement===el));
    }
    await page.click('#load');
    assert.equal(await page.textContent('#toast'),'Geçerli bir video bağlantısı girin.');
    await page.tap('#help');
    assert.equal(await page.textContent('#modal h2'),'Nasıl kullanılır?');
    await page.tap('dialog .close');
    await page.tap('#export');
    assert.deepEqual(await page.locator('.job li').evaluateAll(rows=>rows.map(row=>row.lastChild.textContent)),
      ['Seçilen aralık alınıyor','Video ve ses işleniyor','MP4 dosyası hazırlanıyor']);
    await page.waitForFunction(()=>Number(document.querySelector('.meter')?.getAttribute('aria-valuenow'))>0);
    assert.match(await page.textContent('.percent'),/^%\d{1,2}$/);
    await page.tap('#modal .cancel');
    assert.equal(await page.textContent('#remaining'),'3/3');
    const loadLink=async link=>{
      await page.fill('#url',link);
      await page.tap('#load');
      await page.waitForFunction(url=>source.url===url && !document.querySelector('#modal').open,link);
    };
    assert.deepEqual(backgroundRequests,[]);
    const coreRequest=page.waitForRequest(r=>r.url().endsWith('/ffmpeg-core.js'));
    // Simulate metadata and player measurements on either side of the API limit.
    await page.evaluate(()=>{
      begin({url:'https://www.pinterest.com/pin/123/',duration:5.04,heights:[720]});
      seek(5.04);
    });
    for(const id of ['#now','#total','#duration'])assert.equal(await page.textContent(id),'00:00:05');
    assert.equal(await page.inputValue('#end'),'00:00:05');
    assert.equal(await page.evaluate(()=>end),5.04);
    await page.fill('#end','6');
    await page.press('#end','Enter');
    assert.equal(await page.evaluate(()=>end),5.04);
    assert.equal(await page.inputValue('#end'),'00:00:05');
    await loadLink('https://kick.com/test/clips/clip_abc');
    await coreRequest;
    assert.equal(fetched.length,0);
    await page.tap('#stage');
    await page.waitForSelector('#toast:not([hidden])');
    assert.equal(await page.textContent('#toast'),'Önizleme kullanılamıyor.');
    await loadLink('https://www.tiktok.com/@example/video/7151234567891234567');
    assert.ok(await page.isDisabled('#export'));
    await page.tap('#play');
    await page.waitForFunction(()=>document.querySelector('#now').textContent==='00:00:01');
    assert.equal(await page.inputValue('#end'),'00:00:17');
    assert.equal(await page.textContent('#total'),'00:00:17');
    assert.ok(await page.isEnabled('#export'));
    await page.tap('#play');
    assert.ok(await page.isDisabled('#speed'));
    assert.equal(fetched.length,0);
    assert.equal(await page.textContent('#remaining'),'3/3');
    let remaining = 3;
    for(const codec of ['avc1.42E01E','vp9','av01.0.05M.08']){
      file = Buffer.from(await page.evaluate(fixture,codec));
      if(remaining===3){
        await page.evaluate(()=>{
          const original=HTMLMediaElement.prototype.canPlayType;
          HTMLMediaElement.prototype.canPlayType=function(type){
            return type==='application/vnd.apple.mpegurl'?'maybe':original.call(this,type);
          };
        });
        for(const link of ['https://www.facebook.com/reel/123','https://www.pinterest.com/pin/123/']){
          await loadLink(link);
          assert.ok(await page.isDisabled('#export'));
          await page.tap('#center');
          await page.waitForFunction(()=>document.querySelector('#remote video')?.currentTime>0);
          assert.equal(await page.evaluate(()=>document.querySelector('#remote video').currentSrc),
            link.includes('pinterest')?'http://localhost:9000/api/pin-media/test':'https://preview.example.org/video.mp4');
          assert.ok(await page.isHidden('#toast'));
          await page.tap('#play');
          assert.ok(await page.isEnabled('#export'));
          assert.ok(await page.evaluate(()=>document.querySelector('#remote video').paused));
          assert.equal(fetched.length,0);
          assert.equal(await page.textContent('#remaining'),'3/3');
        }
        assert.deepEqual(await page.evaluate(()=>window.firstLoad),[false,false,1,1,1,1]);
        assert.deepEqual(await page.evaluate(()=>{
          begin({url:source.url,duration:6,heights:[144]});
          const original=LinkPreview.prototype.play;
          LinkPreview.prototype.play=function(){this.events.duration(5.04,true);this.events.time(5.04)};
          try{
            playLink();
            const values=[end,$('now').textContent,$('total').textContent,$('end').value];
            preview.events.duration(6.1,true);
            return [...values,end];
          }finally{LinkPreview.prototype.play=original;clearPreview();}
        }),[5.04,'00:00:05','00:00:05','00:00:05',6]);
        await loadLink('https://www.instagram.com/reel/abcdef/');
        assert.ok(await page.isEnabled('#speed'));
        assert.ok(await page.isDisabled('#export'));
        await page.tap('#center');
        await page.waitForFunction(()=>document.querySelector('#remote video')?.currentTime>0);
        await page.tap('#remote video');
        const measured=await page.evaluate(()=>document.querySelector('#remote video').duration);
        assert.equal(await page.inputValue('#end'),'00:00:'+String(Math.floor(measured)).padStart(2,'0'));
        assert.ok(await page.isEnabled('#export'));
        assert.ok(await page.isHidden('#durationHint'));
        assert.ok(await page.evaluate(()=>document.querySelector('#remote video').paused));
        await page.tap('#play');
        await page.waitForFunction(()=>!document.querySelector('#remote video').paused);
        await page.tap('#play');
        assert.ok(await page.evaluate(()=>document.querySelector('#remote video').paused));
        assert.equal(fetched.length,0);
        assert.ok(await page.isHidden('#modal'));
        const requestStarted=page.waitForRequest(r=>r.url().endsWith('/api/range'));
        await page.tap('#export');
        await requestStarted;
        await page.tap('#modal .cancel');
        releaseRange();
        const request=fetched.shift();
        assert.equal(request.previewDuration,measured);
        assert.equal(request.end,measured);
        assert.equal(await page.textContent('#remaining'),'3/3');
      }
      for(const link of ['youtu.be/3DcoC8p9az8?si=test','youtube.com/shorts/3DcoC8p9az8','m.youtube.com/watch?v=3DcoC8p9az8']){
        await page.fill('#url',link);
        assert.equal(await page.inputValue('#url'),'https://'+link);
        assert.equal(await page.textContent('#platforms button[aria-pressed="true"]'),'YouTube');
      }
      await page.fill('#url','https://www.youtube.com/watch?v=3DcoC8p9az8&list=RDMM3DcoC8p9az8&start_radio=1');
      const loaded = page.waitForResponse(r=>r.url().endsWith('/resolve'));
      await page.click('#load');
      await loaded;
      await page.waitForFunction(()=>!document.querySelector('dialog').open && document.querySelector('#start').value==='00:00:00');
      assert.equal(await page.inputValue('#url'),'https://www.youtube.com/watch?v=3DcoC8p9az8');
      assert.deepEqual(await page.locator('#quality option').evaluateAll(rows=>rows.map(row=>Number(row.value))),
        [144,240,360,480,540,720,1080,1440,2160]);
      assert.equal(await page.inputValue('#quality'),'2160');
      assert.equal(await page.inputValue('#end'),'00:01:40');
      assert.equal(await page.textContent('#quality option:last-child'),'4K (2160p)');
      for(const [id,seconds] of [['start','00:01:10'],['end','00:01:11']]){
        await page.fill('#'+id,seconds);
        await page.press('#'+id,'Enter');
      }
      await page.selectOption('#quality','144');
      await page.tap('#ratios button:nth-child(3)');
      await page.click('#play');
      await page.waitForSelector('#remote iframe');
      await page.waitForFunction(()=>document.querySelector('#stage').getAttribute('aria-busy')==='false');
      await page.tap('#play');
      assert.equal(await page.getAttribute('#play','aria-label'),'Önizlemeyi oynat');
      assert.equal(await page.textContent('#now'),'00:01:10');
      assert.ok(await page.isHidden('#modal'));
      assert.equal(fetched.length,3-remaining);
      assert.equal(await page.textContent('#remaining'),remaining+'/3');
      const autoSave=page.waitForEvent('download');
      await page.tap('#export');
      await page.waitForSelector('#modal',{state:'hidden'});
      assert.equal((await autoSave).suggestedFilename(),'ClipCut.mp4');
      assert.equal(await page.textContent('#remaining'),--remaining+'/3');
      assert.equal(await page.isVisible('#upgrade'),remaining===0);
      const saved = page.waitForEvent('download');
      await page.tap(remaining===0?'#readyClip a[download]':'#lastClip');
      const fileDownload = await saved;
      assert.equal(fileDownload.suggestedFilename(),'ClipCut.mp4');
      const filename = await fileDownload.path();
      if (remaining===0) {
        await page.tap('#upgradeClose');
        assert.ok(await page.isVisible('#lastClip'));
      }
      const probe = process.env.FFPROBE || 'ffprobe';
      const data = JSON.parse(execFileSync(probe,['-v','error','-show_streams','-of','json',filename]));
      const video = data.streams.find(s=>s.codec_type==='video');
      assert.deepEqual([video.codec_name,video.width,video.height],['h264',144,144]);
      assert.ok(data.streams.some(s=>s.codec_name==='aac'));
      assert.ok(Math.abs(Number(video.duration)-1)<.25, codec+' exported '+video.duration+'s for a 1s clip');
      assert.equal(await page.textContent('#remaining'),remaining+'/3');
      await page.setInputFiles('#file',{name:'roundtrip.mp4',mimeType:'video/mp4',buffer:fs.readFileSync(filename)});
      await page.waitForFunction(()=>document.querySelector('#movie').videoWidth===144);
      console.log(codec,'→ H.264/AAC crop, trim and reimport passed');
    }
    assert.deepEqual(fetched.map(v=>[v.start,v.end,v.height]),Array(3).fill([70,71,144]));
    assert.ok(memoryErrors>=3,'Expected native recovery from worker allocation errors');
    assert.ok(fetched.every(v=>v.url==='https://www.youtube.com/watch?v=3DcoC8p9az8'));
    await page.reload();
    await page.waitForFunction(()=>document.getElementById('remaining').textContent==='0/3');
    assert.ok(await page.isVisible('#usageNote'));
    await page.tap('#export');
    await page.waitForSelector('#upgrade[open]');
    await page.fill('#promoCode','CLIPCUTPRO');
    await page.tap('#promoForm button');
    await page.waitForSelector('#unlock');
    assert.ok(await page.isHidden('#proBadge'));
    await page.waitForSelector('#proActive');
    await page.tap('#proDone');
    await page.reload();
    await page.waitForSelector('#proBadge');
    assert.equal(await page.textContent('#proBadge'),'PRO Aktif');
    assert.ok(await page.isHidden('#proCta'));
    assert.ok(await page.isHidden('#freeBadge'));
    assert.equal(await page.locator('.banner:visible').count(),0);
    assert.equal(await page.evaluate(()=>localStorage.getItem('clipcut.proTest')),null);
    assert.deepEqual(errors,[]);
    await loadLink('https://www.pinterest.com/pin/123/');
    await page.tap('#center');
    await page.waitForFunction(()=>document.querySelector('#remote video')?.currentTime>0);
    await page.tap('#play');
    await page.evaluate(()=>{
      start=0.25; end=1;
      const encode=MediaTools.encode;
      MediaTools.encode=(opts,signal)=>{
        window.trimTimes=[opts.start,opts.duration];
        return encode(opts,signal);
      };
    });
    await page.tap('#export');
    await page.waitForSelector('#lastClip');
    assert.deepEqual(await page.evaluate(()=>window.trimTimes),[0.25,0.75]);
    assert.deepEqual(errors,[]);
    console.log('Pinterest proxy playback and client-side offset passed');
    console.log('Policies, pricing, third download, account gate and Pro passed');
  } finally {
    await browser.close();
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});


