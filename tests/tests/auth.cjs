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
    const page=await browser.newPage({isMobile:true,hasTouch:true,viewport:{width:360,height:840}});
    page.setDefaultTimeout(6500);
    page.on('pageerror',e=>errors.push(e.message));
    await page.route("**/*",bridge);await page.goto(base);
    await page.click('#export');
    await page.waitForSelector('#auth[open]');
    await page.click('#auth [data-view=register]');
    for(const [k,v] of Object.entries({username:'tester123',full_name:'Test Person',email:'tester@example.com',new_password:'example password'}))
      await page.fill('#credentials [name='+k+']',v);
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
    await page.goto(base+'/nyn');
    await page.fill('[name=login]','Noyan');
    await page.fill('[name=password]','Noyan14931');
    await page.click('#enter button');
    await page.fill('[name=new_password]','my new password');
    await page.click('#enter button');
    await page.waitForSelector('#events td');
    assert.equal(await page.locator('article strong').first().textContent(),'2');
    for(const tab of ['overview','members','promos','prefs']){
      await page.click('[data-tab='+tab+']');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),tab);
    }
    await page.waitForFunction(()=>document.querySelector('[name=brevo_from]').value==='clipcutsupport@gmail.com');
    assert.equal(await page.inputValue('[name=email_method]'),'brevo');
    await page.selectOption('[name=email_method]','smtp');
    await page.waitForSelector('#smtpFields');
    await page.selectOption('[name=email_method]','brevo');
    await page.fill('[name=brevo_api_key]','xsmtpsib-example-only');
    assert.match(await page.textContent('#brevoNote'),/Bu bir SMTP/);
    await page.fill('#options [name=free_trims_default]','5');
    await page.click('#options button');
    await page.waitForFunction(()=>document.querySelector('.notice').textContent.includes('kaydedildi'));
    assert.equal(await page.inputValue('[name=brevo_api_key]'),'');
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
    await page.fill('#query','tester');
    await page.waitForFunction(()=>document.querySelectorAll('#people tbody tr').length===1);
    await page.click('#people .edit');
    await page.fill('#editUser [name=full_name]','Ada Tester');
    await page.fill('#editUser [name=free_trims_remaining]','9');
    await page.selectOption('#editUser [name=plan]','pro_monthly');
    await page.fill('#editUser [name=plan_expires_at]','2035-12-24T16:15');
    await page.click('#editUser [type=submit]');
    await page.waitForSelector('#people .sub:text("Ada Tester")');
    await page.click('#people button:text("Engelle")');
    await page.waitForSelector('#people button:text("Engeli kaldır")');
    await page.click('#exit');
    await page.waitForSelector('#enter');
    assert.deepEqual(errors,[]);
    console.log('Guest export, registration, promo persistence, admin setup, dashboard, settings, search, ban, logout OK');
  }finally{await browser.close();server.stdin.end()}
})().catch(e=>{console.error(e);process.exitCode=1});

