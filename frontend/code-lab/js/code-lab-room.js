/* LearnMate Code Lab room channel: authenticated chat, presence, invitations and WebRTC signaling. */
(() => {
  const params = new URLSearchParams(location.search);
  const room = (params.get('room') || 'learnmate-room').replace(/[^a-z0-9_-]/gi, '').slice(0, 48) || 'learnmate-room';
  const chat = document.getElementById('lm-room-chat');
  const toggle = document.getElementById('lm-chat-toggle');
  const messages = document.getElementById('lm-chat-messages');
  const localVideo = document.getElementById('lm-local-video');
  const remoteVideos = document.getElementById('lm-remote-videos');
  const status = document.getElementById('lm-media-status');
  const cameraBtn = document.getElementById('lm-camera');
  const micBtn = document.getElementById('lm-mic');
  const endCallBtn = document.getElementById('lm-end-call');
  const videoToggleBtn = document.getElementById('lm-video-toggle');
  const peers = new Map();
  const pendingIce = new Map();
  let socket, stream = null, cameraOn = false, micOn = false, myId = '', reconnectTimer = null, retry = 0;
  const wsUrl = `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/code-lab/${encodeURIComponent(room)}`;
  const rtcConfig = { iceServers: [
    { urls: 'stun:stun.l.google.com:19302' },
    { urls: 'stun:stun1.l.google.com:19302' }
  ]};
  async function loadIceConfig() {
    try {
      const r = await fetch('/api/code-lab/ice-config', { credentials: 'same-origin' });
      if (r.ok) {
        const cfg = await r.json();
        if (Array.isArray(cfg.iceServers) && cfg.iceServers.length) {
          rtcConfig.iceServers = cfg.iceServers;
        }
      }
    } catch {}
  }

  function addMessage(m) {
    const el = document.createElement('div'); el.className = 'msg';
    if (m.type === 'system' || m.type === 'presence') el.textContent = m.text || `${m.name || 'A member'} ${m.event || 'updated presence'}`;
    else {
      const who = document.createElement('div'); who.className = 'who'; who.textContent = `${m.name || 'Room member'} · ${m.created_at ? new Date(m.created_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}) : 'now'}`;
      const body = document.createElement('div'); body.textContent = m.text || ''; el.append(who, body);
    }
    messages.append(el); messages.scrollTop = messages.scrollHeight;
  }
  function setChatState(text, bad=false) {
    const node = document.getElementById('lm-room-connection');
    if (node) { node.textContent = text; node.style.color = bad ? '#ff8a8a' : '#82e6a7'; }
  }
  function send(data) { if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(data)); }
  function makeRemoteTile(id, name) {
    let video = document.getElementById(`remote-${id}`);
    if (!video) {
      const wrap=document.createElement('div'); wrap.className='lm-video-tile';
      video=document.createElement('video'); video.id=`remote-${id}`; video.autoplay=true; video.playsInline=true;
      const label=document.createElement('span'); label.textContent=name||'Collaborator';
      wrap.append(video,label); remoteVideos.append(wrap);
    }
    return video;
  }
  async function attachLocalTracks(pc) {
    if (!stream) return;
    for (const kind of ['audio','video']) {
      const track = stream.getTracks().find(t => t.kind === kind) || null;
      const sender = pc.getSenders().find(s => s.track?.kind === kind) ||
        pc.getTransceivers().find(t => t.receiver?.track?.kind === kind)?.sender;
      if (sender) await sender.replaceTrack(track);
    }
  }
  async function negotiate(id, pc) {
    if (pc.signalingState !== 'stable') return;
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    send({type:'webrtc-offer',to:String(id),payload:{description:pc.localDescription}});
  }
  async function createPeer(id, name, initiator) {
    id=String(id);
    if (!id || id === myId) return null;
    let pc=peers.get(id);
    if (!pc) {
      pc = new RTCPeerConnection(rtcConfig);
      peers.set(id,pc);
      // Create receive-capable media sections even when this user has not enabled a camera.
      pc.addTransceiver('audio',{direction:'sendrecv'});
      pc.addTransceiver('video',{direction:'sendrecv'});
      pc.onicecandidate=e=>{if(e.candidate)send({type:'webrtc-ice',to:id,payload:{candidate:e.candidate}})};
      pc.ontrack=e=>{
        const video=makeRemoteTile(id,name);
        if (e.streams && e.streams[0]) video.srcObject=e.streams[0];
        else {
          if (!video.srcObject) video.srcObject=new MediaStream();
          if (!video.srcObject.getTracks().some(t=>t.id===e.track.id)) video.srcObject.addTrack(e.track);
        }
        video.play?.().catch(()=>{});
        if(status)status.textContent=`Connected to ${name || 'a collaborator'}.`;
      };
      pc.onconnectionstatechange=()=>{
        if(pc.connectionState==='connected' && status) status.textContent=`Video connected with ${name || 'a collaborator'}.`;
        if(['failed','closed'].includes(pc.connectionState)) removePeer(id);
      };
    }
    await attachLocalTracks(pc);
    if (initiator && pc.signalingState==='stable' && !pc.localDescription) await negotiate(id,pc);
    return pc;
  }
  function removePeer(id) {
    id=String(id); const pc=peers.get(id); if(pc)pc.close();
    peers.delete(id); pendingIce.delete(id);
    document.getElementById(`remote-${id}`)?.closest('.lm-video-tile')?.remove();
  }
  async function onSignal(d) {
    const from=String(d.from||'');
    if(!from || from===myId || (d.to && String(d.to)!==myId)) return;
    if(d.type==='webrtc-offer') {
      const pc=await createPeer(from,d.name,false);
      if(!pc)return;
      // Resolve simultaneous offers deterministically: the lower user id is polite.
      if(pc.signalingState==='have-local-offer') {
        if(String(myId).localeCompare(from)<0) return;
        await pc.setLocalDescription({type:'rollback'});
      }
      await pc.setRemoteDescription(d.payload.description);
      const queued=pendingIce.get(from)||[];
      for(const candidate of queued){try{await pc.addIceCandidate(candidate)}catch(e){console.warn(e)}}
      pendingIce.delete(from);
      const answer=await pc.createAnswer(); await pc.setLocalDescription(answer);
      send({type:'webrtc-answer',to:from,payload:{description:pc.localDescription}});
    } else if(d.type==='webrtc-answer') {
      const pc=peers.get(from);
      if(pc){await pc.setRemoteDescription(d.payload.description);const queued=pendingIce.get(from)||[];for(const c of queued){try{await pc.addIceCandidate(c)}catch(e){console.warn(e)}}pendingIce.delete(from);}
    } else if(d.type==='webrtc-ice') {
      const pc=peers.get(from), candidate=d.payload?.candidate;
      if(candidate){if(pc?.remoteDescription){try{await pc.addIceCandidate(candidate)}catch(e){console.warn(e)}}else{const q=pendingIce.get(from)||[];q.push(candidate);pendingIce.set(from,q)}}
    }
  }
  function connect(){
    if(socket && [WebSocket.OPEN,WebSocket.CONNECTING].includes(socket.readyState))return;
    setChatState('Connecting…');
    try{socket=new WebSocket(wsUrl)}catch(e){setChatState('Could not create connection',true);scheduleReconnect();return}
    socket.onopen=()=>{retry=0;setChatState('Connected');addMessage({type:'system',text:'Connected to room '+room})};
    socket.onmessage=async e=>{let d;try{d=JSON.parse(e.data)}catch{return}
      if(d.type==='history'){messages.innerHTML='';d.messages.forEach(addMessage)}
      else if(d.type==='room-members'){
        for(const member of (d.members||[])){
          if(!member.student_id) continue;
          if(stream) createPeer(member.student_id,member.name,true).catch(console.error);
          else send({type:'media-request',to:String(member.student_id)});
        }
      }
      else if(['chat','system','presence'].includes(d.type)){
        addMessage(d);
        if(d.type==='presence'&&d.event==='joined'&&stream)createPeer(d.student_id,d.name,true).catch(console.error);
        if(d.type==='presence'&&d.event==='left')removePeer(d.student_id);
      }
      else if(d.type==='media-request'){
        if(stream) createPeer(d.from,d.name,true).catch(console.error);
      }
      else if(d.type==='media-state'&&String(d.from)!==myId){
        createPeer(d.from,d.name,true).catch(console.error);
      }
      else if(d.type?.startsWith('webrtc-')){try{await onSignal(d)}catch(err){console.error('WebRTC signaling error',err)}}
    };
    socket.onerror=()=>setChatState('Connection error — check server/session',true);
    socket.onclose=e=>{setChatState(`Disconnected (${e.code}) — retrying…`,true);scheduleReconnect()};
  }
  function scheduleReconnect(){clearTimeout(reconnectTimer);const delay=Math.min(1000*2**retry++,15000);reconnectTimer=setTimeout(connect,delay)}
  Promise.all([
    fetch('/api/code-lab/me',{credentials:'same-origin'}).then(r=>{if(!r.ok)throw Error('Login session expired');return r.json()}),
    loadIceConfig()
  ]).then(([me])=>{myId=String(me.id);connect()}).catch(e=>{setChatState(e.message,true);addMessage({type:'system',text:e.message})});
  document.getElementById('lm-chat-form').addEventListener('submit',e=>{e.preventDefault();const input=document.getElementById('lm-chat-input'),text=input.value.trim();if(!text)return;if(socket?.readyState!==WebSocket.OPEN){addMessage({type:'system',text:'Message not sent: room is disconnected.'});return}send({type:'chat',text});input.value=''});
  document.getElementById('lm-chat-close').onclick=()=>{chat.classList.add('closed');toggle.classList.add('visible')};toggle.onclick=()=>{chat.classList.remove('closed');toggle.classList.remove('visible')};
  function describeMediaError(err) {
    if (!err) return 'Unable to access camera or microphone.';
    if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
      return 'Camera/microphone permission denied. Allow access in browser site settings.';
    }
    if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
      return 'No camera or microphone found on this device.';
    }
    if (err.name === 'NotReadableError') {
      return 'Camera or microphone is already in use by another app.';
    }
    return err.message || 'Unable to access camera or microphone.';
  }
  function endCall() {
    if (stream) {
      stream.getTracks().forEach(t => { t.onended = null; t.stop(); });
      stream = null;
    }
    localVideo.srcObject = null;
    peers.forEach(pc => pc.close());
    peers.clear();
    pendingIce.clear();
    remoteVideos.innerHTML = '';
    cameraOn = false;
    micOn = false;
    cameraBtn.textContent = 'Camera on';
    micBtn.textContent = 'Mic on';
    if (endCallBtn) endCallBtn.disabled = true;
    status.textContent = 'Call ended. Enable camera or mic to rejoin.';
    send({type:'media-state',payload:{camera:false,mic:false}});
  }
  async function startMedia(){
    if(!navigator.mediaDevices?.getUserMedia) throw Error('Camera requires HTTPS or localhost.');
    try {
      stream=await navigator.mediaDevices.getUserMedia({video:true,audio:true});
    } catch (err) {
      throw Error(describeMediaError(err));
    }
    stream.getTracks().forEach(track => {
      track.onended = () => {
        if (stream && stream.getTracks().every(t => t.readyState === 'ended')) {
          endCall();
          status.textContent = 'Media device disconnected.';
        }
      };
    });
    localVideo.srcObject=stream; cameraOn=micOn=true;
    cameraBtn.textContent='Camera off'; micBtn.textContent='Mute mic';
    if (endCallBtn) endCallBtn.disabled = false;
    status.textContent='Camera and microphone ready. Connecting to room members…';
    for(const [id,pc] of peers){await attachLocalTracks(pc);if(pc.signalingState==='stable')negotiate(id,pc).catch(console.error);}
    send({type:'media-state',payload:{camera:true,mic:true}});
  }
  cameraBtn.onclick=async()=>{try{if(!stream){await startMedia();return}cameraOn=!cameraOn;stream.getVideoTracks().forEach(t=>t.enabled=cameraOn);cameraBtn.textContent=cameraOn?'Camera off':'Camera on';send({type:'media-state',payload:{camera:cameraOn,mic:micOn}})}catch(e){status.textContent=e.message}};
  micBtn.onclick=async()=>{try{if(!stream){await startMedia();return}micOn=!micOn;stream.getAudioTracks().forEach(t=>t.enabled=micOn);micBtn.textContent=micOn?'Mute mic':'Unmute mic';send({type:'media-state',payload:{camera:cameraOn,mic:micOn}})}catch(e){status.textContent=e.message}};
  endCallBtn?.addEventListener('click', endCall);
  document.getElementById('lm-video-hide').onclick=()=>{document.getElementById('lm-video').classList.add('hidden');videoToggleBtn?.classList.add('visible')};
  videoToggleBtn?.addEventListener('click',()=>{document.getElementById('lm-video').classList.remove('hidden');videoToggleBtn.classList.remove('visible')});
  document.getElementById('lm-video-min').onclick=()=>document.getElementById('lm-video').classList.toggle('minimized');
  const panel=document.getElementById('lm-video'),handle=panel.querySelector('header');let drag=null;
  handle.addEventListener('pointerdown',e=>{if(e.target.closest('button'))return;const r=panel.getBoundingClientRect();drag={x:e.clientX-r.left,y:e.clientY-r.top};handle.setPointerCapture(e.pointerId)});
  handle.addEventListener('pointermove',e=>{if(!drag)return;panel.style.left=`${Math.max(0,e.clientX-drag.x)}px`;panel.style.top=`${Math.max(0,e.clientY-drag.y)}px`;panel.style.right='auto';panel.style.bottom='auto'});handle.addEventListener('pointerup',()=>drag=null);
  // Share a room URL that preserves the same room identifier for chat and Yjs.
  document.getElementById('btn-share-room')?.addEventListener('click',async()=>{const url=`${location.origin}/code-lab/?room=${encodeURIComponent(room)}`;try{await navigator.clipboard.writeText(url);alert('Room invite link copied. Send it to your LearnMate friend.')}catch{prompt('Copy this room invite link:',url)}});
  window.addEventListener('beforeunload',()=>{peers.forEach(pc=>pc.close());stream?.getTracks().forEach(t=>t.stop());socket?.close()});
})();

// Invite accepted LearnMate friends from the user's existing Friends list.
(() => {
  const openBtn = document.getElementById('btn-invite-friends');
  const modal = document.getElementById('lm-friends-modal');
  const list = document.getElementById('lm-friends-list');
  const search = document.getElementById('lm-friends-search');
  const status = document.getElementById('lm-friends-status');
  const room = (new URLSearchParams(location.search).get('room') || 'learnmate-room').replace(/[^a-z0-9_-]/gi, '').slice(0,48);
  let friends = [];
  const roomUrl = () => `${location.origin}/code-lab/?room=${encodeURIComponent(room)}`;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function render(query='') {
    const q=query.trim().toLowerCase();
    const filtered=friends.filter(f=>`${f.display_name||''} ${f.username||''}`.toLowerCase().includes(q));
    if(!filtered.length){list.innerHTML='<p style="color:#b9bdd0">'+(friends.length?'No friends match your search.':'No accepted friends yet. Add friends from the LearnMate Friends page first.')+'</p>';return;}
    list.innerHTML=filtered.map(f=>`<div class="lm-friend-row"><div class="meta"><strong>${esc(f.display_name||f.username)}</strong><small>@${esc(f.username||'')}</small></div><button type="button" data-invite-friend="${Number(f.id)}">Invite</button></div>`).join('');
  }
  async function loadFriends(){list.innerHTML='<p>Loading friends…</p>';status.textContent='';try{const response=await fetch('/api/friends',{credentials:'same-origin',headers:{'Accept':'application/json'}});if(!response.ok)throw new Error(response.status===401?'Please sign in again.':'Could not load friends.');const data=await response.json();friends=data.friends||[];render(search.value);}catch(err){list.innerHTML=`<p style="color:#ff9b9b">${esc(err.message)}. Open the LearnMate Friends page or refresh after signing in.</p>`;}}
  openBtn?.addEventListener('click',()=>{modal.classList.add('open');modal.setAttribute('aria-hidden','false');loadFriends();});
  document.getElementById('lm-friends-close')?.addEventListener('click',()=>{modal.classList.remove('open');modal.setAttribute('aria-hidden','true');});
  modal?.addEventListener('click',e=>{if(e.target===modal){modal.classList.remove('open');modal.setAttribute('aria-hidden','true');}});
  search?.addEventListener('input',()=>render(search.value));
  list?.addEventListener('click',async e=>{const btn=e.target.closest('[data-invite-friend]');if(!btn)return;const friend=friends.find(f=>Number(f.id)===Number(btn.dataset.inviteFriend));if(!friend)return;const url=roomUrl();const shareData={title:'Join my LearnMate coding room',text:`${friend.display_name||friend.username}, join me in Collaborative Code Lab. Room: ${room}`,url};try{if(navigator.share)await navigator.share(shareData);else{await navigator.clipboard.writeText(`${shareData.text}\n${url}`);status.textContent=`Invite link copied for @${friend.username}. Send it to them in your chat.`;}}catch(err){if(err.name!=='AbortError'){try{await navigator.clipboard.writeText(url);status.textContent=`Room link copied. Send it to @${friend.username}.`;}catch{window.prompt(`Copy this link and send it to @${friend.username}:`,url);}}}});
  document.getElementById('lm-friends-copy')?.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(roomUrl());status.textContent='Room link copied.';}catch{window.prompt('Copy room invitation link:',roomUrl());}});
})();
