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

      await page.evaluate(()=>Account.apply({user:{username:'Test',role:'user',pro:false,free_trims_remaining:3},limit:3,prices:{pass_14d:'11.99',pro_monthly:'8.95',pro_yearly:'59.99'}}));
      assert.equal(await page.locator('.price').nth(1).textContent(),'$8.95/ay');
      await page.evaluate(()=>Account.apply({user:Account.user,limit:3,prices:{pass_14d:'11.99',pro_monthly:'19.99',pro_yearly:'59.99'}}));
      assert.equal(await page.locator('#saving').textContent(),'Aylık plana göre %75 tasarruf');
      let calls=0;
      await page.route('**/api/payment/checkout',r=>{
        if(++calls===1)return r.fulfill({status:502,contentType:'text/html',body:'<!DOCTYPE html><html>Bad Gateway</html>'});
        if(calls===2)return r.fulfill({status:502,json:{error:'NOWPayments (HTTP 422) · Fatura tutarı doğrulanamadı.'}});
        assert.deepEqual(r.request().postDataJSON(),{plan:'pro_monthly',display_price:'19.99'});
        return r.fulfill({json:{order_id:'clipcut_2_pro_monthly_123',url:'https://nowpayments.io/payment/?iid=123'}});
      });
      await page.route('https://nowpayments.io/**',r=>r.fulfill({body:'Test checkout'}));
      await page.click('#upgradeButton');
      const note=page.locator('#offers .paymentNote');
      assert(await note.isVisible());
      assert.match(await note.innerText(),/USDT \(TRC20\)/);
      assert(await page.evaluate(()=>document.querySelector('#upgrade').scrollWidth<=document.querySelector('#upgrade').clientWidth));
      if(!mobile)assert(await note.evaluate(el=>el.offsetHeight<=Math.ceil(parseFloat(getComputedStyle(el).lineHeight))));
      await page.click('[data-plan=pro_monthly]');
      await page.waitForFunction(()=>document.querySelector('#checkoutStatus').textContent.includes('HTTP 502'));
      await page.click('[data-plan=pro_monthly]');
      await page.waitForFunction(()=>document.querySelector('#checkoutStatus').textContent.includes('Fatura tutarı'));
      await page.click('[data-plan=pro_monthly]');
      await page.waitForURL('https://nowpayments.io/payment/?iid=123');
      let checks=0;
      await page.route('**/api/payment/status',r=>{
        assert.equal(r.request().postDataJSON().order_id,'clipcut_2_pro_monthly_123');
        return r.fulfill({json:{active:++checks>1}});
      });
      await page.goto('http://localhost:9000/?payment=success');
      await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('Ödemeniz alındı'));
      assert.equal(checks,2);
      assert.deepEqual(errors,[]);
      console.log(mobile?'mobile checkout OK':'desktop checkout OK');
      await page.close();
    }
  }finally{await browser.close()}
})();
