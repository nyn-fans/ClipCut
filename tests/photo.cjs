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

      page.setDefaultTimeout(4000);
      assert(await page.isVisible('#import span'));
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      for(const fmt of ['mp3','m4a','webm','mp4']){
        await page.selectOption('#format',fmt);
        assert.equal(await page.textContent('#exportText'),['mp3','m4a'].includes(fmt)?'Sesi İndir':'Klibi Oluştur ve İndir');
      }
      const url='https://tr.pinterest.com/pin/123456789/';
      await page.route('**/api/resolve',route=>route.fulfill({json:{kind:'image',url,images:[{url:'https://i.pinimg.com/originals/a.png',fallback:'/api/pin-media/example'}]}}));
      await page.route('**/api/pin-media/example',route=>route.fulfill({path:'static/CLIPCUTLOGO-96.png'}));
      if(!mobile)await page.route('https://i.pinimg.com/**',route=>route.fulfill({path:'static/CLIPCUTLOGO-96.png',headers:{'Access-Control-Allow-Origin':'*'}}));
      await page.fill('#url',url);
      await page.click('#load');
      await page.waitForSelector('#photoSave');
      assert(await page.isHidden('.studio'));
      const [file]=await Promise.all([page.waitForEvent('download'),page.click('#photoSave')]);
      assert.equal(file.suggestedFilename(),'ClipCut.png');
      assert(fs.readFileSync(await file.path()).equals(fs.readFileSync('static/CLIPCUTLOGO-96.png')));
      assert.deepEqual(errors,[]);
      console.log(mobile?'mobile relay OK':'desktop CDN OK');
      await page.close();
    }
  }finally{await browser.close()}
})();
