let groups=[], progress={},contacts=[],letters=[],thread=null, ops=null, brand={name:'Eduvia',logo:''};
let reportIndex=-1, period=7, lastPulse=0, lastAction=0;
const days=['Libre','Lundi','Mardi','Mercredi','Jeudi','Vendredi','Samedi','Dimanche'];
const tr=(fr,ar)=>S.ar?ar:fr;
const options=(values,selected)=>values.map(v=>`<option ${v===selected?'selected':''} value="${esc(v)}">${esc(v)}</option>`).join('');
function schoolReset(){
  clearReading();
  groups=[];progress={};contacts=[];letters=[];thread=ops=null;reportIndex=-1;period=7;
}
function toolsBar(){
  const unread=contacts.reduce((n,c)=>n+c.unread,0);
  return `<div class="row tools">${S.role==='teacher'?`<button onclick="go('planning')">Classes et planning</button><button class="gh" onclick="reportIndex=-1;go('report')">Bilans</button>`:''}
   <button class="gh" onclick="openInbox()">Messagerie <span class="unread">${unread||''}</span></button></div>`;
}
function profileFields(k,i){
  return `<div class="row"><label>Classe <select onchange="K[${i}].group=this.value;save()"><option value="">Sans classe</option>${options(groups,k.group)}</select></label>
   <button class="gh" onclick="reportIndex=${i};go('report')">Fiche individuelle</button></div>`;
}
async function addGroup(event){
  event.preventDefault();
  const value=$('#new-group').value.trim();
  if(!value||groups.includes(value))return toast('Choisis un nom de classe unique.');
  groups.push(value);
  if(!await save())groups.pop();
  draw()
}
async function manageGroup(i,remove){
  const name=groups[i];
  if(remove&&(K.some(k=>k.group===name)||L.some(l=>l.groups?.includes(name))))
    return toast('Réaffecte d’abord les élèves et les cours de cette classe.');
  const next=remove?'':prompt('Nouveau nom de la classe',name)?.trim();
  if(remove&&!confirm('Supprimer la classe vide '+name+' ?'))return;
  if(!remove&&(!next||next===name))return;
  if(!remove&&(next.length>60||groups.includes(next)))return toast('Choisis un nom unique de 60 caractères maximum.');
  const previous=structuredClone({groups,K,L});
  if(remove)groups.splice(i,1);
  else{
    groups[i]=next;
    K.forEach(k=>{if(k.group===name)k.group=next});
    L.forEach(l=>{if(l.groups)l.groups=l.groups.map(g=>g===name?next:g)});
  }
  if(!await save())({groups,K,L}=previous);
  draw()
}
function planning(){
  return `<main class="wrap"><h1>Classes et planning</h1>
  <section class="c"><form class="row" onsubmit="addGroup(event)"><label>Nouvelle classe <input id="new-group" maxlength="60" required placeholder="Classe A"></label><button>Créer</button></form>
  ${groups.map((g,i)=>`<div class="row"><b>${esc(g)}</b> · ${K.filter(k=>k.group===g).map(k=>esc(k.n)).join(', ')||'Aucun élève'}
    <button class="gh" onclick="manageGroup(${i},false)">Renommer</button>
    <button class="gh" onclick="manageGroup(${i},true)">Supprimer</button></div>`).join('')}
  <button class="gh" onclick="go('kids')">Affecter les élèves</button></section>
  <section class="c"><h2>Semaine type</h2>${week(L)}</section>
  <h2>Diffusion et exercices</h2><p>Sans sélection, le cours validé est visible par tous tes élèves. Une classe et des élèves sélectionnés cumulent leurs accès.</p>
  ${L.map((l,i)=>`<details class="c"><summary>${esc(l.ti)} · ${l.ok?'Publié':'Brouillon'} · ${days[l.day||0]}</summary>
  <form onsubmit="savePlan(event,${i})"><p><label>Jour recommandé <select name="day">${options(days,days[l.day||0])}</select></label></p>
  <fieldset><legend>Classes</legend>${groups.map(g=>`<label><input name="group" type="checkbox" value="${esc(g)}" ${l.groups?.includes(g)?'checked':''}> ${esc(g)}</label>`).join('')||'Aucune classe'}</fieldset>
  <fieldset><legend>Élèves</legend>${K.map(k=>`<label><input type="checkbox" name="student" value="${esc(k.id)}" ${l.students?.includes(k.id)?'checked':''}> ${esc(k.n)}</label>`).join('')||'Aucun élève'}</fieldset>
  <h3>Exercice corrigé</h3>
  <button class="gh" type="button" onclick="generateQuestion(this,${i})">Générer avec l’IA</button>
  <div class="editor"><label>Question <input name="prompt" maxlength="500" value="${esc(l.question?.prompt||'')}"></label>
  ${[0,1,2,3].map(j=>`<label>Choix ${j+1} <input name="choice" maxlength="250" value="${esc(l.question?.choices[j]||'')}"></label>`).join('')}
  <label>Numéro correct <input name="correct" min="1" max="4" type="number" value="${(l.question?.correct||0)+1}"></label>
  <label>Explication <textarea maxlength="1000" name="explanation">${esc(l.question?.explanation||'')}</textarea></label></div>
  <p>Vérifie les réponses avant enregistrement. Vide la question pour retirer l’exercice.</p>
  <button>Enregistrer le planning et l’exercice</button></form></details>`).join('')||'Importe un cours pour commencer.'}</main>`;
}
function week(list){
  return [...days.slice(1),days[0]].map(day=>{
    const lessons=list.filter(l=>days[l.day||0]===day);
    return lessons.length?`<div class="student row"><b>${day}</b>${lessons.map(l=>S.role==='kid'?`<button class="gh" onclick="go('read',${l.id})">${esc(l.ti)}</button>`:esc(l.ti)).join(' · ')}</div>`:''
  }).join('')||'<p>Aucun cours.</p>';
}
async function generateQuestion(button,i){
  const form=button.form;button.disabled=true;button.textContent='Génération…';
  try{
    const q=await postJSON('/api/generate',{id:L[i].id});
    form.elements.prompt.value=q.prompt;
    form.querySelectorAll('[name=choice]').forEach((input,j)=>input.value=q.choices[j]||'');
    form.elements.correct.value=q.correct+1;form.elements.explanation.value=q.explanation;
  }catch(e){toast(e.message)}finally{button.disabled=false;button.textContent='Générer avec l’IA'}
}
async function savePlan(event,i){
  event.preventDefault();
  const f=new FormData(event.currentTarget), old=L[i];
  const prompt=f.get('prompt').trim(),choices=f.getAll('choice').map(c=>c.trim());
  while(choices.length&&!choices.at(-1))choices.pop();
  const correct=Number(f.get('correct'))-1,explanation=f.get('explanation').trim();
  if(prompt&&(choices.length<2||choices.some(c=>!c)||new Set(choices).size!==choices.length||correct<0||correct>=choices.length||!explanation))
    return toast('Indique 2 à 4 choix distincts, la bonne réponse et son explication.');
  L[i]={...old,day:days.indexOf(f.get('day')),students:f.getAll('student'),groups:f.getAll('group'),question:prompt?{prompt,choices,correct,explanation}:null};
  if(!await save()){L[i]=old;return}
  draw();toast('Planning enregistré.')
}

function summaryFor(k){
  const data=progress[k.id]||{courses:[],daily:[]},rows=stats.filter(r=>r.child===k.id);
  const subjects=Object.keys(SUB).map(m=>{
    const list=data.courses.filter(c=>c.m===m);
    const s=totals(rows.filter(r=>list.some(c=>c.id===r.lesson)));
    return {label:SUB[m],...s,completed:list.filter(c=>c.done).length,size:list.length}
  }).filter(s=>s.size);
  const today=Math.floor(Date.now()/86400000);
  const series=Array.from({length:period},(_,i)=>{
    const day=today-period+1+i;
    return data.daily.find(r=>r.day===day)||{day,seconds:0,total:0,wins:0}
  });
  const seconds=series.reduce((n,r)=>n+r.seconds,0);
  const text=[k.n+' · '+period+' jours · '+Math.floor(seconds/60)+' min '+seconds%60+' s',
    ...subjects.map(s=>s.label+' · '+s.completed+'/'+s.size+' cours terminés · réussite globale '+s.rate)].join('\n');
  return {data,subjects,series,seconds,text,rows}
}
function studentReport(k,i){
  const {data,subjects,series,seconds,rows}=summaryFor(k);
  const max=Math.max(60,...series.map(r=>r.seconds));
  return `<article class="c individual"><h2>${esc(k.n)} ${k.group?'· '+esc(k.group):''}</h2>
  <p>Temps au premier plan · ${Math.floor(seconds/60)} min ${seconds%60} s sur ${period} jours</p>
  <div class="chart">${series.map(r=>{
    const label=new Date(r.day*86400000).toLocaleDateString('fr-FR',{timeZone:'UTC',day:'numeric',month:'short'})+' · '+r.seconds+' s · '+r.wins+'/'+r.total;
    return `<div tabindex="0" title="${label}" aria-label="${label}" style="height:${Math.max(2,r.seconds/max*100)}%"></div>`
  }).join('')}</div><div class="row"><small>Il y a ${period-1} jours</small><span class="sp"></span><small>Aujourd’hui</small></div>
  <h3>Progression globale</h3>${subjects.map(s=>`<p><b>${s.label}</b> · ${s.completed}/${s.size} terminés · ${s.wins}/${s.count} réponses justes (${s.rate})</p>`).join('')}
  ${data.courses.map(c=>{
    const r=rows.find(x=>x.lesson===c.id);
    return `<p>${c.done?'✓ Terminé':'À terminer'} · ${esc(c.ti)} ${r&&r.total>r.wins?`<strong> · À revoir (${r.total-r.wins} erreur(s))</strong>`:''}</p>`
  }).join('')||'Aucun cours affecté.'}
  <div class="row"><button class="gh" onclick="askAdvice(this,${i})">Conseil pédagogique IA</button>
  ${S.role==='teacher'?`<button onclick="printOne(${i})">Imprimer / PDF</button>`:''}</div><p role="status" class="advice"></p></article>`
}
function reports(){
  return `<div class="row tools"><button class="${period===7?'':'gh'}" onclick="period=7;draw()">7 jours</button><button class="${period===30?'':'gh'}" onclick="period=30;draw()">30 jours</button>
    <button class="gh" onclick="refreshStats()">Actualiser</button></div>
    ${K.map((k,i)=>reportIndex===-1||reportIndex===i?studentReport(k,i):'').join('')||'<p>Aucun élève lié.</p>'}`
}
function printOne(i){
  if(S.role!=='teacher')return;
  const old=reportIndex;reportIndex=i;draw();window.print();reportIndex=old;draw();
}
async function askAdvice(button,i){
  const box=button.closest('article').querySelector('.advice');button.disabled=true;box.textContent='Analyse…';
  try{box.textContent=(await postJSON('/api/advice',{child:K[i].id})).text}
  catch(e){box.textContent=e.message}finally{button.disabled=false}
}

async function pollInbox(){
  const role=S.role;
  if(!['parent','teacher'].includes(role))return;
  try{
    const list=await api('/api/contacts');
    if(S.role!==role)return;
    const count=list.reduce((n,c)=>n+c.unread,0),old=contacts.reduce((n,c)=>n+c.unread,0);
    contacts=list;
    if(count>old)toast('Nouveau message · '+count+' non lu(s)');
    document.querySelectorAll('.unread').forEach(el=>el.textContent=count||'');
    if(S.pg==='inbox'&&!thread)draw();
  }catch{}
}
async function openInbox(){
  thread=null;letters=[];await pollInbox();if(['parent','teacher'].includes(S.role))go('inbox');
}
async function conversation(i){
  const c=contacts[i];
  try{
    const rows=await api('/api/messages?thread='+encodeURIComponent(c.id));
    if(S.pg!=='inbox')return;
    thread=c;letters=rows;c.unread=0;draw();
    const feed=$('#feed');if(feed)feed.scrollTop=feed.scrollHeight;
  }catch(e){toast(e.message)}
}
function inbox(){
  const index=contacts.findIndex(c=>c.id===thread?.id);
  return `<main class="wrap"><h1>Messagerie <span class="unread"></span></h1>
    ${!thread||index<0?contacts.map((c,i)=>`<button class="c metric" onclick="conversation(${i})">${esc(c.name)} · ${esc(c.peer)} ${c.unread?'('+c.unread+' non lu(s))':''}</button>`).join('')||'<p>Aucun lien parent-professeur actif.</p>':`
    <div class="row"><button class="gh" onclick="thread=null;draw()">Conversations</button><b>${esc(thread.name)} · ${esc(thread.peer)}</b>
    <button class="gh" onclick="conversation(${index})">Actualiser</button></div>
    <div id="feed" class="c" role="log">${letters.map(m=>`<article class="student"><small>${esc(m.sender)} · ${esc(m.kind)} · ${new Date(m.stamp*1000).toLocaleString('fr-FR')}</small><p>${esc(m.message)}</p></article>`).join('')||'Premier échange'}</div>
    <form class="c" onsubmit="sendLetter(event)"><label>Type <select name="kind">${options(['Message','Observation','Difficulté','Bilan'],'Message')}</select></label>
    <button type="button" class="gh" onclick="includeReport(this.form)">Insérer le bilan</button>
    <textarea name="message" required maxlength="4000" aria-label="Message" rows="4"></textarea><button>Envoyer</button></form>`}</main>`
}
function includeReport(form){
  const k=K.find(k=>k.id===thread.child);
  if(!k)return;
  form.elements.kind.value='Bilan';form.elements.message.value=summaryFor(k).text;
}
async function sendLetter(event){
  event.preventDefault();
  const form=event.currentTarget, target=thread.id;
  try{
    await postJSON('/api/messages',{thread:target,text:form.elements.message.value,kind:form.elements.kind.value});
    if(thread?.id===target)await conversation(contacts.findIndex(c=>c.id===target))
  }catch(e){toast(e.message)}
}

function adminPanel(){
  const teachers=directory.accounts.filter(a=>a.role==='teacher').map(a=>a.username);
  return `${directory.legacy||directory.archived?.length?`<section class="c"><h2>Données sans professeur</h2>
   <p>Les anciens cours et élèves ne sont pas encore attribués. Sélectionne leur responsable avant de poursuivre.</p>
   ${teachers.length?`<label>Source <select id="legacy-source">${directory.legacy?'<option value="">Ancienne classe partagée</option>':''}
   ${(directory.archived||[]).map(id=>`<option value="${esc(id)}">${esc(id.split(':').slice(1).join(' · '))}</option>`).join('')}</select></label>
   <select id="legacy-owner" aria-label="Responsable">${options(teachers,'')}</select>
   <button onclick="assignLegacy()">Rattacher les données</button>`:'Crée un compte professeur.'}</section>`:''}
   <details class="c"><summary>Nom et logo de l’établissement</summary>
   <form onsubmit="saveBrand(event)"><label>Nom <input name="name" required maxlength="60" value="${esc(brand.name)}"></label>
   <label>Logo PNG, JPEG ou WebP (120 Ko) <input name="image" type="file" accept="image/png,image/jpeg,image/webp"></label>
   <label><input type="checkbox" name="remove"> Retirer le logo</label><button>Enregistrer</button></form></details>
   <button class="gh" onclick="openOps()">Services, coûts, sauvegardes et journaux</button>`
}
async function assignLegacy(){
  const teacher=$('#legacy-owner').value;
  if(!confirm('Attribuer les données sélectionnées à '+teacher+' ?'))return;
  try{await postJSON('/api/assign-legacy',{teacher,source:$('#legacy-source').value});await reloadDirectory()}catch(e){toast(e.message)}
}
async function saveBrand(event){
  event.preventDefault();
  const form=event.currentTarget,file=form.elements.image.files[0];
  if(file&&file.size>120000)return toast('Logo trop volumineux.');
  try{
    let logo=form.elements.remove.checked?'':brand.logo;
    if(file)logo=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(file)});
    brand=await api('/api/branding',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:form.elements.namedItem('name').value.trim(),logo})});
    draw()
  }catch(e){toast(e.message)}
}
async function showConsumption(){
  const dialog=$('#usage-dialog'), content=$('#usage-content');
  if(!dialog.open)dialog.showModal();
  content.textContent='Chargement…';
  try{
    const data=await api('/api/operations');
    if(!dialog.isConnected||S.role!=='admin')return;
    dialog.usage=data.consumption;
    renderConsumption();
  }catch(e){content.textContent=e.message}
}
function renderConsumption(){
  const usage=$('#usage-dialog').usage;
  if(!usage)return;
  const stats=usage[$('#usage-period').value];
  const q=usage.quotas, snap=q.snapshot;
  const bar=(left,max)=>`<meter aria-label="Part gratuite restante" min="0" max="${max}" value="${left}" low="${max*.15}" high="${max*.4}" optimum="${max}" style="width:100%;height:1.4em"></meter>`;
  const fmt=n=>n.toLocaleString('fr-FR');
  $('#usage-content').innerHTML=`
    <section class="c"><h3>Texte · ${esc(usage.model||'Modèle non configuré')}</h3>
    <strong style="font-size:1.6em">${fmt(stats.incoming+stats.outgoing)} tokens</strong>
    <p>${fmt(stats.incoming)} en entrée · ${fmt(stats.outgoing)} en sortie</p>
    <small>${fmt(stats.calls)} réponses. Les totaux incluent tous les modèles de texte utilisés.</small></section>
    <section class="c"><h3>Images · FLUX.1 Schnell</h3>
    <strong style="font-size:1.6em">${fmt(stats.images)} image${stats.images===1?'':'s'}</strong>
    <p>${fmt(stats.neurons)} neurones Cloudflare estimés</p>
    <p>Whisper · ${fmt(stats.minutes)} min de transcription · ${fmt(stats.voiceNeurons)} neurones estimés</p></section>
    <h3>Marge gratuite estimée</h3>
    <p>Ces repères restent quotidiens, même en vue cumulée. Le forfait et les usages hors Eduvia ne sont pas vérifiés.</p>
    ${q.groq?`<section class="c"><h3>Groq · offre gratuite</h3>
    <strong>${fmt(q.groq.tokens)} tokens restants sur 200 000</strong>
    ${bar(q.groq.tokens,200000)}
    <p>${fmt(q.groq.calls)} requêtes restantes sur 100 selon les réponses enregistrées sur 24 h. La première limite atteinte peut interrompre le service.</p>
    <small>Les limites par minute s’appliquent aussi. Sur l’offre gratuite, atteindre une limite ne déclenche pas d’achat.</small></section>`:''}
    ${snap?`<p>Dernier relevé Groq du ${new Date(snap.stamp*1000).toLocaleString('fr-FR')} · ${fmt(snap.remaining)} requêtes restantes sur ${fmt(snap.ceiling)} pour la journée à cet instant.</p>`:''}
    <section class="c"><h3>Cloudflare · FLUX et Whisper</h3>
    <strong>${fmt(q.neurons)} neurones restants sur 10 000</strong>
    ${bar(q.neurons,10000)}
    <p>Environ ${fmt(q.images)} images supplémentaires ou ${fmt(q.minutes)} minutes de transcription si un seul service utilise le solde.</p>
    <small>Quota partagé renouvelé à minuit UTC. Estimation à partir des images générées et des durées enregistrées depuis l’activation du suivi. Le forfait gratuit bloque les appels au-delà du quota. Sur Workers Paid, le dépassement est facturé.</small></section>
    <a href="https://console.groq.com/settings/limits" target="_blank" rel="noopener">Limites Groq</a> · <a href="https://dash.cloudflare.com/" target="_blank" rel="noopener">Tableau de bord Cloudflare</a>`;
}
async function openOps(){
  try{
    const data=await api('/api/operations');
    if(S.role!=='admin')return;
    ops=data;if(S.pg==='ops')draw();else go('ops')
  }catch(e){toast(e.message)}
}
function maintenance(){
  const events=rows=>rows.map(r=>`<p>${new Date(r.stamp*1000).toLocaleString('fr-FR')} · ${esc(r.role)} · ${esc(r.action)} · HTTP ${r.status}</p>`).join('')||'Aucune entrée';
  return `<main class="wrap"><h1>Maintenance</h1><button onclick="openOps()">Actualiser</button>
  <section class="c"><h2>Services</h2><p>Serveur et SQLite accessibles</p>
  <p>IA · ${esc(ops.llm)} · ${ops.calls} réponses · ${ops.incoming} jetons entrants · ${ops.outgoing} sortants</p>
  <p>Estimation IA cumulée · ${ops.cost==null?'Tarifs non renseignés ou aucune consommation':ops.cost.toFixed(5)+' USD'}</p>
  <p>Audio · ${esc(ops.audio)} · ${ops.audioCalls} requêtes</p></section>
  <section class="c"><h2>Sauvegardes quotidiennes</h2>${ops.backups.map(b=>`<p>${b.day} · ${b.status}</p>`).join('')||'En attente du premier passage.'}</section>
  <details class="c"><summary>Dernières erreurs</summary>${events(ops.errors)}</details>
  <details class="c"><summary>Journal d’activité</summary>${events(ops.events)}</details></main>`
}

function voiceGuide(){
  const help=tr('Dis « mes cours », « cours numéro un », « lis », « description », « exercice », « réponse deux », « pause », « retour » ou « déconnexion ».',
    'قل دروسي، الدرس رقم واحد، اقرأ، وصف، تمرين، الجواب اثنان، توقف، رجوع أو خروج.',
    'قول دروسي، الدرس رقم واحد، قرا، وصف، تمرين، الجواب جوج، وقف، رجع ولا خروج.');
  if(!hasH('deaf'))say(help);
  toast(help)
}
function spokenList(){
  return L.length?L.map((l,i)=>(i+1)+'. '+l.ti).join('. '):tr('Aucun cours disponible.','لا توجد دروس.','ما كاينينش دروس دابا.')
}
function greet(){
  if(!autoVoice())return;
  say(tr('Bonjour, ça va ? Comment puis-je vous aider ?', 'مرحبًا، كيف حالكم؟ كيف يمكنني مساعدتكم؟', 'سلام، لاباس؟ كيفاش نقدر نعاونكم؟'))
}
function quizAudio(){
  if(!quiz)return;
  const text=quiz.result?quiz.result.title+'. '+quiz.result.explanation:
    (quiz.prompt||tr('Quel est le titre de ce cours ? ','ما عنوان الدرس؟ ')+quiz.lesson.r)+'. '+quiz.choices.map((c,i)=>(i+1)+'. '+c).join('. ');
  const instruction=autoVoice()&&!quiz.result?tr(' Réponds en disant le numéro de ton choix.',' قل رقم الجواب الذي اخترته.') : '';
  say(text+instruction,lg(quiz.lesson))
}
function launchExercise(l){
  if(!l?.question)return startQuiz();
  quiz={lesson:l,prompt:l.question.prompt,choices:l.question.choices};
  if(S.pg!=='quiz')go('quiz');else draw();
  if(autoVoice())quizAudio()
}
function schoolVoice(x){
  const numbers=['un une واحد الأولى الاول الاولى 1 ١','deux اثنان جوج الثاني الثانية 2 ٢','trois ثلاثة تلاتة الثالث الثالثة 3 ٣','quatre اربعة أربعة الرابع الرابعة 4 ٤'];
  const last=x.trim().split(' ').at(-1);
  const n=/^\d+$/.test(last)?Number(last)-1:numbers.findIndex(words=>words.split(' ').includes(last));
  if(/^(aide|aide moi|au secours|مساعدة|عاونّي|عاوني|ساعدني)$/.test(x))voiceGuide();
  else if(/deconnexion|deconnecte|خروج/.test(x))quit();
  else if(S.pg==='read'&&hasH('calm')&&!reading?.original&&/^(etape suivante|التالي|المرحلة التالية|etape precedente|المرحلة السابقة)$/.test(x))readingOption(/precedente|السابقة/.test(x)?-1:1);
  else if(/^(retour|رجوع|رجع)$/.test(x)){if(S.pg!=='home')back();else greet()}
  else if(/^(accueil|الرئيسية)$/.test(x)){S.h=[];S.pg='home';draw();greet()}
  else if(/mes cours|liste des cours|دروسي/.test(x)){S.f='all';if(S.pg!=='lib')go('lib');say(spokenList())}
  else if(n>=0&&L[n]&&/^(?:(?:ouvre|affiche|lis) )?(?:le )?(?:cours|lecon)(?: numero)? \S+$|^(?:(?:افتح|حل) )?(?:ال)?درس(?: رقم)? \S+$/.test(x))go('read',L[n].id);
  else if(S.pg==='quiz'&&quiz&&!quiz.result&&quiz.choices.some(v=>nz(v)===x))answerQuiz(quiz.choices.findIndex(v=>nz(v)===x));
  else if(S.pg==='quiz'&&quiz&&!quiz.result&&n>=0&&n<quiz.choices.length)answerQuiz(n);
  else if(S.pg==='quiz'&&quiz&&/repete|عاود|كرر/.test(x))quizAudio();
  else if(S.pg==='quiz'&&quiz?.result&&/suivant|continue|التالي|كمل/.test(x))nextQuiz();
  else if(/^(exercice|quiz|تمرين|ouvre le quiz|ouvre l exercice)$/.test(x))launchExercise(S.pg==='read'?cur():L.find(l=>l.question)||cur());
  else if(/cours termine|termine le cours|j ai termine|انهيت|سالي/.test(x)&&S.pg==='read')finishLesson();
  else if(/وصف|الصورة/.test(x))readDesc();
  else if(/^(قرا|اقرا|اقرأ)$/.test(x))readText();
  else if(/^(وقف|توقف)$/.test(x))pause();
  else if(/^(كمل|تابع)$/.test(x))resume();
  else if(/^(التالي|السابق)$/.test(x))nextL(x==='التالي'?1:-1);
  else if(/^(الرياضيات|الحساب|العربية|الفرنسية)$/.test(x))openSub(/حساب|رياضيات/.test(x)?'math':x==='العربية'?'arabe':'francais');
  else if(/^(الدردشة|هضر معايا)$/.test(x))go('chat');
  else if(/^(reglages|parametres|الاعدادات)$/.test(x))go('set');
  else if(/plus lentement|بشوية/.test(x)){S.speed=Math.max(.5,(S.speed||1)-.2);if(S.pg==='read')readText()}
  else if(/plus vite|بالزربة/.test(x)){S.speed=Math.min(1.5,(S.speed||1)+.2);if(S.pg==='read')readText()}
  else if(/^(repete|عاود|كرر)$/.test(x)){if(P.txt)say(P.txt,P.lg,P.k);else greet()}
  else return false;
  return true
}
function nextQuiz(){
  const exercises=L.filter(l=>l.question);
  if(exercises.length)launchExercise(exercises[(exercises.indexOf(quiz.lesson)+1)%exercises.length]);
  else startQuiz()
}
function pictureEditor(s,j){
  return `<div class="scene" id="scene-${j}">${s.picture?`<img alt="" src="${esc(s.picture)}">`:esc(s.e)}</div>
   <label>Illustration <input type="file" accept="image/jpeg,image/png,image/webp" onchange="previewPicture(this,${j})"></label>

   <button class="gh" type="button" onclick="document.getElementById('scene-${j}').replaceChildren()">Retirer l’image</button>`
}
async function previewPicture(input,j){
  const file=input.files[0];if(!file)return;
  const status=$('#course-edit-status');
  try{
    if(file.size>8000000||!['image/png','image/jpeg','image/webp'].includes(file.type))throw Error('Choisis une image PNG, JPEG ou WebP de moins de 8 Mo.');
    const image=await createImageBitmap(file);
    const canvas=document.createElement('canvas'),ratio=Math.min(1,640/Math.max(image.width,image.height));
    canvas.width=Math.max(1,Math.round(image.width*ratio));canvas.height=Math.max(1,Math.round(image.height*ratio));
    const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
    ctx.drawImage(image,0,0,canvas.width,canvas.height);image.close();
    const img=document.createElement('img');img.alt='';img.src=canvas.toDataURL('image/jpeg',.78);
    if(img.src.length>350000)throw Error('Image trop volumineuse.');
    if(input.isConnected){$('#scene-'+j).replaceChildren(img);input.form.elements.namedItem('description-'+j).value=''}
  }catch(e){status.textContent=e.message}
}
let reading=null;
function clearReading(){
  reading?.request?.abort();
  reading=null;
}
function prepareReading(lesson){
  const profile=H().sort().join(',');
  if(reading?.source===lesson&&reading.kid===S.kid&&reading.profile===profile)return;
  clearReading();
  const state=reading={source:lesson,kid:S.kid,profile,step:0,original:false,split:false};
  if(S.role!=='kid'||!H().some(h=>['dys','calm','blind','audioOnly','deaf'].includes(h)))return;
  state.active=true;
  state.request=new AbortController();
  const timer=setTimeout(()=>state.request?.abort(),90000);
  postJSON('/api/reading',{id:lesson.id},state.request.signal).then(data=>{
    if(!data.adapted||reading!==state)return;
    state.adapted={...lesson,r:data.summary,sl:lesson.sl.map((s,i)=>({
      ...s,t:data.slides[i].text
    }))};
  }).catch(()=>{state.adapted=null}).finally(()=>{
    clearTimeout(timer);
    state.request=null;
    if(reading!==state||S.pg!=='read'||S.kid!==state.kid||cur()!==lesson)return;
    const panel=$('#reading-panel');
    if(panel){
      const focus=panel.contains(document.activeElement)?document.activeElement.id:null;
      panel.innerHTML=readingPanel();
      if(focus)document.getElementById(focus)?.focus({preventScroll:true});
      stat();
    }
    if(state.speak&&state.speak.id===P.id&&!state.original)readText();
  });
}
function readingLesson(){
  if(!reading||reading.source!==cur())return cur();
  const lesson=(!reading.original&&reading.adapted)||reading.source;
  return hasH('calm')&&!reading.original&&lesson.sl.length?
    {...lesson,sl:[lesson.sl[reading.step]]}:lesson;
}
function readingOption(action){
  stop();
  reading.speak=null;
  if(action==='original')reading.original=!reading.original;
  if(action==='split')reading.split=!reading.split;
  if(typeof action==='number')reading.step=Math.max(0,Math.min(reading.source.sl.length-1,reading.step+action));
  $('#reading-panel').innerHTML=readingPanel();
  if(typeof action==='number')$('#reading-step')?.focus();
  else $('#reading-'+action)?.focus();
  if(autoVoice())readText();
}
function readingTools(){
  if(!reading.active)return '';
  const {request,original,adapted,source,step,split}=reading;
  const note=original?tr('Texte original','النص الأصلي'):request?tr('Minou prépare le cours…','مينو يحضّر الدرس…'):
    adapted?tr('Texte adapté par Minou','نص مبسّط من مينو'):tr('Texte original avec aides de lecture','النص الأصلي مع وسائل القراءة');
  const count=source.sl.length;
  const canSplit=hasH('dys')&&source.l==='fr'&&
    [readingLesson().r,...readingLesson().sl.map(s=>s.t)].some(t=>
      t.toLowerCase().match(/\p{L}+/gu)?.some(w=>syllableWords.has(w)));
  return `<div class="c reading-tools"><div class="row"><strong class="sp" role="status">${note}</strong>
    <button id="reading-original" class="gh" onclick="readingOption('original')">${original?tr('Avec les aides','مع المساعدة'):tr('Voir l’original','النص الأصلي')}</button>
    ${!original&&canSplit?`<button id="reading-split" aria-pressed="${split}" onclick="readingOption('split')">${tr('Syllabes','المقاطع')} ${split?'✓':''}</button>`:''}</div>
    ${!original&&hasH('calm')&&count>1?`<div class="row steps">
      <button class="gh" onclick="readingOption(-1)" ${step===0?'disabled':''}>${tr('Étape précédente','المرحلة السابقة')}</button>
      <strong id="reading-step" tabindex="-1" aria-live="polite">${tr('Étape','المرحلة')} ${step+1} / ${count}</strong>
      <button onclick="readingOption(1)" ${step===count-1?'disabled':''}>${tr('Étape suivante','المرحلة التالية')}</button></div>`:''}</div>`;
}
// Written syllables only. Never guess a split for an unknown word.
const syllableWords=new Map(['ba-na-ne','to-ma-te','ca-rot-te','poi-re','pom-me','o-ran-ge','rai-sin','lé-gu-mes','a-ni-maux','mou-ton','la-pin','pa-pil-lon','pa-nier','mar-ché','sa-la-de','po-ti-ron','bro-co-li','con-com-bre','pa-ta-te','a-bri-cot','a-na-nas','fro-ma-ge','pe-tit','pe-ti-te','cou-leur','cou-leurs','é-co-le','ma-tin','ma-ti-née','so-leil','mé-té-o','jar-din','ar-ro-se','ra-ci-ne','ra-ci-nes','na-ri-nes','cho-co-lat','é-lé-phant','gi-ra-fe','che-val','ca-nard','mai-son','oi-seau','hi-ver','é-té','prin-temps','en-fant','en-fants'].map(w=>[w.replaceAll('-',''),w.split('-')]));
function readingText(text,highlight=-1){
  if(!hasH('dys')||reading?.original)return esc(text);
  let end=0,html='';
  for(const match of text.matchAll(/[\p{L}\p{M}\p{N}]+/gu)){
    const word=match[0],start=match.index;
    html+=esc(text.slice(end,start)).replace(/([.!?؟])\s+/gu,'$1<br>');
    end=start+word.length;
    const parts=reading?.split&&syllableWords.get(word.toLowerCase());
    let pos=0;
    const output=parts?parts.map(part=>{
      const syllable=word.slice(pos,pos+part.length);
      pos+=part.length;
      return `<span>${esc(syllable)}</span>`;
    }).join(''):esc(word);
    const content=parts?`<span class="syllables">${output}</span>`:output;
    html+=highlight>=start&&highlight<end?`<mark>${content}</mark>`:content;
  }
  return html+esc(text.slice(end));
}
function readerActions(l){
  const done=progress[S.kid?.id]?.courses.find(c=>c.id===l.id)?.done;
  return `<div class="row">${l.question?`<button onclick="launchExercise(cur())">${tr('Faire l’exercice','تمرين')}</button>`:''}
    <button class="gh" onclick="finishLesson()" ${done?'disabled':''}>${done?'✓ '+tr('Terminé','تم'):tr('J’ai terminé','أنهيت الدرس')}</button>
    <button class="gh" onclick="voiceGuide()">${tr('Aide-moi','مساعدة','عاوني')}</button></div>`
}
async function finishLesson(){
  const lesson=cur();
  try{
    await postJSON('/api/activity',{lesson:lesson.id,done:true});
    if(S.role!=='kid')return;
    const item=progress[S.kid.id]?.courses.find(c=>c.id===lesson.id);if(item)item.done=true;
    draw();toast(tr('Cours terminé !','أحسنت'));if(autoVoice())say(tr('Bravo, cours terminé.','أحسنت'))
  }catch(e){toast(e.message)}
}
function caption(){
  const box=$('#captions');
  if(!box)return;
  box.hidden=!P.on||!hasH('deaf');
  if(box.hidden){box.textContent='';return}
  const pos=P.pos||0,start=Math.max(0,pos-45);
  const part=P.txt.slice(start,pos+100);
  box.textContent=(start?'… ':'')+part+(pos+100<P.txt.length?' …':'')
}
function followWord(position){
  if(!hasH('dys')||S.pg!=='read'||P.k!=='t')return;
  let offset=0;
  document.querySelectorAll('.txt').forEach((p,i)=>{
    const slide=readingLesson().sl[i],text=slide?.t||'';
    offset+=spokenHeading(slide).length;
    const local=position-offset;offset+=text.length+1+(autoVoice()&&slide?.d?slide.d.length+1:0);
    if(local<0||local>=text.length){if(p.querySelector('mark'))p.innerHTML=readingText(text);return}
    p.innerHTML=readingText(text,local)
  })
}
function pulse(){
  const now=Date.now();
  if(S.role!=='kid'||document.hidden){lastPulse=now;return}
  const seconds=Math.min(30,Math.floor((now-lastPulse)/1000));lastPulse=now;
  if(seconds>0&&(now-lastAction<90000||P.on&&!P.pau))postJSON('/api/activity',{seconds,lesson:S.pg==='read'?cur()?.id:null}).catch(()=>{});

}
if(typeof window.setInterval==='function'){
  for(const event of ['pointerdown','keydown','scroll'])document.addEventListener(event,()=>lastAction=Date.now());
  document.addEventListener('visibilitychange',()=>lastPulse=Date.now());
  window.setInterval(pulse,15000);
  window.setInterval(()=>{if(!document.hidden)pollInbox()},30000);
  api('/api/branding').then(data=>{brand=data;document.title=brand.name;if(S.pg==='wel')draw()}).catch(()=>{});
}
