'use strict';

async function handleCheckout(plan){
  const el=id=>document.getElementById(id);
  if(!Account.user){el('upgrade').close();el('signIn').click();return}
  const buttons=el('upgrade').querySelectorAll('[data-plan]');
  const status=el('checkoutStatus');
  buttons.forEach(b=>b.disabled=true);
  status.textContent='NOWPayments ödeme sayfası açılıyor…';
  try{
    const result=await ccRequest('payment/checkout',{plan,display_price:el('offers').querySelector('[data-plan='+plan+']').dataset.price});
    let destination;
    try{destination=new URL(result.url)}catch{}
    if(!destination || destination.protocol!=='https:' || destination.username || destination.password ||
       !['nowpayments.io','www.nowpayments.io'].includes(destination.host)){
      throw new Error('NOWPayments ödeme bağlantısı doğrulanamadı. Lütfen tekrar deneyin.');
    }
    try{sessionStorage.setItem('ccOrder',result.order_id)}catch{}
    location.assign(destination.href);
  }catch(e){
    status.textContent=e.message;
    status.scrollIntoView({block:'nearest'});
  }finally{buttons.forEach(b=>b.disabled=false)}
}

const paymentReturn=new URLSearchParams(location.search).get('payment');
if(paymentReturn==='cancel'){
  history.replaceState(null,'',location.pathname);
  try{sessionStorage.removeItem('ccOrder')}catch{}
  toast('Ödeme iptal edildi.');
}
if(paymentReturn==='success'){
  toast('Ödeme durumu kontrol ediliyor. Onay geldiğinde üyeliğiniz güncellenecek.');
  history.replaceState(null,'',location.pathname);
  (async()=>{
    let order;
    try{order=sessionStorage.getItem('ccOrder')}catch{}
    if(!order){
      await Account.refresh();
      toast('Ödeme durumunu doğrulamak için satın aldığınız hesabı kontrol edin.');
      return;
    }
    for(const delay of [0,1500,3000,6000,10000,15000,25000]){
      await new Promise(resolve=>setTimeout(resolve,delay));
      try{
        const result=await ccRequest('payment/status',{order_id:order});
        if(result.active){
          await Account.refresh();
          toast('Ödemeniz alındı. Pro üyeliğiniz otomatik olarak etkinleştirildi.');
          try{sessionStorage.removeItem('ccOrder')}catch{}
          return;
        }
      }catch(e){
        if(e.status===401||e.status===404){
          toast('Ödemenizi kontrol etmek için satın aldığınız hesapla giriş yapın.');
          return;
        }
      }
    }
    toast('Onay henüz doğrulanamadı. Yeniden ödeme yapmadan önce üyeliğinizi kontrol edin.');
  })();
}

(() => {
  const get = id => document.getElementById(id);
  const remaining = get('remaining');
  const note = get('usageNote');
  const upgrade = get('upgrade');
  const trigger = get('upgradeButton');
  const code = get('promoCode');
  const status = get('checkoutStatus');
  const defaultStatus = status.textContent;
  const ready = get('readyClip');
  let pro = false;
  function renderMode() {
    const user=Account.user;
    pro=!!user?.pro;
    get('freeBadge').hidden=pro;
    get('proCta').hidden=pro;
    get('proBadge').hidden=!pro;
    trigger.title=pro?'Pro üyeliğim':'Pro planlarını incele';
    document.querySelectorAll('.banner').forEach(b=>b.hidden=pro);
    get('offers').hidden=pro;
    get('proActive').hidden=!pro;
    get('upgradeAction').textContent=pro?' etkin':"'ya geçin";
    get('upgradeIntro').textContent=pro?'Sınırsız kesim ve reklamsız kullanım açık.':
      user?.free_trims_remaining===0?'Ücretsiz deneme hakkınız bitti.':'Sınırsız kesim ve reklamsız bir stüdyo için planınızı seçin.';
    get('proDetails').textContent=user?.lifetime?'Ömür boyu Pro':user?.plan_expires_at?'Geçerlilik sonu '+new Date(user.plan_expires_at*1000).toLocaleString('tr-TR'):'Sınırsız yönetici erişimi';
    get('proDone').textContent=ready.hidden?'Stüdyoya dön':'Klibe dön';
  }

  function openUpgrade(download) {
    if (upgrade.open) return;
    // Keep the original result and object URL owned by the studio.
    ready.hidden = !download;
    if (download) ready.append(download.cloneNode(true));
    status.textContent = defaultStatus;
    upgrade.querySelectorAll('[data-plan]').forEach(item=>item.setAttribute('aria-pressed','false'));
    renderMode();
    upgrade.showModal();
    upgrade.querySelector('.upgradeBody').scrollTop = 0;
  }

  function clearError() {
    code.removeAttribute('aria-invalid');
    get('promoError').textContent = '';
  }

  trigger.addEventListener('click', () => openUpgrade());
  get('proCta').addEventListener('click', () => openUpgrade());
  upgrade.querySelectorAll('[data-plan]').forEach(button => {
    const plan=button.closest('.plan');
    button.setAttribute('aria-pressed','false');
    plan.addEventListener('click', event=>{
      if(!event.target.closest('button'))button.click();
    });
    button.addEventListener('click', () => {
      upgrade.querySelectorAll('[data-plan]').forEach(item=>{
        item.setAttribute('aria-pressed',String(item===button));
      });
      handleCheckout(button.dataset.plan);
    });
  });
  code.addEventListener('input', clearError);
  get('promoForm').onsubmit=async event=>{
    event.preventDefault();
    if(!Account.user){upgrade.close();get('signIn').click();return}
    const button=event.target.querySelector('button');
    button.disabled=true;
    try{
      const state=await Account.call('promo',{code:code.value});
      clearError();code.value='';
      get('unlock').hidden=false;
      await new Promise(r=>setTimeout(r,matchMedia('(prefers-reduced-motion: reduce)').matches?0:780));
      get('unlock').hidden=true;
      Account.apply(state);
      get('upgradeTitle').focus();
    }catch(e){get('promoError').textContent=e.message;code.focus()}
    finally{button.disabled=false}
  };
  get('upgradeClose').onclick = get('proDone').onclick = () => upgrade.close();
  upgrade.addEventListener('keydown', event => event.stopPropagation());
  upgrade.addEventListener('close', () => {
    ready.querySelector('a')?.remove();
    ready.hidden = true;
    code.value = '';
    clearError();
    document.querySelector('#lastClip')?.focus();
  });
  document.addEventListener('cc:state',renderMode);
  document.addEventListener('clipcut:export-ready',()=>{
    if(Account.user&&!Account.user.pro&&!Account.user.free_trims_remaining)
      openUpgrade(document.querySelector('#lastClip'));
  });
  renderMode();
})();
