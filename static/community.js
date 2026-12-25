'use strict';
(()=>{
  const byId=id=>document.getElementById(id);
  const url='https://clip-cut.xyz';
  const topButton=byId('backToTop');
  function updateTopButton(){
    topButton.disabled=window.scrollY<=350;
  }
  window.addEventListener('scroll',updateTopButton,{passive:true});
  window.addEventListener('pageshow',updateTopButton);
  updateTopButton();
  topButton.onclick=()=>window.scrollTo({
    top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'
  });
  async function copyLink(){
    try{await navigator.clipboard.writeText(url)}
    catch{
      const input=document.createElement('input');
      input.value=url;input.style.cssText='position:fixed;top:0;opacity:0';
      document.body.append(input);
      let copied=false;
      try{input.select();copied=document.execCommand('copy')}catch{}
      finally{input.remove()}
      if(!copied){window.prompt('Bağlantıyı kopyalayın',url);return}
    }
    toast('ClipCut bağlantısı kopyalandı.');
  }
  byId('copyStudio').onclick=copyLink;
  byId('shareStudio').onclick=async()=>{
    if(!navigator.share)return copyLink();
    try{await navigator.share({title:'ClipCut',url})}
    catch(e){if(e.name!=='AbortError')await copyLink()}
  };
  // Keep studio hotkeys out of comments and native disclosure controls.
  document.querySelector('.community').addEventListener('keydown',e=>e.stopPropagation());
  const form=byId('reviewForm'), comment=byId('reviewText'), status=byId('reviewStatus');
  const list=byId('reviewList'), more=byId('moreReviews'), retry=byId('reviewRetry');
  const picker=byId('starPicker'), summary=byId('ratingSummary');
  let score=0,before=0,seq=0,viewer;
  function paint(value){
    for(const btn of picker.children)btn.classList.toggle('lit',Number(btn.dataset.score)<=value);
  }
  function rate(value){
    score=value;
    for(const btn of picker.children)btn.setAttribute('aria-pressed',Number(btn.dataset.score)===value);
    paint(value);
  }
  for(const btn of picker.children){
    btn.onclick=()=>rate(Number(btn.dataset.score));
    btn.onpointerenter=()=>paint(Number(btn.dataset.score));
  }
  picker.onpointerleave=()=>paint(score);
  comment.oninput=()=>byId('charCount').textContent=comment.value.length+' / 300';
  byId('reviewLogin').onclick=()=>byId('signIn').click();
  function node(tag,text,cls=''){
    const el=document.createElement(tag);
    el.className=cls;
    el.textContent=text;
    return el;
  }
  function stars(rating){
    const el=node('span','★★★★★','stars');
    el.style.setProperty('--score',rating*20+'%');
    el.setAttribute('aria-label','5 üzerinden '+rating.toLocaleString('tr-TR',{maximumFractionDigits:1}));
    return el;
  }
  function render(r){
    const article=node('article',''), line=node('div','','reviewLine');
    line.append(node('strong',r.username));
    if(r.is_pro)line.append(node('b','PRO','reviewPro'));
    line.append(stars(r.rating));
    article.append(line,node('p',r.comment),node('time',new Date(r.created_at*1000).toLocaleDateString('tr-TR',{dateStyle:'medium'})));
    list.append(article);
  }
  async function load(append=false){
    const n=++seq;
    more.disabled=true;retry.hidden=true;
    try{
      const data=await ccRequest('reviews'+(append?'?before='+before:''));
      if(n!==seq)return;
      if(!append){
        list.replaceChildren();summary.replaceChildren();
        if(data.total){
          const rounded=Math.round(data.average);
          summary.append(node('strong',rounded+' / 5'),node('span','★','scoreStar'),
            node('span','('+data.total+' değerlendirme)'));
        }else{
          summary.textContent='Henüz değerlendirme yok';
          list.append(node('p','İlk yorumu siz paylaşın.'));
        }
        byId('reviewGate').hidden=!!Account.user;
        form.hidden=!Account.user||data.submitted;
        status.textContent=data.submitted?'Yorumunuz yayımlandı. Teşekkürler!':'';
      }
      for(const r of data.items){render(r);before=r.id}
      more.hidden=!data.more;
    }catch(e){
      if(n!==seq)return;
      status.textContent='Yorumlar yüklenemedi.';
      retry.hidden=false;
    }finally{if(n===seq)more.disabled=false}
  }
  more.onclick=()=>load(true);
  retry.onclick=()=>load();
  function sync(){
    const user=Account.user?.username||'';
    if(user===viewer)return;
    viewer=user;
    form.hidden=byId('reviewGate').hidden=true;
    form.reset();rate(0);comment.oninput();
    load();
  }
  form.onsubmit=async e=>{
    e.preventDefault();
    if(!score){status.textContent='Lütfen bir puan seçin.';picker.firstElementChild.focus();return}
    if(!comment.value.trim()){status.textContent='Lütfen bir yorum yazın.';comment.focus();return}
    const submit=form.querySelector('[type=submit]');
    submit.disabled=true;
    try{
      await ccRequest('reviews',{rating:score,comment:comment.value.trim()});
      form.hidden=true;
      await load();
    }catch(e){
      if(e.status===409)await load();
      else if(e.status===401)await Account.refresh();
      else status.textContent=e.message;
    }finally{submit.disabled=false}
  };
  document.addEventListener('cc:state',sync);
  sync();
})();
