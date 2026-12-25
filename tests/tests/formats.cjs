const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    for(const mobile of [false,true]){
      const page=await browser.newPage({isMobile:mobile,hasTouch:mobile,viewport:{width:mobile?360:1300,height:900}});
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
        begin({url:'https://www.youtube.com/watch?v=abcdefghijk',title:'Test',duration:258,width:3840,height:2160,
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
          await page.click('#export');
          const a=page.locator('#modal a[download]');
          await a.waitFor();
          assert.ok((await a.getAttribute('download')).endsWith('.'+format));
          assert.deepEqual(await page.evaluate(()=>window.params),[format,0,258]);
          assert.equal(requests.at(-1).format,format);
          assert.ok(!('height' in requests.at(-1)));
          await page.click('#modal .cancel');
        }
      }
      assert.deepEqual(errors,[]);
      console.log(mobile?'mobile':'desktop','audio controls and file names OK');
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

