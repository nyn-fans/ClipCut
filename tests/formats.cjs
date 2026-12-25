const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    for(const mobile of [false,true]){
      const page=await browser.newPage({isMobile:mobile,hasTouch:mobile,viewport:{width:mobile?360:1300,height:900}});
  page.on('dialog',d=>{throw Error('Unexpected popup: '+d.type())});
      page.setDefaultTimeout(7000);
      const requests=[],errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      await page.route('**/*',route=>{
        const r=route.request(),u=new URL(r.url());
        if(u.hostname!=='localhost')return route.abort();
        if(u.pathname==='/api/direct')return route.fulfill({json:{tracks:[]}});
        if(u.pathname==='/api/range'){
          requests.push(r.postDataJSON());
          return route.fulfill({body:Buffer.alloc(512),contentType:'audio/mp4'});
        }
        const file=u.pathname==='/'?'static/index.html':u.pathname.slice(1);
        return file.startsWith('static/')&&fs.existsSync(file)?route.fulfill({path:file}):route.abort();
      });
      await require('./account_mock.cjs')(page);
    await page.goto('http://localhost:9000/');
      await page.evaluate(()=>{
        MediaTools.prewarm=()=>{};
        begin({url:'https://www.youtube.com/watch?v=abcdefghijk',title:'Test',duration:365,width:3840,height:2160,
          heights:[1080,2160,1440]});
        MediaTools.convert=async(blob,format,offset,length)=>{
          window.params=[format,offset,length];
          return new Blob([blob],{type:format==='mp3'?'audio/mpeg':'audio/mp4'});
        };
      });
      assert.equal(await page.inputValue('#format'),'mp4');
      for(const format of ['mp3','m4a','webm','mp4']){
        const audio=['mp3','m4a'].includes(format);
        await page.selectOption('#format',format);
        assert.equal(await page.isDisabled('#quality'),audio);
        assert.equal(await page.isDisabled('#ratios button:first-child'),audio);
        assert.equal(await page.inputValue('#quality'),'2160');
        if(audio){
          const saved=page.waitForEvent('download');
          await page.evaluate(()=>{
            window.states=[];
            const original=StudioProgress.prototype.status;
            StudioProgress.prototype.status=function(label){
              states.push([label,modal.open,this.meter===undefined||this.meter.isConnected]);
              original.call(this,label);
            };
          });
          await page.click('#export');
          assert.equal((await saved).suggestedFilename(),'ClipCut.'+format);
          await page.waitForSelector('#modal',{state:'hidden'});
          const states=await page.evaluate(()=>window.states);
          assert.ok(states.every(([,open,connected])=>open&&connected));
          assert.ok(states.some(([label])=>label==='Uyumluluk modu ile klip hazırlanıyor...'));
          assert.equal(states.at(-1)[0],'Tamamlandı!');
          const a=page.locator('#lastClip');
          await a.waitFor();
          assert.equal(await a.getAttribute('download'),'ClipCut.'+format);
          assert.deepEqual(await page.evaluate(()=>window.params),[format,0,365]);
          assert.equal(requests.at(-1).format,format);
          assert.ok(!('height' in requests.at(-1)));

        }
      }
      assert.deepEqual(errors,[]);
      console.log(mobile?'mobile':'desktop','audio controls and file names OK');
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

