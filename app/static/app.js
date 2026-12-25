const $=s=>document.querySelector(s);let activeChat=null,lastId=0,loading=false,hasMore=true,activeTab="messages";
function toast(s){const t=$("#toast");t.textContent=s;t.classList.remove("hidden");setTimeout(()=>t.classList.add("hidden"),5000)}
async function api(url,opts){const r=await fetch(url,opts);const d=await r.json();if(!r.ok)throw Error(d.error||"Ошибка");return d}
async function loadChats(){const chats=await api("/api/chats");const box=$("#chatList");box.innerHTML="";if(!chats.length){box.innerHTML='<div class="muted pad">Пока нет импортированных чатов</div>';return}
 chats.forEach(c=>{const el=document.createElement("div");el.className="chat-item"+(activeChat===c.id?" active":"");el.dataset.name=c.name.toLowerCase();el.innerHTML=`<div class="chat-name"></div><div class="chat-meta">${c.count} сообщений${c.last_message?" · "+c.last_message:""}</div>`;el.querySelector(".chat-name").textContent=c.name;el.onclick=()=>openChat(c.id,c.name,c.count);box.append(el)})}
async function openChat(id,name,count){activeChat=id;lastId=0;hasMore=true;$("#welcome").classList.add("hidden");$("#conversation").classList.remove("hidden");$("#chatTitle").textContent=name;$("#chatSub").textContent=count+" сообщений";$("#messages").innerHTML="";setTab("messages");await loadMessages(true);loadChats()}
function mediaHtml(m){if(!m.media_path)return "";const url="/media/"+m.media_path.replaceAll("\\","/").replace(/^media\//,"");const type=m.media_type;
 const safeUrl=url.replaceAll('"','%22');
 if(type==="photos")return `<button class="media-preview" type="button" data-kind="image" data-src="${safeUrl}" data-caption="${escapeAttr(m.media_path.split("/").pop())}"><img class="media" loading="lazy" src="${safeUrl}" alt="Фото"></button>`;
 if(type==="videos")return `<button class="media-preview media-preview-video" type="button" data-kind="video" data-src="${safeUrl}" data-caption="${escapeAttr(m.media_path.split("/").pop())}"><video class="media" muted preload="metadata" src="${safeUrl}"></video></button>`;
 if(type==="audio")return `<audio class="media" controls preload="none" src="${safeUrl}"></audio>`;
 return `<a class="file-link" href="${safeUrl}" target="_blank">📎 ${m.media_path.split("/").pop()}</a>`}
function escapeAttr(value){return String(value).replaceAll("&","&amp;").replaceAll('"',"&quot;").replaceAll("<","&lt;").replaceAll(">","&gt;")}
function openMedia(kind,src,caption){const modal=$("#mediaModal"),content=$("#mediaModalContent");content.innerHTML="";
 if(kind==="image"){const img=document.createElement("img");img.src=src;img.alt=caption||"Фото";content.append(img);}
 else if(kind==="video"){const video=document.createElement("video");video.src=src;video.controls=true;video.autoplay=true;video.playsInline=true;content.append(video);}
 $("#mediaModalCaption").textContent=caption||"";modal.classList.remove("hidden");document.body.classList.add("modal-open");$("#mediaModalClose").focus();}
function closeMedia(){const modal=$("#mediaModal");const video=modal.querySelector("video");if(video){video.pause();video.removeAttribute("src");video.load();}modal.classList.add("hidden");$("#mediaModalContent").innerHTML="";document.body.classList.remove("modal-open");}
function renderMessage(m){const el=document.createElement("div");el.className="bubble";const text=m.body||"";el.innerHTML="";if(m.sender){const s=document.createElement("div");s.className="sender";s.textContent=m.sender;el.append(s)}
 const b=document.createElement("div");b.textContent=text;el.append(b);const media=document.createElement("div");media.innerHTML=mediaHtml(m);el.append(media);const time=document.createElement("div");time.className="time";time.textContent=m.timestamp;el.append(time);el.dataset.id=m.id;return el}
function setTab(tab){activeTab=tab;document.querySelectorAll(".chat-tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
 const messages=tab==="messages";$("#messages").classList.toggle("hidden",!messages);$("#attachments").classList.toggle("hidden",messages);$("#messagesLoadMore").classList.toggle("hidden",!messages);$("#messageSearch").classList.toggle("hidden",!messages);
 if(!messages)loadAttachments(tab);
}
async function loadAttachments(tab){const box=$("#attachments");box.innerHTML='<div class="attachment-loading">Загрузка…</div>';
 try{const rows=await api(`/api/attachments?chat_id=${activeChat}&category=${tab}`);box.innerHTML="";
  if(!rows.length){box.innerHTML='<div class="attachment-empty">В этом разделе пока нет вложений</div>';return;}
  rows.forEach(m=>{const card=document.createElement("article");card.className=tab==="media"?"attachment-card media-card":"attachment-card file-card";
   const url="/media/"+m.media_path.replaceAll("\\","/").replace(/^media\//,"");const name=m.media_path.split(/[\\/]/).pop();
   if(tab==="media"){
    let preview="";
    if(m.media_type==="photos")preview=`<button class="media-preview attachment-thumb" type="button" data-kind="image" data-src="${url}" data-caption="${escapeAttr(name)}"><img loading="lazy" src="${url}" alt="Фото"></button>`;
    else if(m.media_type==="videos")preview=`<button class="media-preview attachment-thumb" type="button" data-kind="video" data-src="${url}" data-caption="${escapeAttr(name)}"><video muted preload="metadata" src="${url}"></video></button>`;
    else preview=`<div class="attachment-audio">🎵<audio controls preload="none" src="${url}"></audio></div>`;
    card.innerHTML=preview+`<div class="attachment-info"><div class="attachment-name"></div><div class="attachment-meta"></div></div>`;
   }else{
    card.innerHTML=`<div class="file-icon">📄</div><div class="attachment-info"><a class="attachment-name file-download"></a><div class="attachment-meta"></div></div><a class="download-icon" download>⬇</a>`;
    const link=card.querySelector(".file-download");link.href=url;link.download=name;link.textContent=name;card.querySelector(".download-icon").href=url;card.querySelector(".download-icon").download=name;
   }
   const nm=card.querySelector(".attachment-name");if(tab==="media")nm.textContent=name;
   card.querySelector(".attachment-meta").textContent=[m.sender,m.timestamp].filter(Boolean).join(" · ");box.append(card);
  });
 }catch(e){box.innerHTML='<div class="attachment-empty">Не удалось загрузить вложения</div>';toast(e.message)}
}
async function loadMessages(reset=false){
 if(!activeChat||loading||(!reset&&!hasMore))return;
 loading=true;
 const box=$("#messages");
 const oldHeight=box.scrollHeight,oldTop=box.scrollTop;
 try{
  const q=$("#messageSearch").value.trim();
  const url=`/api/messages?chat_id=${activeChat}&limit=100${q?"&q="+encodeURIComponent(q):""}${lastId?"&before="+lastId:""}`;
  const rows=await api(url);
  if(reset){box.innerHTML="";hasMore=true;}
  if(reset){rows.forEach(m=>box.append(renderMessage(m)));box.scrollTop=box.scrollHeight;}
  else if(rows.length){const frag=document.createDocumentFragment();rows.forEach(m=>frag.append(renderMessage(m)));box.prepend(frag);box.scrollTop=oldTop+(box.scrollHeight-oldHeight);}
  if(rows.length)lastId=rows[0].id;
  if(rows.length<100)hasMore=false;
  // Кнопка остаётся резервным способом загрузки, но обычно скрыта.
  $("#loadMore").style.display=hasMore?"inline-block":"none";
 }catch(e){toast(e.message)}finally{loading=false}
}
document.querySelectorAll(".chat-tab").forEach(b=>b.addEventListener("click",()=>setTab(b.dataset.tab)));
$("#importBtn").onclick=$("#welcomeImport").onclick=()=>$("#zipFile").click();
function showImportProgress(percent,stage,fileName){
 const overlay=$("#importOverlay");overlay.classList.remove("hidden");
 const value=Math.max(0,Math.min(100,Math.round(percent||0)));
 $("#importProgressBar").style.width=value+"%";$("#importPercent").textContent=value+"%";
 $("#importStage").textContent=stage||"Импорт…";$("#importFileName").textContent=fileName||"";
}
function hideImportProgress(){setTimeout(()=>$("#importOverlay").classList.add("hidden"),700)}
function uploadImport(file){return new Promise((resolve,reject)=>{
 const xhr=new XMLHttpRequest();const fd=new FormData();fd.append("file",file);
 xhr.open("POST","/api/import");xhr.responseType="json";
 xhr.upload.onprogress=e=>{if(e.lengthComputable){const pct=Math.round(e.loaded/e.total*35);showImportProgress(pct,"Загрузка ZIP-архива…",file.name);}};
 xhr.upload.onload=()=>showImportProgress(35,"Архив передан. Начинается обработка…",file.name);
 xhr.onload=()=>{let data=xhr.response;if(!data){try{data=JSON.parse(xhr.responseText)}catch(_){data={error:"Сервер вернул некорректный ответ."}}}if(xhr.status>=200&&xhr.status<300)resolve(data);else reject(new Error(data.error||"Ошибка импорта"));};
 xhr.onerror=()=>reject(new Error("Не удалось связаться с сервером."));xhr.onabort=()=>reject(new Error("Импорт отменён."));xhr.send(fd);
 // Во время обработки архива сервер сообщает реальный этап и процент.
 let stopped=false;const poll=async()=>{if(stopped)return;try{const state=await api("/api/import-progress");if(state.active&&state.percent>=35)showImportProgress(state.percent,state.stage,file.name);else if(!state.active&&state.percent===100)showImportProgress(100,state.stage,file.name);}catch(_){}if(!stopped)setTimeout(poll,500);};poll();
 xhr.addEventListener("loadend",()=>{stopped=true;});
 });}
$("#zipFile").onchange=async e=>{const f=e.target.files[0];if(!f)return;showImportProgress(0,"Подготовка к загрузке…",f.name);try{const r=await uploadImport(f);showImportProgress(100,"Импорт завершён",f.name);toast(`Чат «${r.chat}»: добавлено ${r.added}, пропущено ${r.skipped} дубликатов.`);await loadChats();}catch(err){$("#importStage").textContent="Ошибка: "+err.message;$("#importProgressBar").style.background="#d9534f";toast("Импорт не выполнен: "+err.message);}finally{hideImportProgress();e.target.value="";$("#importProgressBar").style.background="";}};
$("#loadMore").onclick=()=>loadMessages(false);
$("#messages").addEventListener("scroll",()=>{
 if($("#messages").scrollTop<=120&&hasMore&&!loading)loadMessages(false);
});
$("#messageSearch").onkeydown=e=>{if(e.key==="Enter"){lastId=0;hasMore=true;loadMessages(true)}};
$("#chatFilter").oninput=e=>{const q=e.target.value.toLowerCase();document.querySelectorAll(".chat-item").forEach(x=>x.style.display=x.dataset.name.includes(q)?"":"none")};
loadChats().catch(e=>toast(e.message));
// Обработчик в capture-фазе: гарантированно перехватываем нажатие до любых
// возможных обработчиков ссылок/родительских элементов.
document.addEventListener("click",e=>{const btn=e.target.closest(".media-preview");if(btn){e.preventDefault();e.stopPropagation();openMedia(btn.dataset.kind,btn.dataset.src,btn.dataset.caption);}},true);
$("#mediaModalClose").onclick=closeMedia;
$("#mediaModal").addEventListener("click",e=>{if(e.target===$("#mediaModal"))closeMedia();});
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("#mediaModal").classList.contains("hidden"))closeMedia();});
