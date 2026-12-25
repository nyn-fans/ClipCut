'use strict';
window.ccRequest=async function(path,data){
  const checkout=path==='payment/checkout';
  const options=data===undefined?{cache:'no-store'}:{
    method:'POST',headers:{'Content-Type':'application/json','X-ClipCut':'studio'},
    body:JSON.stringify(data),keepalive:path==='account/finish'
  };
  options.headers={...options.headers,Accept:'application/json'};
  if(checkout)options.redirect='manual';
  let response;
  try{response=await fetch('/api/'+path,options)}
  catch{throw new Error('Sunucuya ulaşılamadı. Bağlantınızı kontrol edin.')}
  const fail=message=>{
    const ref=response.headers.get('X-Request-ID');
    if(response.status>=500)console.error('ClipCut API',path,response.status,ref);
    throw Object.assign(new Error(message),{status:response.status});
  };
  if(response.type==='opaqueredirect'||response.redirected)
    fail('İstek yönlendirildi. Oturumunuzu ve site adresini kontrol edin.');
  const type=response.headers.get('content-type')||'';
  let body;
  if(type.includes('json')){
    try{body=await response.json()}catch{}
  }
  if(!body || typeof body!=='object' || Array.isArray(body)){
    const name=checkout?'Ödeme servisi':'Sunucu';
    fail(name+' geçerli bir JSON yanıtı vermedi (HTTP '+response.status+'). '+
      (checkout?'Site yönlendirmesini ve /api/payment/checkout yolunu kontrol edin.':'Lütfen sayfayı yenileyin.'));
  }
  if(!response.ok || body.error)fail(typeof body.error==='string'&&body.error.trim()?body.error:(checkout?'Ödeme servisi':'API')+' isteği reddetti (HTTP '+response.status+').');
  return body;
};

// Shared with the separate /nyn login. Raw browser attributes stay local.
window.ccBrowserSignals=async function(hash,display=screen,device=navigator,zone=Intl.DateTimeFormat().resolvedOptions().timeZone){
  let canvas='',gpu=[];
  try{
    const c=document.createElement('canvas'),ctx=c.getContext('2d');
    ctx.font='16px Arial';ctx.fillStyle='#00b8bf';ctx.fillText('ClipCut · İğŞ 146',7,22);
    canvas=await hash(c.toDataURL());
  }catch{}
  try{
    const gl=document.createElement('canvas').getContext('webgl');
    const info=gl.getExtension('WEBGL_debug_renderer_info');
    gpu=[gl.getParameter(info?.UNMASKED_VENDOR_WEBGL||gl.VENDOR),
         gl.getParameter(info?.UNMASKED_RENDERER_WEBGL||gl.RENDERER)];
    gl.getExtension('WEBGL_lose_context')?.loseContext();
  }catch{}
  return JSON.stringify([canvas,gpu,Math.min(display.width,display.height),Math.max(display.width,display.height),
    display.colorDepth,device.hardwareConcurrency,device.platform,zone]);
};
window.ccSha256=async value=>{
  const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
};
window.ccDevice=async()=>ccSha256(await ccBrowserSignals(ccSha256));

