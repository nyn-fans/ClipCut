'use strict';
window.Account=(()=>{
  const el=id=>document.getElementById(id);
  const box=el('auth'),form=el('credentials'),menu=el('profileMenu');
  let user=null,limit=3,mode,serial=0;
  let otpRequired=false,challenge='',pending=null;
  const otp=form.elements.otp;
  function otpStep(result,data){
    challenge=result.challenge;pending=data;
    for(const label of form.querySelectorAll('[data-modes]')){
      label.hidden=true;label.querySelector('input').disabled=true;
    }
    el('authTitle').textContent=mode==='login'?'Yönetici Güvenlik Doğrulaması — E-postanıza gönderilen 6 haneli kodu girin':'E-posta doğrulaması';
    el('authInfo').textContent=(mode==='login'?'Kod ':'E-postanıza gönderilen 6 haneli kodu girin. Kod ')+result.minutes+' dakika geçerlidir.';
    el('authMessage').textContent='';
    otp.disabled=el('otpField').hidden=el('retryOtp').hidden=false;
    otp.value='';otp.focus();
    el('authSubmit').textContent=mode==='register'?'Kodu doğrula ve kayıt ol':'Kodu doğrula';
  }
  el('retryOtp').onclick=async()=>{
    const btn=el('retryOtp');btn.disabled=true;
    try{const r=await call(mode,pending);
      if(r.challenge)otpStep(r,pending);
      else{apply(r);box.close();toast(r.notice||'Giriş başarılı.')}
    }catch(e){el('authMessage').textContent=e.message}
    finally{btn.disabled=false}
  };
  box.addEventListener('close',()=>{pending=null;challenge='';form.reset()});
  const call=(path,data)=>ccRequest('account/'+path,data);
  const titles={login:'Giriş Yap',register:'Kayıt Ol',forgot:'Şifremi Unuttum',password:'Hesabım'};
  function show(view){
    pending=null;challenge='';
    otp.disabled=el('otpField').hidden=el('retryOtp').hidden=true;
    mode=view;menu.hidden=true;
    form.reset();
    el('authTitle').textContent=titles[view];
    el('authInfo').textContent=view==='password'&&user?
      [user.full_name||user.username,user.email,user.pro?'PRO'+(user.lifetime?' · Ömür boyu':user.plan_expires_at?' · '+new Date(user.plan_expires_at*1000).toLocaleDateString('tr-TR'):''):'Ücretsiz','Toplam kesim '+user.total_trims_count].join('  •  '):
      view==='forgot'?'Şifre yenileme bağlantısı 30 dakika geçerlidir.':'Kliplerinizi dışa aktarmak için hesabınızı kullanın.';
    if(view==='register')el('authInfo').textContent='Deneme sınırı için ağ, cihaz ve e-posta özetleri 30 gün kontrol edilir. Ayrıntılar Gizlilik Politikası’nda.';
    el('authMessage').textContent='';
    el('authSubmit').textContent=({forgot:'Bağlantı gönder',password:'Şifreyi değiştir'})[view]||titles[view];
    if(view==='register'&&otpRequired)el('authSubmit').textContent='Doğrulama Kodu Gönder';
    box.querySelectorAll('[data-modes]').forEach(node=>{
      node.hidden=!node.dataset.modes.split(' ').includes(view);
      const input=node.querySelector('input');
      if(input)input.disabled=node.hidden;
    });
    if(!box.open)box.showModal();
    form.querySelector('input:enabled')?.focus();
  }
  let adChoice=null;
  function ads(s){
    el('adsConsent').hidden=true;
    for(const side of ['top','bottom']){
      const ad=el('banner-'+side);
      const slot=s?.['ad_'+side];
      ad.parentElement.classList.toggle('activeSlot',!!(adChoice&&!user?.pro&&slot&&s.ad_client&&
        (!ad.dataset.adSlot||(ad.dataset.adSlot===slot&&ad.dataset.adClient===s.ad_client))));
    }
    if(!s?.ad_client||user?.pro||!(s.ad_top||s.ad_bottom))return;
    if(adChoice===null){
      el('adsConsent').hidden=false;
      el('allowAds').onclick=()=>{adChoice=true;ads(s)};
      el('skipAds').onclick=()=>{adChoice=false;el('adsConsent').hidden=true};
      return;
    }
    if(!adChoice)return;
    if(!el('ccAds')){
      const script=document.createElement('script');
      script.async=true;script.id='ccAds';script.crossOrigin='anonymous';
      script.src='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='+encodeURIComponent(s.ad_client);
      document.head.append(script);
    }
    for(const side of ['top','bottom']){
      const ad=el('banner-'+side);
      if(s['ad_'+side]&&!ad.dataset.adSlot){
        ad.dataset.adClient=s.ad_client;ad.dataset.adSlot=s['ad_'+side];ad.style.display='block';
        try{(window.adsbygoogle=window.adsbygoogle||[]).push({})}
        catch{ad.parentElement.classList.remove('activeSlot')}
      }
    }
  }
  function apply(state){
    serial++;
    otpRequired=!!state.email_otp;
    if(mode==='register'&&!challenge&&box.open)el('authSubmit').textContent=otpRequired?'Doğrulama Kodu Gönder':'Kayıt Ol';
    user=state.user;limit=state.limit;
    if(state.prices){
      for(const button of document.querySelectorAll('#offers [data-plan]')){
        const price=state.prices[button.dataset.plan];
        button.dataset.price=price;
        button.closest('.plan').querySelector('.price').firstChild.nodeValue='$'+price;
      }
      const saving=el('saving');
      const percent=Math.round(100*(1-state.prices.pro_yearly/(12*state.prices.pro_monthly)));
      for(const root of [el('text-kosullar').content,el('policyText')]){
        for(const cost of root.querySelectorAll('[data-cost]'))cost.textContent=state.prices[cost.dataset.cost];
      }
      if(saving){
        saving.hidden=!(percent>0);
        saving.textContent='Aylık plana göre %'+percent+' tasarruf';
      }
    }
    el('signIn').hidden=el('signUp').hidden=!!user;
    el('profile').hidden=el('upgradeButton').hidden=!user;
    el('profileName').textContent=user?.username||'';
    el('adminLink').hidden=user?.role!=='admin';
    el('remaining').textContent=(user?.free_trims_remaining??limit)+'/'+limit;
    el('usageNote').hidden=!user||user.pro||user.free_trims_remaining>0;
    if(!user)menu.hidden=true;
    document.dispatchEvent(new Event('cc:state'));
    ads(state.ads);
  }
  async function refresh(){
    const n=++serial;
    try{const state=await call('me');if(n===serial)apply(state)}
    catch{if(n===serial)toast('Hesap bilgileri alınamadı.')}
  }
  box.onkeydown=e=>e.stopPropagation();
  el('authClose').onclick=()=>box.close();

  document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>show(b.dataset.view));
  el('profileName').onclick=()=>menu.hidden=!menu.hidden;
  document.addEventListener('click',e=>{if(!el('profile').contains(e.target))menu.hidden=true});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')menu.hidden=true});
  el('profilePro').onclick=()=>{menu.hidden=true;el('upgradeButton').click()};
  el('signOut').onclick=async()=>{try{await call('logout',{});location.reload()}catch(e){toast(e.message)}};
  const shortPassword='Her iki şifre de en az 8 karakter olmalı.';
  // Native minlength validation can prevent submit from firing.
  form.addEventListener('invalid',event=>{
    if(mode!=='register'||event.target.type!=='password')return;
    event.preventDefault();
    el('authMessage').textContent=shortPassword;
    const first=form.querySelector('input:enabled:invalid');
    if(first===event.target)first.focus();
  },true);
  form.addEventListener('input',()=>{
    if(mode==='register')el('authMessage').textContent='';
  });
  form.onsubmit=async e=>{
    e.preventDefault();
    const data=Object.fromEntries(new FormData(form));
    el('authSubmit').disabled=true;
    try{
      if(mode==='register'&&!challenge){
        const repeat=form.elements.confirm_password;
        if(Array.from(data.register_password).length<8 || Array.from(data.confirm_password).length<8){
          el('authMessage').textContent=shortPassword;
          return;
        }
        if(data.register_password!==data.confirm_password){
          el('authMessage').textContent='Şifreler eşleşmiyor. Lütfen iki alana da aynı şifreyi girin.';
          repeat.focus();
          return;
        }
        data.password=data.register_password;
        delete data.register_password;
      }
      if(!challenge&&['login','register'].includes(mode))data.hw_fingerprint=await studioFingerprint();
      const state=await call(mode,challenge?{...pending,challenge,otp:otp.value}:data);
      if(state.challenge){otpStep(state,data);return}
      if(state.message){el('authMessage').textContent=state.message;return}
      apply(state);box.close();toast(state.notice||(mode==='password'?'Şifreniz değiştirildi.':'Giriş başarılı.'));
    }catch(e){
      el('authMessage').textContent=e.status===428?'İlk kurulumu /nyn adresinden tamamlayın.':e.message;
    }finally{el('authSubmit').disabled=false}
  };
  window.addEventListener('pageshow',refresh);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});
  setInterval(()=>{if(user&&!document.hidden)refresh()},60000);
  refresh();
  return {
    get user(){return user},apply,call,refresh,
    allowed(){
      if(!user){show('login');return false}
      if(!user.pro&&!user.free_trims_remaining){el('upgradeButton').click();refresh();return false}
      return true;
    },
    async begin(){
      try{return (await call('begin',{})).ticket}
      catch(e){await refresh();throw new StudioError(e.message)}
    },
    async finish(ticket,success,clip){
      try{apply(await call('finish',{ticket,success,clip}))}
      catch(e){if(success)throw new StudioError(e.message)}
    }
  };
})();
