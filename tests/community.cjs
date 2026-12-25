const {chromium}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  const base='http://localhost:9000';
  const server=require('node:child_process').spawn(process.argv[2]||'python',['-B','tests/auth_smoke.py'],{stdio:['pipe','pipe','inherit']});
  const queue=[];
  require('node:readline').createInterface({input:server.stdout}).on('line',s=>queue.shift()(JSON.parse(s)));
  async function bridge(route){
    const req=route.request(),u=new URL(req.url());
    if(u.origin!==base)return route.abort();
    const headers=Object.fromEntries(Object.entries(req.headers()).filter(([k])=>['content-type','x-clipcut','x-export'].includes(k)));
    const r=await new Promise(resolve=>{
      queue.push(resolve);
      server.stdin.write(JSON.stringify({path:u.pathname+u.search,method:req.method(),data:req.postData(),headers})+'\n');
    });
    await route.fulfill({...r,body:Buffer.from(r.body,'base64')});
  }
  const errors=[];
  try{
    const page=await browser.newPage({isMobile:!process.env.DESKTOP,hasTouch:!process.env.DESKTOP,viewport:{width:process.env.DESKTOP?1440:360,height:840}});
    page.setDefaultTimeout(6500);
    page.on('pageerror',e=>errors.push(e.message));
    await page.route("**/*",bridge);await page.goto(base);

    await page.waitForSelector('#reviewLogin');
    assert.equal(await page.locator('.banner:visible').count(),0);
    const snow=page.locator('body > canvas[aria-hidden=true]');
    if(!require('fs').existsSync('snow/snow.js'))assert.equal(await snow.count(),0);
    else{
    await snow.waitFor();
    const height=await snow.getAttribute('height');
    await page.setViewportSize({width:360,height:745});
    await page.evaluate(()=>window.scrollBy(0,180));
    await page.waitForTimeout(80);
    assert.equal(await snow.getAttribute('height'),height);
    await page.evaluate(()=>window.scrollTo(0,0));
    }
    for(const user of [null,{username:'a'.repeat(32),free_trims_remaining:1,pro:false}]){
      await page.evaluate(user=>Account.apply({user,limit:3}),user);
      for(const width of [320,340,360,375,390,401,430,540,601,651,740,768,810,970,1024,1366]){
        await page.setViewportSize({width,height:840});
        await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
        const issues=await page.evaluate(()=>{
          const issues=[];
          for(const q of ['.nav .brand,.nav button:not(#profileMenu button)','#platforms button','#linkForm .url,#load,#import','.controls button,.time','.times label','#ratios button','.heading>*','#starPicker button','.shareTools button','.settings>.fields>*,#export','#stage,.controls,.timeline','.platformCards li']){
            const boxes=[];
            for(const el of document.querySelectorAll(q)){
              const b=el.getBoundingClientRect();
              if(!b.width||!b.height)continue;
              if(b.x<-.5||b.right>innerWidth+1||(el.scrollWidth>el.clientWidth+2&&el.id!=='profileName'))issues.push([el.id||el.className,'overflow',el.scrollWidth,el.clientWidth,b.right]);
              for(const a of boxes)if(Math.min(b.right,a.right)-Math.max(a.left,b.left)>1&&Math.min(b.bottom,a.bottom)-Math.max(a.top,b.top)>1)issues.push([q,'collision']);
              boxes.push(b);
            }
          }
          if(document.querySelector('#rail').offsetHeight!==10)issues.push('rail');
          return issues;
        });
        assert.deepEqual(issues,[],'Layout at '+width+' px: '+JSON.stringify(issues));
      }
    }
    await page.evaluate(()=>Account.apply({user:null,limit:3,ads:{ad_client:'ca-pub-1234567890123456',ad_top:'99'}}));
    await page.click('#allowAds');
    assert.equal(await page.locator('.banner:visible').count(),0);
    await page.evaluate(()=>{const ad=document.querySelector('#banner-top');ad.dataset.adStatus='filled';ad.append(document.createElement('iframe'))});
    assert.equal(await page.locator('.banner:visible').count(),1);
    await page.evaluate(()=>document.querySelector('#banner-top').dataset.adStatus='unfilled');
    assert.equal(await page.locator('.banner:visible').count(),0);
    await page.evaluate(()=>{
      Object.defineProperty(navigator,'clipboard',{value:{writeText:async url=>window.copied=url}});
      Object.defineProperty(navigator,'share',{value:async data=>window.shared=data.url});
    });
    await page.click('#copyStudio');
    await page.click('#shareStudio');
    assert.deepEqual(await page.evaluate(()=>[window.copied,window.shared]),Array(2).fill('https://clip-cut.xyz'));
    await page.click('#faq summary');
    assert.equal(await page.locator('#faq details[open]').count(),1);
    assert.deepEqual(errors,[]);
    console.log('Responsive layout, consent, ad status, sharing, FAQ and snow OK');
  }finally{await browser.close();server.stdin.end()}
})().catch(e=>{console.error(e);process.exitCode=1});
