'use strict';
window.ccRequest=async function(path,data){
  const response=await fetch('/api/'+path,data===undefined?{cache:'no-store'}:{
    method:'POST',headers:{'Content-Type':'application/json','X-ClipCut':'studio'},
    body:JSON.stringify(data),keepalive:path==='account/finish'
  });
  const body=await response.json();
  if(!response.ok)throw Object.assign(new Error(body.error||'Tekrar deneyin.'),{status:response.status});
  return body;
};
