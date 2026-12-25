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
    if(process.env.TEST_MAIL==='1'){
      const url=process.env.OTP_PANEL?'/nyn':'/';
      if(url==='/nyn'){
        await page.goto(base+url);
        await page.fill('[name=login]','Noyan');
        await page.fill('[name=password]','only a fixture');
        await page.click('#enter button');
      }else if(process.env.OTP_MAIN){
        await page.click('#signIn');
        await page.fill('[name=login]','Noyan');
        await page.fill('[name=password]','only a fixture');
        await page.click('#authSubmit');
      }else{
        await page.click('#signUp');
        for(const [k,v] of Object.entries({username:'tester123',email:'tester@example.com',register_password:'Example8',confirm_password:'Example8'}))
          await page.fill('#credentials [name='+k+']',v);
        await page.getByText('Doğrulama Kodu Gönder',{exact:true}).click();
      }
      const submit=url==='/'?'#authSubmit':'#enter button';
      await page.fill('[name=otp]','123456');
      await page.click(submit);
      await page.waitForSelector('text=Doğrulama kodu yanlış');
      await page.fill('[name=otp]','012345');
      await page.click(submit);
      await page.waitForSelector(url==='/'?'#profileName':'#events td');
      assert.deepEqual(errors,[]);
      console.log('OTP OK',url,!!process.env.OTP_MAIN);
      return;
    }
    await page.click('#export');
    await page.waitForSelector('#auth[open]');
    await page.click('#auth [data-view=register]');
    for(const [k,v] of Object.entries({username:'tester123',email:'tester@example.com',register_password:'Example8',confirm_password:'Example9'}))
      await page.fill('#credentials [name='+k+']',v);
    assert.equal(await page.locator('#credentials [name=full_name]').count(),0);
    assert.deepEqual(await page.locator('#credentials label:visible').allTextContents(),
      ['Kullanıcı adı','E-posta','Şifre','Tekrar şifre']);
    assert.equal(await page.locator('#credentials input[type=password]:enabled[minlength="8"]').count(),2);
    for(const field of ['register_password','confirm_password']){
      await page.fill('[name='+field+']','1234567');
      await page.click('#authSubmit');
      assert.match(await page.textContent('#authMessage'),/en az 8 karakter/);
      await page.fill('[name='+field+']',field==='register_password'?'Example8':'Example9');
    }
    await page.click('#authSubmit');
    assert.match(await page.textContent('#authMessage'),/Şifreler eşleşmiyor/);
    await page.fill('[name=confirm_password]','Example8');
    await page.click('#authSubmit');
    await page.waitForSelector('#profileName');
    assert.equal(await page.textContent('#profileName'),'tester123');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.evaluate(async()=>{
      const t=await Account.begin();
      await Account.finish(t,true,{format:'MP4',platform:'Twitch',resolution:2160,duration:258});
    });
    await page.click('#upgradeButton');
    await page.fill('#promoCode','CLIPCUTPRO');
    await page.click('#promoForm button');
    await page.waitForSelector('#proActive');
    await page.click('#proDone');
    await page.reload();
    await page.waitForSelector('#proBadge');
    await page.click('[data-score="4"]');
    const review='<img src=x onerror=alert(1)> Çok güzel!';
    await page.fill('#reviewText',review);
    await page.click('#reviewForm button[type=submit]');
    await page.waitForSelector('#reviewList .reviewPro');
    assert.equal(await page.textContent('#reviewList article p'),review);
    assert.equal(await page.locator('#reviewList img').count(),0);
    assert.equal(await page.isVisible('#reviewForm'),false);
    await page.goto(base+'/nyn');
    await page.fill('[name=login]','Noyan');
    await page.fill('[name=password]','fixture-only-admin');
    await page.click('#enter button');
    await page.fill('[name=new_password]','my new password');
    await page.click('#enter button');
    await page.waitForSelector('#events td');
    assert.equal(await page.locator('article strong').first().textContent(),'2');
    await page.click('[data-tab=reviews]');
    await page.waitForSelector('.reviewRow');
    assert.equal(await page.textContent('.reviewRow p'),review);
    assert.equal(await page.locator('.reviewRow img').count(),0);
    await page.click('.reviewRow button');
    await page.waitForSelector('.reviewRow',{state:'detached'});
    assert.equal((await page.evaluate(()=>ccRequest('reviews'))).total,0);
    for(const tab of ['overview','members','promos','prefs']){
      await page.click('[data-tab='+tab+']');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),tab);
    }
    await page.waitForFunction(()=>document.querySelector('[name=brevo_from]').value==='clipcutsupport@gmail.com');
    assert.equal(await page.inputValue('[name=email_method]'),'brevo');
    assert.equal(await page.inputValue('[name=price_monthly]'),'19.99');
    await page.fill('[name=google_site_verification]','test_GSC-123');
    await page.fill('[name=price_monthly]','8.95');
    await page.fill('[name=nowpayments_api_key]','mock-key');
    await page.fill('[name=nowpayments_ipn_secret]','mock-secret');
    const tick=page.locator('[name=nowpayments_clear]');
    const style=await tick.evaluate(el=>{
      const cs=getComputedStyle(el);
      return [cs.minWidth,cs.maxWidth,cs.flex,cs.accentColor,cs.cursor,getComputedStyle(el.parentElement).alignItems];
    });
    assert.deepEqual(style,['16px','16px','0 0 auto','rgb(0, 229, 255)','pointer','center']);
    const rect=await tick.boundingBox();
    assert.equal(rect.width,16);assert.equal(rect.height,16);
    await tick.click();assert(await tick.isChecked());await tick.click();
    await page.selectOption('[name=email_method]','smtp');
    await page.waitForSelector('#smtpFields');
    await page.selectOption('[name=email_method]','brevo');
    await page.fill('[name=brevo_api_key]','xsmtpsib-example-only');
    assert.match(await page.textContent('#brevoNote'),/Bu bir SMTP/);
    await page.fill('#options [name=free_trims_default]','5');
    assert(await page.locator('#options [name=free_trims_default]').evaluate(x=>x.validity.rangeOverflow));
    await page.fill('#options [name=free_trims_default]','2');
    await page.click('#options button');
    await page.waitForFunction(()=>document.querySelector('.notice').textContent.includes('kaydedildi'));
    assert.equal(await page.inputValue('[name=brevo_api_key]'),'');
    assert.equal(await page.inputValue('[name=price_monthly]'),'8.95');
    assert.equal(await page.inputValue('[name=google_site_verification]'),'test_GSC-123');
    assert.equal(await page.evaluate(async()=>{
      const html=await (await fetch('/')).text();
      return new DOMParser().parseFromString(html,'text/html').head.querySelector('meta[name=google-site-verification]').content;
    }),'test_GSC-123');
    assert.equal(await page.inputValue('[name=nowpayments_api_key]'),'');
    assert.equal(await page.inputValue('[name=nowpayments_ipn_secret]'),'');
    assert.match(await page.textContent('#brevoNote'),/Bu bir SMTP/);
    await page.click('[data-tab=overview]');
    assert.equal(await page.locator('.kpis article').count(),7);
    assert.match(await page.textContent('#clips'),/Twitch2160pMP400:04:18/);
    await page.click('#quickPromo');
    await page.fill('#promo [name=code]','TEST30');
    await page.fill('#promo [name=max_uses]','3');
    await page.fill('#promo [name=expires_at]','2035-12-24T13:30');
    await page.click('#promo [type=submit]');
    const row=page.locator('#codes tr').filter({hasText:'TEST30'});
    await row.getByText('Düzenle').click();
    assert.match(await page.inputValue('#promo [name=expires_at]'),/^2035-12-24T13:30/);
    await page.selectOption('#promo [name=plan_type]','pro_yearly');
    await page.click('#promo [type=submit]');
    await row.getByText('Pro Yıllık').waitFor();
    await row.getByText('Devre dışı bırak').click();
    await row.getByText('Kapalı').waitFor();
    await row.getByText('Sil').click();
    await page.click('#confirmDialog [value=no]');
    await row.getByText('Sil').click();
    await page.click('#confirmDialog [value=yes]');
    await row.waitFor({state:'detached'});
    await page.setViewportSize({width:1440,height:900});
    await page.click('[data-tab=members]');
    await page.waitForSelector('#people tbody tr');
    assert(await page.locator('#people tr').filter({hasText:'Noyan'}).locator('.danger:disabled').count()===1);
    await page.fill('#query','tester');
    await page.waitForFunction(()=>document.querySelectorAll('#people tbody tr').length===1);
    await page.selectOption('.durationBox select','custom');
    await page.fill('.durationBox input','7');
    await page.click('.durationBox button');
    await page.getByText('7 gün kaldı',{exact:false}).waitFor();
    await page.selectOption('.durationBox select','lifetime');
    await page.click('.durationBox button');
    await page.getByText('Ömür boyu Pro',{exact:true}).waitFor();
    await page.click('#people .edit');
    await page.selectOption('#editUser [name=duration]','free');
    await page.click('#editUser [type=submit]');
    await page.waitForSelector('#people .tag:text("Ücretsiz")');
    await page.click('#people .edit');
    await page.fill('#editUser [name=full_name]','Ada Tester');
    await page.fill('#editUser [name=free_trims_remaining]','9');
    await page.selectOption('#editUser [name=plan]','pro_monthly');
    await page.fill('#editUser [name=plan_expires_at]','2035-12-24T16:15');
    await page.click('#editUser [type=submit]');
    await page.waitForSelector('#people .sub:text("Ada Tester")');
    await page.click('#people button:text("Engelle")');
    await page.waitForSelector('#people button:text("Engeli kaldır")');
    await page.click('#people button.danger');
    await page.click('#confirmDialog [value=no]');
    assert.equal(await page.locator('#people tbody tr').count(),1);
    await page.click('#people button.danger');
    await page.click('#confirmDialog [value=yes]');
    await page.waitForSelector('#people tbody tr',{state:'detached'});
    await page.click('#exit');
    await page.waitForSelector('#enter');
    assert.deepEqual(errors,[]);
    console.log('Guest export, registration, promo persistence, admin setup, dashboard, settings, search, ban, logout OK');
  }finally{await browser.close();server.stdin.end()}
})().catch(e=>{console.error(e);process.exitCode=1});

