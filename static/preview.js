'use strict';

// Linked playback is independent of the MP4 blob and the export range.
const LinkPreview = (() => {
  let youtube, hlsLibrary;
  function script(src) {
    return new Promise((resolve, reject) => {
      const tag = document.createElement('script');
      if (src.startsWith('https://www.youtube.com/')) tag.referrerPolicy = 'origin';
      tag.src = src;
      tag.onload = resolve;
      tag.onerror = reject;
      document.head.append(tag);
    });
  }

  function youtubeAPI() {
    if (window.YT?.Player) return Promise.resolve(window.YT);
    if (!youtube) youtube = new Promise((resolve, reject) => {
      const deadline = setTimeout(reject,15000);
      window.onYouTubeIframeAPIReady = () => { clearTimeout(deadline); resolve(window.YT); };
      script('https://www.youtube.com/iframe_api').catch(reject);
    }).catch(error => { youtube = null; throw error; });
    return youtube;
  }

  return class {
    static loadHls(){
      if(window.Hls)return Promise.resolve();
      return hlsLibrary ??= script('https://cdn.jsdelivr.net/npm/hls.js@1.7.5/dist/hls.min.js')
        .catch(error => { hlsLibrary = null; throw error; });
    }

    constructor(host, url, events) {
      this.host = host;
      this.url = url;
      this.events = events;
      this.controller = new AbortController();
      this.signal = this.controller.signal;
      this.active = false;
    }

    state(active, loading = false) {
      if (this.signal.aborted) return;
      this.active = active;
      if (!loading) clearTimeout(this.timeout);
      this.events.state(active, loading);
    }

    fail(message) {
      if (!this.signal.aborted) this.events.error(message || 'Önizleme açılamadı. Kaynak platform oynatmayı kısıtlamış olabilir.');
    }

    async play(time, muted, speed, cueOnly=false) {
      this.cueOnly = cueOnly;
      this.time = time;
      this.muted = muted;
      this.speed = speed;
      this.state(true, !this.player);
      if (this.player) return this.player.play();
      this.timeout = setTimeout(() => this.fail('Önizleme zaman aşımına uğradı. Lütfen tekrar deneyin.'), 25000);
      try {
        const url = new URL(this.url);
        if (url.hostname === 'www.youtube.com') {
          const id = url.searchParams.get('v');
          if (!id || !/^[\w-]{11}$/.test(id)) return this.fail();
          return await this.openYoutube(id);
        }
        const id = url.pathname.match(/\/video\/(\d+)/)?.[1];
        if (id && /(^|\.)tiktok\.com$/.test(url.hostname)) return this.openTiktok(id);
        await this.socialSource(false);
      } catch { this.fail(); }
    }

    async socialSource(retry, directVideo=false) {
      const response = await fetch('/api/preview', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify(directVideo ? {url:this.url,directVideo:true} : retry ? {url:this.url,retry:true} : {url:this.url}), signal:this.signal
      });
      const info = await response.json();
      if (this.signal.aborted) return;
      if (!response.ok) return this.fail(info.error);
      if (!retry && info.kind === 'tiktok' && /^\d+$/.test(info.id)) return this.openTiktok(info.id);
      this.alternatives = info.alternatives || [];
      await this.openVideo(info);
    }

    refresh() {
      if (this.signal.aborted) return;
      this.refreshCount = (this.refreshCount || 0) + 1;
      if (this.refreshCount > (this.fallback ? 2 : 1)) return this.fail('Kaynak oynatılabilir bir akış sunmadı. Başka bir video deneyin.');
      this.refreshed = true;
      this.cueOnly = !this.active && !!this.player;
      this.dispose?.();
      this.dispose = null;
      this.player = null;
      this.state(true,true);
      clearTimeout(this.timeout);
      this.timeout = setTimeout(()=>this.fail('Önizleme zaman aşımına uğradı.'), 35000);
      const tryCdn=this.tiktokEmbed;
      if(tryCdn){this.tiktokEmbed=false;this.refreshCount=0;}
      const next = this.fallback ? this.youtubeFallback(this.fallback) : this.socialSource(!tryCdn,tryCdn);
      next.catch(()=>this.fail());
    }

    pause() {
      if (!this.player) return;
      this.player.pause();
      this.state(false);
    }

    seek(time) {
      this.time = time;
      this.player?.seek(time);
    }

    mute(value) {
      this.muted = value;
      this.player?.mute(value);
    }

    rate(speed) {
      this.speed = speed;
      this.player?.rate?.(speed);
    }

    ready(player) {
      if (this.signal.aborted) return;
      this.player = player;
      player.mute(this.muted);
      player.rate?.(this.speed);
      if (this.time) player.seek(this.time);
      this.host.hidden = false;
      this.events.ready(!!player.rate);
      if (this.cueOnly) this.pause();
      else player.play();
    }

    blocked() {
      this.state(false);
      this.events.blocked();
    }

    frame(src, referrerPolicy='strict-origin-when-cross-origin') {
      const frame = document.createElement('iframe');
      frame.title = 'Video önizlemesi';
      frame.allow = 'autoplay; encrypted-media; fullscreen; picture-in-picture';
      frame.referrerPolicy = referrerPolicy;
      frame.src = src;
      this.host.replaceChildren(frame);
      this.host.hidden = false;
      return frame;
    }

    async openYoutube(id, alternate=false) {
      const api = await youtubeAPI();
      if (this.signal.aborted) return;
      // Use the visitor's actual scheme, host and port, including plain HTTP on a VDS.
      const params = new URLSearchParams({enablejsapi:1, playsinline:1, origin:window.location.origin, hl:'tr', rel:0, modestbranding:1});
      const domain = alternate ? 'www.youtube-nocookie.com' : 'www.youtube.com';
      const frame = this.frame('https://' + domain + '/embed/' + id + '?' + params,'origin');
      frame.title = 'YouTube video önizlemesi';
      frame.allowFullscreen = true;
      let closed = false;
      const stale = () => closed || this.signal.aborted || this.fallback;
      const retryFrame = () => {
        if (stale()) return;
        if (alternate) return this.fail('YouTube oynatıcıya bağlanamadı. Site adresini ve tarayıcı izinlerini kontrol edin.');
        closed = true;
        clearInterval(this.timer);
        clearTimeout(this.timeout);
        this.player = null;
        this.state(true,true);
        queueMicrotask(()=>{
          if (this.signal.aborted) return;
          this.dispose?.();
          this.openYoutube(id,true).catch(()=>this.fail());
        });
      };
      clearTimeout(this.timeout);
      this.timeout = setTimeout(retryFrame,12000);
      const sync = target => {
        const seconds = target.getCurrentTime();
        if (!Number.isFinite(seconds)) return;
        this.time = seconds;
        this.events.time(seconds);
      };
      const yt = new api.Player(frame, {events:{
        onReady: ({target}) => {
          if (stale()) return;
          this.events.duration(target.getDuration?.());
          this.timer = setInterval(() => {
            if (this.active && !stale()) {
              this.events.duration(target.getDuration?.());
              sync(target);
            }
          }, 100);
          this.ready({
            play: () => target.playVideo(), pause: () => target.pauseVideo(),
            seek: t => {
              target.seekTo(t, true);
              if (!this.active || this.cueOnly) target.pauseVideo();
            }, rate: value => target.setPlaybackRate(value),
            mute: value => value ? target.mute() : target.unMute()
          });
        },
        onStateChange: ({data, target}) => {
          if (!this.player || stale()) return;
          if (data === 0 || data === 1 || data === 2) {
            this.state(data === 1);
            sync(target);
          }
        },
        onAutoplayBlocked: () => { if (!stale()) this.blocked(); },
        onError: ({data}) => {
          if (stale()) return;
          if (data === 153) return retryFrame();
          if (data !== 101 && data !== 150) return this.fail('YouTube önizlemesi açılamadı (hata ' + data + ').');
          this.fallback = data;
          queueMicrotask(() => this.youtubeFallback(data).catch(() => this.fail()));
        }
      }});
      this.dispose = () => { closed=true; yt.destroy(); };
    }

    async youtubeFallback(code) {
      if (this.signal.aborted) return;
      clearInterval(this.timer);
      clearTimeout(this.timeout);
      this.dispose?.();
      this.dispose = null;
      this.player = null;
      this.host.replaceChildren();
      this.state(true,true);
      this.timeout = setTimeout(() => this.fail('YouTube önizlemesi zaman aşımına uğradı.'), 35000);
      const response = await fetch('/api/youtube-preview', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({url:this.url,code,retry:this.refreshed,previous:this.ticket}), signal:this.signal
      });
      const info = await response.json();
      if (this.signal.aborted) return;
      if (!response.ok) return this.fail(info.error);
      this.ticket = info.url.split('/').pop();
      this.alternatives = [];
      await this.openVideo(info);
    }

    openTiktok(id) {
      this.tiktokEmbed=true;
      const origin = 'https://www.tiktok.com';
      const frame = this.frame(origin + '/player/v1/' + id + '?music_info=0&description=0&loop=0');
      const send = (type, value) => frame.contentWindow.postMessage({'x-tiktok-player':true, type, value}, origin);
      const listener = new AbortController();
      window.addEventListener('message', event => {
        if (event.origin !== origin || event.source !== frame.contentWindow || !event.data?.['x-tiktok-player']) return;
        const {type, value} = event.data;
        if (type === 'onPlayerReady' && !this.player) {
          this.ready({
            play: () => send('play'), pause: () => send('pause'),
            seek: t => send('seekTo', t), mute: value => send(value ? 'mute' : 'unMute')
          });
        } else if (type === 'onStateChange' && [0,1,2].includes(value)) this.state(value === 1);
        else if (type === 'onCurrentTime') {
          this.events.duration(value?.duration);
          this.events.time(value?.currentTime);
        }
        else if (type === 'onPlayerError') value?.errorCode === 3002 ? this.blocked() : this.refresh();
      }, {signal:listener.signal});
      this.dispose = () => { listener.abort(); frame.remove(); };
      clearTimeout(this.timeout);
      this.timeout = setTimeout(()=>this.refresh(),15000);
    }

    async openVideo(info) {
      if (this.signal.aborted) return;
      const src = new URL(info.url, location.origin);
      const local = src.origin === location.origin && src.pathname.startsWith('/api/pin-media/');
      if (this.fallback) {
        if (src.origin !== location.origin || !src.pathname.startsWith('/api/youtube-media/')) return this.fail();
      } else if (!local && !info.url.startsWith('https://')) return this.fail();
      const attempt = new AbortController();
      const video = document.createElement('video');
      const fragmented = !!this.fallback && info.fragmented === true;
      let offset = 0, seekTimer;
      const pipe = time => {
        offset = info.duration ? Math.min(time,Math.max(0,info.duration-.05)) : time;
        src.searchParams.set('start',offset.toFixed(3));
        video.src = src.href;
      };
      const seekVideo = time => {
        if (!fragmented) { video.currentTime=time; return; }
        clearTimeout(seekTimer);
        const localTime = time-offset;
        if (Math.abs(localTime-video.currentTime)<.001) return;
        for (let i=0; i<video.seekable.length; i++) {
          if (localTime>=video.seekable.start(i) && localTime<video.seekable.end(i)) {
            video.currentTime=localTime;
            return;
          }
        }
        // Pipes have no byte index. Coalesce scrubbing before opening another one.
        seekTimer=setTimeout(()=>{
          if (attempt.signal.aborted) return;
          const resume=this.active;
          pipe(time);
          if (resume) this.player?.play();
        },160);
      };
      video.playsInline = true;
      video.preload = 'auto';
      video.muted = this.muted;
      this.host.replaceChildren(video);
      const listen = (name, fn) => video.addEventListener(name, fn, {signal:attempt.signal});
      const retry = () => {
        if (attempt.signal.aborted || this.signal.aborted) return;
        const next = this.alternatives.shift();
        if (video.currentTime > 0) this.time = offset+video.currentTime;
        if (!next) return this.refresh();
        this.dispose();
        this.player = null;
        this.state(true, true);
        this.openVideo(next).catch(() => this.fail());
      };
      clearTimeout(this.timeout);
      this.timeout = setTimeout(retry, this.alternatives.length ? 8000 : 25000);
      listen('error', retry);
      listen('waiting', () => {
        if (!video.paused) {
          clearTimeout(this.timeout);
          this.timeout = setTimeout(retry, 20000);
        }
      });
      listen('playing', () => this.state(true));
      listen('pause', () => this.state(false));
      listen('timeupdate', () => this.events.time(offset+video.currentTime));
      // A fragmented MP4 can initially report only the first fragment's duration.
      // A preview rendition must not truncate YouTube's full export timeline.
      const duration = () => this.fallback && info.duration ? info.duration : video.duration;
      listen('durationchange', () => this.events.duration(duration()));
      listen('loadedmetadata', () => {
        this.events.dimensions?.(video.videoWidth,video.videoHeight);
        this.events.duration(duration(),!this.fallback);
        if (this.player) return;
        this.ready({
          play: () => video.play().catch(err => {
            if (attempt.signal.aborted || this.signal.aborted || err.name === 'AbortError') return;
            if (err.name === 'NotAllowedError') this.blocked();
            else retry();
          }),
          pause: () => video.pause(), seek: seekVideo,
          mute: value => { video.muted = value; }, rate: value => { video.playbackRate = value; }
        });
      });
      this.dispose = () => {
        clearTimeout(seekTimer);
        attempt.abort();
        this.hls?.destroy();
        this.hls = null;
        video.pause();
        video.removeAttribute('src');
        video.load();
      };
      const nativeHls = info.kind === 'hls' && video.canPlayType('application/vnd.apple.mpegurl');
      if (info.kind === 'hls' && (local || !nativeHls)) {
        // Keep native playback available if the Pinterest HLS controller fails.
        if (nativeHls) this.alternatives.unshift({kind:'video', url:info.url});
        try { await LinkPreview.loadHls(); } catch { return retry(); }
        if (attempt.signal.aborted || this.signal.aborted) return;
        if (!window.Hls?.isSupported()) return retry();
        const hls = this.hls = new window.Hls({
          maxBufferLength:20, backBufferLength:15,
          autoStartLoad:false, capLevelToPlayerSize:false
        });
        hls.on(window.Hls.Events.ERROR, (_, data) => { if (data.fatal) retry(); });
        hls.on(window.Hls.Events.MANIFEST_PARSED, () => {
          if (attempt.signal.aborted || this.signal.aborted) return;
          if (!hls.levels.length) return retry();
          // Pin the first and subsequent requests before starting the loader.
          const bestLevelIndex = hls.levels.reduce((best, level, i, levels) => {
            const current = levels[best];
            const difference = (level.height || 0) - (current.height || 0);
            return (difference || level.bitrate - current.bitrate) > 0 ? i : best;
          }, 0);
          hls.startLevel = bestLevelIndex;
          hls.currentLevel = bestLevelIndex;
          hls.nextLevel = bestLevelIndex;
          hls.loadLevel = bestLevelIndex;
          hls.startLoad();
        });
        hls.loadSource(src.href);
        hls.attachMedia(video);
      } else if (fragmented) pipe(this.time);
      else video.src = info.url;
    }

    destroy() {
      this.controller.abort();
      clearInterval(this.timer);
      clearTimeout(this.timeout);
      this.dispose?.();
      this.host.replaceChildren();
      this.host.hidden = true;
    }
  };
})();
