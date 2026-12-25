'use strict';
// Download media from the provider, never forward session credentials or page URLs.
const DirectMedia=(()=>{
  function https(value,base){
    const u=new URL(value,base);
    if(u.protocol!=='https:' || u.username || u.password)throw Error('Invalid media address');
    return u.href;
  }
  async function get(url,signal,progress,playlist=false){
    const controller=new AbortController();
    const cancel=()=>controller.abort();
    signal.throwIfAborted();
    signal.addEventListener('abort',cancel,{once:true});
    let timer;
    function arm(){clearTimeout(timer);timer=setTimeout(cancel,18000)}
    try{
      arm();
      const response=await fetch(https(url),{signal:controller.signal,mode:'cors',
        referrerPolicy:'no-referrer',credentials:'omit'});
      const type=response.headers.get('content-type')||'';
      if(!response.ok || !response.body || /text\/html|application\/json/i.test(type))
        throw Error('CDN unavailable');
      const length=Number(response.headers.get('content-length'));
      let size=0;
      const reader=response.body.getReader();
      const stream=new ReadableStream({
        async pull(out){
          const {value,done}=await reader.read();
          if(done){out.close();return;}
          arm();size+=value.byteLength;
          if(playlist && size>4194304)throw Error('Playlist too large');
          if(progress && length>0)progress.stage(0,18+17*Math.min(1,size/length),35);
          out.enqueue(value);
        },
        cancel(){controller.abort()}
      });
      const blob=await new Response(stream,{headers:{'Content-Type':type}}).blob();
      if(!size || (response.status===206 && response.headers.get('content-range')!=='bytes 0-'+(size-1)+'/'+size))
        throw Error('Incomplete stream');
      return playlist ? {text:await blob.text(),base:response.url} : blob;
    }finally{
      cancel();clearTimeout(timer);signal.removeEventListener('abort',cancel);
    }
  }
  async function track(item,start,end,signal,progress){
    if(!item.hls)return {blob:await get(item.url,signal,progress),from:0};
    // yt-dlp supplies a rendition, never guess a different quality from a master playlist.
    const {text,base}=await get(item.url,signal,null,true);
    if(!text.trimStart().startsWith('#EXTM3U') || !text.includes('#EXT-X-ENDLIST') ||
       /#EXT-X-(?:KEY:|BYTERANGE:|STREAM-INF:|GAP|DISCONTINUITY\b)/.test(text))
      throw Error('Unsupported HLS');
    let t=0,dt=0,from,init;
    const urls=[];
    for(const line of text.split(/\r?\n/).map(s=>s.trim())){
      if(line.startsWith('#EXT-X-MAP:')){
        const match=line.match(/^#EXT-X-MAP:URI="([^"]+)"$/);
        if(!match || urls.length)throw Error('Unsupported init segment');
        init=https(match[1],base);
      }else if(line.startsWith('#EXTINF:'))dt=parseFloat(line.slice(8));
      else if(line && !line.startsWith('#')){
        if(!Number.isFinite(dt)||dt<=0)throw Error('Invalid segment');
        if(t+dt>start && t<end){
          from??=t;
          urls.push(https(line,base));
        }
        t+=dt;dt=0;
        if(t>=end)break;
      }
    }
    if(!urls.length || t<end-.1)throw Error('Missing segments');
    if(init)urls.unshift(init);
    const parts=[];
    for(const address of urls){
      parts.push(await get(address,signal));
      progress.stage(0,18+17*parts.length/urls.length,35);
    }
    return {blob:new Blob(parts),from};
  }
  async function load(data,signal,progress){
    const response=await api('direct',data,signal);
    const {tracks}=await response.json();
    if(!tracks?.length)return null;
    const {start,end}=data;
    const first=await track(tracks[0],start,end,signal,progress);
    if(tracks.length===1 && !tracks[0].hls)return first;
    const audio=tracks[1] ? await track(tracks[1],start,end,signal,progress) : null;
    const blob=await MediaTools.remux(first.blob,audio?.blob,start-first.from,
      audio ? start-audio.from : 0,end-start,['mp3','m4a'].includes(data.format),signal);
    return {blob,from:start};
  }
  return {load};
})();
