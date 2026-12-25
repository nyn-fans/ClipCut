module.exports=async page=>{
  const user={username:'Test',role:'user',pro:false,free_trims_remaining:3};
  await page.route('**/api/account/*',route=>{
    const path=new URL(route.request().url()).pathname.split('/').pop();
    const data=route.request().postDataJSON()||{};
    if(path==='begin')return route.fulfill({json:{ticket:'fixture'}});
    if(path==='finish'&&data.success&&!user.pro)user.free_trims_remaining--;
    if(path==='promo'){
      if(data.code!=='CLIPCUTPRO')return route.fulfill({status:400,json:{error:'Geçersiz kod'}});
      user.pro=true;
    }
    return route.fulfill({json:{user,limit:3}});
  });
};
