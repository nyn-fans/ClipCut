'use strict';
window.Account=(()=>{
  const el=id=>document.getElementById(id);
  const box=el('auth'),form=el('credentials'),menu=el('profileMenu');
  let user=null,limit=3,mode,serial=0;
  const call=(path,data)=>ccRequest('account/'+path,data);
  const titles={login:'Giriş Yap',register:'Kayıt Ol',forgot:'Şifremi Unuttum',password:'Hesabım'};
  function show(view){
    mode=view;menu.hidden=true;
    form.reset();
    el('authTitle').textContent=titles[view];
    el('authInfo').textContent=view==='password'&&user?
      [user.full_name,user.email,user.pro?'PRO'+(user.plan_expires_at?' · '+new Date(user.plan_expires_at*1000).toLocaleDateString('tr-TR'):''):'Ücretsiz','Toplam kesim '+user.total_trims_count].join('  •  '):
      view==='forgot'?'Şifre yenileme bağlantısı 30 dakika geçerlidir.':'Kliplerinizi dışa aktarmak için hesabınızı kullanın.';
    el('authMessage').textContent='';
    el('authSubmit').textContent=({forgot:'Bağlantı gönder',password:'Şifreyi değiştir'})[view]||titles[view];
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
        (window.adsbygoogle=window.adsbygoogle||[]).push({});
      }
    }
  }
  function apply(state){
    serial++;
    user=state.user;limit=state.limit;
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
  box.onclose=()=>form.reset();
  document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>show(b.dataset.view));
  el('profileName').onclick=()=>menu.hidden=!menu.hidden;
  document.addEventListener('click',e=>{if(!el('profile').contains(e.target))menu.hidden=true});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')menu.hidden=true});
  el('profilePro').onclick=()=>{menu.hidden=true;el('upgradeButton').click()};
  el('signOut').onclick=async()=>{try{await call('logout',{});location.reload()}catch(e){toast(e.message)}};
  form.onsubmit=async e=>{
    e.preventDefault();
    const data=Object.fromEntries(new FormData(form));
    el('authSubmit').disabled=true;
    try{
      if(mode==='register'){data.password=data.new_password;delete data.new_password}
      const state=await call(mode,data);
      if(state.message){el('authMessage').textContent=state.message;return}
      apply(state);box.close();toast(mode==='password'?'Şifreniz değiştirildi.':'Giriş başarılı.');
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
