'use strict';
(()=>{
  const id=s=>document.getElementById(s),mode=document.body.dataset.mode;
  const notice=document.querySelector('.notice');
  let timer;
  function say(text,error=false){
    clearTimeout(timer);
    notice.textContent=text;
    notice.classList.toggle('error',error);
    if(mode==='admin')timer=setTimeout(()=>notice.textContent='',4500);
  }
  function bind(name,fn){
    const form=id(name);
    form.onsubmit=async e=>{
      e.preventDefault();
      const button=form.querySelector('button[type=submit]')||form.querySelector('button');
      button.disabled=true;
      try{await fn(Object.fromEntries(new FormData(form)))}
      catch(e){
        if(e.status===428){id('setup').hidden=false;form.elements.new_password.disabled=false;form.elements.new_password.focus()}
        const error=form.querySelector('[role=alert]');
        if(error)error.textContent=e.message;else say(e.message,true);
      }finally{button.disabled=false}
    };
  }
  if(mode!=='admin'){
    const token=location.hash.slice(1);
    if(token)history.replaceState(null,'',location.pathname);
    let pending,challenge;
    const retry=id('retryOtp');
    async function login(data){
      const result=await ccRequest('account/login',data);
      if(!result.challenge){location.reload();return}
      pending=data;challenge=result.challenge;
      const form=id('enter');
      for(const label of form.querySelectorAll('label:not(#otpField)')){
        label.hidden=true;label.querySelector('input').disabled=true;
      }
      document.querySelector('h1').textContent='Yönetici Güvenlik Doğrulaması — E-postanıza gönderilen 6 haneli kodu girin';
      document.querySelector('.box p').textContent='Kod 5 dakika geçerlidir.';
      form.elements.otp.disabled=id('otpField').hidden=retry.hidden=false;
      form.elements.otp.value='';form.elements.otp.focus();
      form.querySelector('button').textContent='Kodu doğrula';say('');
    }
    if(retry)retry.onclick=async()=>{
      retry.disabled=true;
      try{await login(pending)}catch(e){say(e.message,true)}finally{retry.disabled=false}
    };
    bind('enter',async data=>{
      if(mode==='reset'){
        if(data.password!==data.repeat)throw Error('Şifreler eşleşmiyor.');
        await ccRequest('account/reset',{password:data.password,token});
        id('enter').reset();id('enter').hidden=true;
        say('Şifreniz yenilendi. Stüdyoda yeniden giriş yapabilirsiniz.');
      }else{
        await login(challenge?{...pending,challenge,otp:data.otp}:
          {...data,admin:true,hw_fingerprint:await ccDevice().catch(()=>'')});
      }
    });
    return;
  }
  let page=0,seq=0,dirty=false;
  const node=(tag,text,cls='')=>{
    const n=document.createElement(tag);n.textContent=text;n.className=cls;return n;
  };
  function button(label,action,cls=''){
    const b=node('button',label,cls);
    b.onclick=async()=>{b.disabled=true;try{await action()}catch(e){say(e.message,true)}finally{b.disabled=false}};
    return b;
  }
  function table(target,headers,rows){
    const t=node('table',''),head=t.createTHead().insertRow(),body=t.createTBody();
    headers.forEach(h=>head.append(node('th',h)));
    for(const values of rows){
      const tr=body.insertRow();
      for(const v of values)tr.insertCell().append(...(Array.isArray(v)?v:[String(v)]));
    }
    id(target).replaceChildren(rows.length?t:node('p','Gösterilecek kayıt yok.'));
  }
  const date=n=>n?new Date(n*1000).toLocaleString('tr-TR',{timeZone:'Europe/Istanbul',dateStyle:'short',timeStyle:'short'}):'—';
  async function action(path,data){
    const result=await ccRequest('admin/'+path,data);
    if(result.relogin){location.reload();return}
    if(path==='settings')dirty=false;
    if(path!=='test')await load();
    say(path==='test'?'Gönderim isteği kabul edildi. Alıcı kutusunu kontrol edin.':'Değişiklikler kaydedildi.');
  }
  const labels={free:'Ücretsiz',pass_14d:'2 Haftalık Geçiş',pass_24h:'24 Saatlik Geçiş (eski)',pro_monthly:'Pro Aylık',pro_yearly:'Pro Yıllık'};
  const stamp=n=>n?new Date((n+10800)*1000).toISOString().slice(0,19):'';
  const parse=v=>v?Date.parse(v+'+03:00')/1000:null;
  const nf=n=>n.toLocaleString('tr-TR');
  let me,editing;
  const userForm=id('editUser'),fields=userForm.elements,codeForm=id('promo');
  for(const b of document.querySelectorAll('[data-close]'))b.onclick=()=>b.closest('dialog').close();
  id('userDialog').onclose=()=>{fields.new_password.value=''};
  function confirmDelete(text){
    const modal=id('confirmDialog');
    id('confirmText').textContent=text;
    modal.returnValue='no';
    return new Promise(resolve=>{
      modal.onclose=()=>resolve(modal.returnValue==='yes');
      modal.showModal();
    });
  }
  function openForm(form){
    form.querySelector('[role=alert]').textContent='';
    form.closest('dialog').showModal();
  }
  const durations=[['14','14 Gün'],['30','30 Gün'],['365','365 Gün'],['lifetime','Sınırsız (Ömür Boyu)'],['custom','Özel süre'],['free','Ücretsiz Yap']];
  function choices(select){
    for(const [value,label] of durations)select.add(new Option(label,value));
  }
  choices(fields.duration);
  function syncDuration(){
    const custom=fields.duration.value==='custom';
    id('daysLabel').hidden=fields.days.disabled=!custom;
    fields.plan.disabled=!!fields.duration.value;
    planHint();
    if(custom)fields.days.focus();
  }
  fields.duration.onchange=syncDuration;
  function planHint(){
    fields.plan_expires_at.disabled=!!fields.duration.value||fields.plan.value==='free';
    id('userHint').textContent=fields.role.value==='admin'?'Yönetici erişimi sınırsızdır.':
      fields.duration.value?'Seçtiğiniz süre kaydettiğiniz andan itibaren geçerlidir.':
      'Bitiş boşsa 2 haftalık geçiş 14 gün, aylık plan 30 gün ve yıllık plan 365 gün sürer.';
  }
  fields.plan.onchange=()=>{fields.plan_expires_at.value='';planHint()};
  fields.role.onchange=planHint;
  function edit(u){
    editing=u;userForm.reset();
    for(const input of userForm.querySelectorAll('[name]'))input.value=u[input.name]??'';
    fields.duration.value=u.lifetime?'lifetime':'';
    fields.days.value='';
    fields.plan_expires_at.value=u.lifetime?'':stamp(u.plan_expires_at);
    fields.role.disabled=fields.is_banned.disabled=u.id===me;
    id('userTitle').textContent=u.username+' · Düzenle';
    syncDuration();openForm(userForm);
  }
  bind('editUser',async d=>{
    await action('user',{...d,plan:fields.plan.value,id:editing.id,op:'edit',role:fields.role.value,is_banned:fields.is_banned.value,
      original_quota:editing.free_trims_remaining,plan_expires_at:parse(d.plan_expires_at)});
    id('userDialog').close();
  });
  function editCode(c){
    codeForm.reset();
    const f=codeForm.elements;
    f.code.readOnly=!!c;
    id('codeTitle').textContent=c?'Kodu düzenle':'Kod oluştur';
    if(c){
      f.code.value=c.code;f.plan_type.value=c.plan_type;f.max_uses.value=c.max_uses;
      f.expires_at.value=stamp(c.expires_at);
    }
    openForm(codeForm);
  }
  id('newPromo').onclick=()=>editCode();
  bind('promo',async d=>{
    await action('promo',{...d,op:codeForm.elements.code.readOnly?'edit':'create',expires_at:parse(d.expires_at)});
    id('codeDialog').close();
  });
  function codeRow(c,time){
    const status=!c.is_active?'Kapalı':c.expires_at&&c.expires_at<=time?'Süresi doldu':c.uses_count>=c.max_uses?'Limit doldu':'Aktif';
    return [[node('b',c.code)],labels[c.plan_type],nf(c.uses_count)+' / '+nf(c.max_uses),c.expires_at?date(c.expires_at):'Süresiz',
      [node('span',status,status==='Aktif'?'tag':'muted')],
      [button('Düzenle',()=>editCode(c)),button(c.is_active?'Devre dışı bırak':'Etkinleştir',()=>action('promo',{toggle:true,code:c.code})),
      button('Sil',async()=>{if(await confirmDelete(c.code+' kodu ve kullanım kayıtları silinsin mi? Mevcut üyelikler korunur.'))
        await action('promo',{code:c.code,op:'delete'})},'danger')]];
  }
  function durationBox(u){
    const wrap=node('div','','durationBox'),select=node('select',''),days=node('input','');
    select.setAttribute('aria-label',u.username+' Pro süresi');
    select.add(new Option('Süre seçin',''));choices(select);
    Object.assign(days,{type:'number',min:'1',max:'36500',required:true,hidden:true,placeholder:'Örn. 7, 60, 90 gün'});
    days.setAttribute('aria-label','Özel gün sayısı');
    const save=button('Uygula',async()=>{
      if(!select.value||select.value==='custom'&&!days.reportValidity())return;
      await action('user',{id:u.id,op:'plan',duration:select.value,days:days.value});
    });
    save.disabled=true;
    select.onchange=()=>{
      save.disabled=!select.value;days.hidden=select.value!=='custom';
      if(!days.hidden)days.focus();
    };
    wrap.append(select,days,save);return wrap;
  }
  function member(u,stamp){
    const update=op=>action('user',{id:u.id,op});
    const remove=button('Sil',async()=>{
      if(u.id===me)return;
      if(await confirmDelete(u.username+' ('+u.email+') hesabı kalıcı olarak silinecek. Bu işlem geri alınamaz.')){
        await update('delete');
        if(page>0&&!id('people').querySelector('tbody tr')){page--;await load()}
      }
    },'danger');
    remove.disabled=u.id===me;
    remove.title=remove.disabled?'Kendi yönetici hesabınızı silemezsiniz':u.username+' hesabını sil';
    const controls=[button('Düzenle',()=>edit(u),'edit'),remove];
    if(u.role!=='admin')controls.push(durationBox(u));
    if(u.id!==me)controls.push(button(u.is_banned?'Engeli kaldır':'Engelle',()=>update('ban')));
    return [[node('b',u.username),node('span',[u.full_name,u.email].filter(Boolean).join(' · '),'sub')],
      controls,[node('span',u.is_banned?'Yasaklı':u.role==='admin'?'Admin':u.lifetime?'Ömür boyu Pro':u.pro?'Pro':labels[u.plan],u.is_banned?'danger':'tag'),
      node('span',u.lifetime?'Sınırsız':u.plan_expires_at?Math.ceil((u.plan_expires_at-stamp)/86400)+' gün kaldı · '+date(u.plan_expires_at)+' TSİ':'','sub')],
      u.free_trims_remaining,u.total_trims_count,date(u.last_login)];
  }
  function bars(key,order,data){
    const total=order.reduce((n,k)=>n+data[k],0);
    id(key+'Count').textContent=nf(total)+' kesim';
    id(key).replaceChildren(...order.map(name=>{
      const count=data[name],percent=total?count*100/total:0;
      const row=node('div','','metric'),track=node('div','','track'),fill=node('i','');
      fill.style.width=percent+'%';track.append(fill);
      row.append(node('b',name),track,node('span',nf(count)),node('em','%'+percent.toLocaleString('tr-TR',{maximumFractionDigits:1})));
      return row;
    }));
  }
  function lengthText(t){
    if(!t)return '—';
    const seconds=Math.floor(t);
    return [Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60].map(x=>String(x).padStart(2,'0')).join(':')+
      (t%1?','+String(Math.floor(t%1*1000)).padStart(3,'0'):'');
  }
  function renderOverview(data){
    id('sync').textContent='CANLI  ·  '+new Date(data.as_of*1000).toLocaleTimeString('tr-TR',{timeZone:'Europe/Istanbul'})+' TSİ';
    document.querySelectorAll('.kpis strong').forEach((e,i)=>e.textContent=nf(data.kpis[i]));
    bars('platforms',['YouTube','Kick','Instagram','TikTok','X','Twitch','Facebook','Pinterest'],data.platforms);
    bars('formats',['MP4','MP3','M4A','WEBM'],data.formats);
    table('clips',['Kullanıcı','Platform','Çözünürlük','Format','Süre','Tarih · TSİ'],data.clips.map(c=>[
      c.username||'Silinen hesap',c.platform||'—',c.resolution?c.resolution+'p':'—',c.format||'—',lengthText(c.duration),date(c.created_at)]));
    table('joined',['Üye','Kayıt · TSİ'],data.joined.map(u=>[[node('b',u.username),node('span',u.full_name,'sub')],date(u.created_at)]));
    table('events',['Kullanıcı','İşlem','Tarih · TSİ'],data.activity.map(a=>[a.username||'Silinen hesap',a.action,date(a.at)]));
  }
  async function refreshLive(){
    if(document.hidden||id('overview').hidden)return;
    const n=seq;
    try{
      const data=await ccRequest('admin?live=1');
      if(n===seq)renderOverview(data);
    }catch(e){
      if([401,403].includes(e.status))location.reload();
      else id('sync').textContent='BAĞLANTI KESİLDİ';
    }
  }
  setInterval(refreshLive,15000);
  document.addEventListener('visibilitychange',refreshLive);
  async function load(){
    const n=++seq;
    try{
      const data=await ccRequest('admin?page='+page+'&q='+encodeURIComponent(id('query').value));
      if(seq!==n)return;
      me=data.admin_id;
      renderOverview(data);
      table('people',['Hesap','İşlemler','Plan','Hak','Kesim','Son giriş'],data.users.map(u=>member(u,data.as_of)));
      id('page').textContent='Sayfa '+(page+1);
      id('prev').disabled=!page;id('next').disabled=!data.more;
      table('codes',['Kod','Plan','Kullanım','Son kullanım · TSİ','Durum','İşlemler'],data.codes.map(c=>codeRow(c,data.as_of)));
      table('payments',['Tarih · TSİ','Durum','Kullanıcı','Plan','Tutar','Bitiş · TSİ','Sipariş','Ödeme ID'],
        (data.payments||[]).map(p=>[date(p.created_at),({confirmed:'Onaylandı',finished:'Tamamlandı'})[p.status]||'Arşiv',
        p.username||'Silinmiş hesap',labels[p.plan],p.amount==null?'—':(p.amount/100).toFixed(2)+' '+(p.currency||'').toUpperCase(),
        date(p.expires_at),p.order_id||'—',p.payment_id||'—']));
      if(!dirty){
        const f=id('options');f.reset();
        for(const k of ['nowpayments_api_key','nowpayments_ipn_secret']){
          const input=f.elements[k];
          input.value='';
          input.placeholder=data.settings['has_'+k]?'Kayıtlı · boşsa değişmez':k==='nowpayments_api_key'?'API anahtarı':'IPN gizli anahtarı';
        }
        savedKind=data.settings.brevo_key_kind;
        for(const [key,value] of Object.entries(data.settings))if(f.elements.namedItem(key))f.elements.namedItem(key).value=value;
        mailFields();
        f.elements.smtp_pass.placeholder=data.settings.has_password?'Kayıtlı · değişmeyecek':'Şifre';
      }
    }catch(e){if([401,403].includes(e.status))location.reload();else say(e.message,true)}
  }
  let savedKind='empty';
  function mailFields(){
    const f=id('options').elements,brevo=f.email_method.value==='brevo';
    id('brevoFields').hidden=!brevo;
    id('smtpFields').hidden=brevo;
    const key=f.brevo_api_key.value.trim();
    const kind=key?(key.startsWith('xsmtpsib-')?'smtp':/^xkeysib-[!-~]+$/.test(key)?'api':'invalid'):
      f.clear_brevo.checked?'empty':savedKind;
    f.brevo_api_key.placeholder=savedKind==='empty'?'xkeysib-…':savedKind==='smtp'?'xsmtpsib-••••••••':'Kayıtlı · boşsa değişmez';
    const note=id('brevoNote');
    note.classList.toggle('error',kind!=='api');
    note.textContent=kind==='api'?'Gönderen adresinin Brevo’da doğrulanmış olduğundan emin olun.':
      (kind==='smtp'?'Bu bir SMTP anahtarı veya maskeli yer tutucudur. ':'')+'xsmtpsib- ile başlayan SMTP anahtarları HTTP için geçersizdir. Port 443 için Brevo → SMTP & API → API Keys sekmesinden xkeysib- ile başlayan anahtarı yapıştırıp kaydedin.';
  }
  id('options').oninput=()=>{dirty=true;mailFields()};
  bind('options',d=>action('settings',d));
  bind('mail',d=>{if(dirty)throw Error('Önce ayarları kaydedin.');return action('test',d)});
  document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>document.querySelector('[data-tab='+b.dataset.go+']').click());
  id('quickPromo').onclick=()=>{document.querySelector('[data-tab=promos]').click();editCode()};
  id('prev').onclick=()=>{page--;load()};
  id('next').onclick=()=>{page++;load()};
  id('refresh').onclick=load;
  id('exit').onclick=async()=>{try{await ccRequest('account/logout',{});location.reload()}catch(e){say(e.message,true)}};
  let search;
  id('query').oninput=()=>{clearTimeout(search);page=0;search=setTimeout(load,200)};
  let reviewSeq=0, before=0;
  async function loadReviews(append=false){
    const n=++reviewSeq, list=id('reviewRows'), next=id('reviewNext');
    next.disabled=true;
    try{
      const data=await ccRequest('reviews'+(append?'?before='+before:''));
      if(n!==reviewSeq)return;
      if(!append)list.replaceChildren();
      for(const r of data.items){
        const row=node('div','','reviewRow');
        const info=node('div','');
        info.append(node('strong',r.username+(r.is_pro?' · PRO':'')+' · '+r.rating+'/5'),
                    node('small',date(r.created_at)),node('p',r.comment));
        row.append(info,button('Sil',async()=>{
          await ccRequest('admin/reviews/delete',{id:r.id});
          row.remove();
          say('Yorum silindi.');
          if(!list.childElementCount)await loadReviews();
        },'danger'));
        list.append(row);
        before=r.id;
      }
      if(!list.childElementCount)list.append(node('p','Henüz yorum yok.'));
      next.hidden=!data.more;
    }catch(e){say(e.message,true)}
    finally{if(n===reviewSeq)next.disabled=false}
  }
  id('reviewRefresh').onclick=()=>loadReviews();
  id('reviewNext').onclick=()=>loadReviews(true);
  const tabs=document.querySelectorAll('[data-tab]');
  tabs.forEach(b=>b.onclick=()=>{
    tabs.forEach(t=>{id(t.dataset.tab).hidden=t!==b;t.classList.toggle('active',t===b)});
    if(b.dataset.tab==='reviews')loadReviews();else load();
  });
  tabs[0].click();
})();
