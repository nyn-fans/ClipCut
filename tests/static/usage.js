'use strict';

// Future checkout entry point. Map these IDs to trusted provider links here.
// A plan click alone must never activate Pro.
function handleCheckout(planId) {
  const names = {day: '24 Saatlik Geçiş', monthly: 'Pro Aylık', yearly: 'Pro Yıllık'};
  if (!Object.hasOwn(names, planId)) return;
  const status = document.getElementById('checkoutStatus');
  status.textContent = names[planId] + ' yakında kullanıma sunulacak.';
  status.scrollIntoView({block: 'nearest'});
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
      user?.free_trims_remaining===0?'Günlük haklarınız bitti. Gece yarısı yenilenir.':'Sınırsız kesim ve reklamsız bir stüdyo için planınızı seçin.';
    get('proDetails').textContent=user?.plan_expires_at?'Geçerlilik sonu '+new Date(user.plan_expires_at*1000).toLocaleString('tr-TR'):'Sınırsız yönetici erişimi';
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
    document.querySelector('#modal[open] a[download]')?.focus();
  });
  document.addEventListener('cc:state',renderMode);
  document.addEventListener('clipcut:export-ready',()=>{
    if(Account.user&&!Account.user.pro&&!Account.user.free_trims_remaining)
      openUpgrade(document.querySelector('#modal[open] a[download]'));
  });
  renderMode();
})();
